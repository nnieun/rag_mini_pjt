import asyncio
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from mcp.shared.memory import create_connected_server_and_client_session

from agents.compliance_runs import RATE_LIMITED, error_code
from common.rate_limit import BUSY_MESSAGE, OverloadedError, UsageLimiter
from app.main import create_app
from mcp_server.server import build_server
from tests.test_agentic_features import AgenticFakePipeline
from tests.test_compliance_api import ENV, assessment, make_pipeline_class
from tests.test_mcp_server import FakeAnswerer

UPSTREAM_429 = RuntimeError("Error code: 429 - Rate limit reached for gpt")


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class UsageLimiterTest(unittest.TestCase):
    def test_rate_limit_per_client_and_window(self):
        clock = Clock()
        limiter = UsageLimiter(requests_per_window=2, window_seconds=60, clock=clock)
        limiter.check_rate("a")
        limiter.check_rate("a")
        with self.assertRaises(OverloadedError) as caught:
            limiter.check_rate("a")
        self.assertEqual(caught.exception.reason, "rate_limit")
        self.assertEqual(caught.exception.retry_after, 60)
        self.assertEqual(str(caught.exception), BUSY_MESSAGE)
        limiter.check_rate("b")  # 다른 클라이언트는 따로 센다
        clock.now += 45
        with self.assertRaises(OverloadedError) as caught:
            limiter.check_rate("a")
        self.assertEqual(caught.exception.retry_after, 15)
        clock.now += 15
        limiter.check_rate("a")  # 창이 지나면 다시 된다

    def test_concurrency_cap_rejects_and_frees_slot(self):
        limiter = UsageLimiter(requests_per_window=0, max_concurrent=1, busy_retry_after=7)

        async def scenario():
            async with limiter.slot("a"):
                self.assertEqual(limiter.running, 1)
                with self.assertRaises(OverloadedError) as caught:
                    async with limiter.slot("b"):
                        pass
                self.assertEqual(caught.exception.reason, "concurrency")
                self.assertEqual(caught.exception.retry_after, 7)
            self.assertEqual(limiter.running, 0)
            async with limiter.slot("b"):
                pass

        asyncio.run(scenario())

    def test_slot_is_released_when_the_request_fails(self):
        limiter = UsageLimiter(max_concurrent=1)

        async def scenario():
            with self.assertRaises(ValueError):
                async with limiter.slot("a"):
                    raise ValueError("boom")
            self.assertEqual(limiter.running, 0)

        asyncio.run(scenario())

    def test_disabled_limiter_never_rejects(self):
        limiter = UsageLimiter(requests_per_window=1, max_concurrent=1, enabled=False)
        for _ in range(5):
            limiter.check_rate("a")

    def test_from_env(self):
        env = {
            "RAG_RATE_LIMIT_REQUESTS": "3",
            "RAG_RATE_LIMIT_WINDOW_SECONDS": "30",
            "RAG_MAX_CONCURRENT_LLM": "2",
            "RAG_BUSY_RETRY_AFTER_SECONDS": "9",
            "RAG_RATE_LIMIT_ENABLED": "false",
        }
        with patch.dict(os.environ, env):
            limiter = UsageLimiter.from_env()
        self.assertEqual(
            (limiter.requests_per_window, limiter.window_seconds, limiter.max_concurrent, limiter.busy_retry_after, limiter.enabled),
            (3, 30.0, 2, 9, False),
        )

    def test_compliance_error_code_for_upstream_429(self):
        self.assertEqual(error_code(UPSTREAM_429), RATE_LIMITED)
        self.assertEqual(error_code(ValueError("x")), "ValueError")


class FakeGraph:
    def __init__(self, error=None):
        self.error = error
        self.calls = 0

    async def answer(self, question, **_):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return await FakeAnswerer(None).answer(question)


