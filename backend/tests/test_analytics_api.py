import asyncio
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from mcp.shared.memory import create_connected_server_and_client_session

from agents.analytics import AnalyticsService, basic_summary, open_analytics_service
from agents.sql_agent import SqlAgent, SqlAnswer, SqlPlan
from app.main import create_app
from mcp_server.server import build_server
from tests.test_compliance_api import ENV, assessment, make_pipeline_class
from tests.test_mcp_server import FakeAnswerer
from tests.test_sql_agent import FakeExecutor


class AnalyticsLLM:
    """Structured output gives SQL plans; plain ainvoke gives the summary."""

    def __init__(self, plans, summary="최근 7일 요청은 3건입니다.", fail_summary=False):
        self.plans = list(plans)
        self.summary = summary
        self.fail_summary = fail_summary
        self.summary_inputs = []

    def with_structured_output(self, schema):
        llm = self

        class Structured:
            async def ainvoke(self, messages):
                return llm.plans.pop(0)

        return Structured()

    async def ainvoke(self, messages):
        self.summary_inputs.append(messages)
        if self.fail_summary:
            raise RuntimeError("summary down")
        return AIMessage(self.summary)


def service_with(plans, **llm_options):
    llm = AnalyticsLLM(plans, **llm_options)
    executor = FakeExecutor()
    return AnalyticsService(SqlAgent(llm, executor), llm=llm, executor=executor), llm


COUNT_PLAN = SqlPlan(sql="SELECT count(*) AS n FROM request_runs", explanation="요청 수", chart_hint="number")


class AnalyticsServiceTest(unittest.TestCase):
    def test_answer_has_sql_rows_summary_and_chart_hint(self):
        service, llm = service_with([COUNT_PLAN])
        result = asyncio.run(service.ask("최근 요청 수는?"))
        self.assertTrue(result["ok"])
        self.assertEqual(result["rows"], [[3]])
        self.assertEqual(result["chart_hint"], "number")
        self.assertEqual(result["summary"], "최근 7일 요청은 3건입니다.")
        self.assertIn('"rows": [[3]]', llm.summary_inputs[0][1][1])

    def test_summary_falls_back_without_llm_answer(self):
        service, _ = service_with([COUNT_PLAN], fail_summary=True)
        self.assertEqual(asyncio.run(service.ask("요청 수"))["summary"], "n: 3")

    def test_failed_query_skips_llm_summary(self):
        blocked = SqlPlan(sql="DROP TABLE request_runs", explanation="", chart_hint="table")
        service, llm = service_with([blocked] * 3)
        result = asyncio.run(service.ask("다 지워"))
        self.assertFalse(result["ok"])
        self.assertEqual(llm.summary_inputs, [])
        self.assertIn("안전한 조회 쿼리", result["summary"])

    def test_basic_summary_shapes(self):
        empty = SqlAnswer(question="q", ok=True, columns=["a"], rows=[])
        many = SqlAnswer(question="q", ok=True, columns=["tool", "n"], rows=[["SearchLaw", 5], ["GetArticle", 2]])
        self.assertEqual(basic_summary(empty), "조건에 맞는 데이터가 없어요.")
        self.assertIn("2행", basic_summary(many))

    def test_open_without_database_url_is_disabled(self):
        with patch.dict(os.environ, {"ANALYTICS_DATABASE_URL": ""}):
            self.assertIsNone(asyncio.run(open_analytics_service(object())))

    def test_open_with_unreachable_database_is_disabled(self):
        url = "postgresql://analytics_ro:x@127.0.0.1:1/none?connect_timeout=1"
        with patch.dict(os.environ, {"ANALYTICS_DATABASE_URL": url}):
            self.assertIsNone(asyncio.run(open_analytics_service(AnalyticsLLM([]))))


class AnalyticsApiTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(os.environ, {**ENV, "ANALYTICS_DATABASE_URL": ""})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_unavailable_without_database(self):
        with TestClient(create_app(make_pipeline_class(assessment()))) as client:
            response = client.post("/analytics/ask", json={"question": "요청 수는?"})
        self.assertEqual(response.status_code, 503)

    def test_ask_returns_sql_rows_and_summary(self):
        service, _ = service_with([COUNT_PLAN])
        with TestClient(create_app(make_pipeline_class(assessment()))) as client:
            client.app.state.analytics_service = service
            response = client.post("/analytics/ask", json={"question": "  요청 수는?  "})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["question"], "요청 수는?")
        self.assertTrue(body["sql"].endswith("LIMIT 500"))
        self.assertEqual((body["columns"], body["rows"]), (["n"], [[3]]))

    def test_rejects_too_short_question(self):
        with TestClient(create_app(make_pipeline_class(assessment()))) as client:
            self.assertEqual(client.post("/analytics/ask", json={"question": "a"}).status_code, 422)


class QueryUsageMcpTest(unittest.IsolatedAsyncioTestCase):
    async def test_tool_is_hidden_without_factory(self):
        server = build_server(make_pipeline_class(assessment()), FakeAnswerer)
        async with create_connected_server_and_client_session(server) as client:
            names = [tool.name for tool in (await client.list_tools()).tools]
        self.assertNotIn("query_usage", names)

    async def test_tool_returns_structured_result_and_traces_mcp_channel(self):
        service, _ = service_with([COUNT_PLAN])
        traces = []
        server = build_server(
            make_pipeline_class(assessment()),
            FakeAnswerer,
            analytics_factory=lambda: service,
            trace_sink=traces.append,
        )
        async with create_connected_server_and_client_session(server) as client:
            result = await client.call_tool("query_usage", {"question": "요청 수는?"})
        self.assertFalse(result.isError)
        self.assertEqual(result.structuredContent["rows"], [[3]])
        self.assertFalse(result.structuredContent["truncated"])
        self.assertEqual(traces[0].endpoint, "mcp:QueryUsage")
        self.assertEqual(traces[0].tool_calls[0]["channel"], "mcp")

    async def test_tool_reports_unavailable_service(self):
        server = build_server(make_pipeline_class(assessment()), FakeAnswerer, analytics_factory=lambda: None)
        async with create_connected_server_and_client_session(server) as client:
            result = await client.call_tool("query_usage", {"question": "요청 수는?"})
        self.assertFalse(result.structuredContent["ok"])