class ApiLimitTest(unittest.TestCase):
    def client(self, **env):
        patcher = patch.dict(os.environ, {**ENV, "ANALYTICS_DATABASE_URL": "", **env})
        patcher.start()
        self.addCleanup(patcher.stop)
        return TestClient(create_app(make_pipeline_class(assessment())))

    def test_third_request_in_window_gets_busy_429(self):
        with self.client(RAG_RATE_LIMIT_REQUESTS="2") as client:
            graph = FakeGraph()
            client.app.state.rag_graph = graph
            codes = [client.post("/ask", json={"question": "고영향 인공지능?"}).status_code for _ in range(3)]
            response = client.post("/ask", json={"question": "고영향 인공지능?"})
            health = client.get("/")
        self.assertEqual(codes, [200, 200, 429])
        self.assertEqual(graph.calls, 2)  # 막힌 요청은 LLM까지 가지 않는다
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()["detail"], BUSY_MESSAGE)
        self.assertGreater(int(response.headers["Retry-After"]), 0)
        self.assertIn("X-Request-ID", response.headers)
        self.assertEqual(health.status_code, 200)  # LLM을 안 쓰는 경로는 제한 없음

    def test_busy_429_keeps_cors_headers_for_the_browser(self):
        with self.client(RAG_RATE_LIMIT_REQUESTS="1") as client:
            client.app.state.rag_graph = FakeGraph()
            headers = {"Origin": "http://localhost:8443"}
            client.post("/ask", json={"question": "질문입니다"}, headers=headers)
            response = client.post("/ask", json={"question": "질문입니다"}, headers=headers)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["access-control-allow-origin"], "http://localhost:8443")
        self.assertIn("Retry-After", response.headers["access-control-expose-headers"])

    def test_disabled_limit_allows_everything(self):
        with self.client(RAG_RATE_LIMIT_REQUESTS="1", RAG_RATE_LIMIT_ENABLED="false") as client:
            client.app.state.rag_graph = FakeGraph()
            codes = {client.post("/ask", json={"question": "질문입니다"}).status_code for _ in range(3)}
        self.assertEqual(codes, {200})

    def test_upstream_429_after_retries_becomes_busy_429(self):
        with self.client(RAG_BUSY_RETRY_AFTER_SECONDS="11") as client:
            client.app.state.rag_graph = FakeGraph(UPSTREAM_429)
            response = client.post("/ask", json={"question": "질문입니다"})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()["detail"], BUSY_MESSAGE)
        self.assertEqual(response.headers["Retry-After"], "11")

    def test_other_errors_stay_502(self):
        with self.client() as client:
            client.app.state.rag_graph = FakeGraph(RuntimeError("qdrant down"))
            response = client.post("/ask", json={"question": "질문입니다"})
        self.assertEqual(response.status_code, 502)

    def test_analytics_upstream_429(self):
        class BusyAnalytics:
            async def ask(self, question, channel="api"):
                raise UPSTREAM_429

        with self.client() as client:
            client.app.state.analytics_service = BusyAnalytics()
            response = client.post("/analytics/ask", json={"question": "최근 요청 수"})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()["detail"], BUSY_MESSAGE)


class McpLimitTest(unittest.IsolatedAsyncioTestCase):
    async def call_twice(self, server, name, arguments):
        async with create_connected_server_and_client_session(server._mcp_server) as client:
            first = await client.call_tool(name, arguments)
            second = await client.call_tool(name, arguments)
        return first, second

    async def test_mcp_tool_calls_share_the_limit(self):
        limiter = UsageLimiter(requests_per_window=1, window_seconds=60)
        server = build_server(AgenticFakePipeline, FakeAnswerer, limiter=limiter)
        first, second = await self.call_twice(server, "ask_law", {"question": "고영향 인공지능?"})
        self.assertFalse(first.isError)
        self.assertTrue(second.isError)
        self.assertIn(BUSY_MESSAGE, second.content[0].text)

    async def test_mcp_upstream_429_uses_busy_message(self):
        class BusyAnswerer(FakeAnswerer):
            async def answer(self, question):
                raise UPSTREAM_429

        server = build_server(AgenticFakePipeline, BusyAnswerer)
        result, _ = await self.call_twice(server, "ask_law", {"question": "고영향 인공지능?"})
        self.assertTrue(result.isError)
        self.assertIn(BUSY_MESSAGE, result.content[0].text)
