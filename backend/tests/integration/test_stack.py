"""End-to-end checks against real Qdrant and PostgreSQL, with fault injection.

    INTEGRATION=1 INTEGRATION_QDRANT_URL=http://localhost:6333 \
    DATABASE_URL=postgresql://... ANALYTICS_DATABASE_URL=postgresql://analytics_ro:...@.../... \
    uv run python -m unittest discover -s tests/integration -t . -v
"""

import asyncio
import json
import os
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

from common.rate_limit import BUSY_MESSAGE

from tests.integration.stack import (
    ENABLED,
    SKIP_REASON,
    ScriptedLLM,
    index_law,
    make_pipeline,
    shared_client,
)

APP_ENV = {
    "RAG_ANSWER_CACHE_ENABLED": "true",
    "RAG_TRACE_STORE_ENABLED": "true",
    "RAG_CHECKPOINT_ENABLED": "true",
    "RAG_COMPLIANCE_STORE_ENABLED": "true",
    "RAG_RERANK_PRELOAD": "false",
    "RAG_LLM_ANALYSIS_ENABLED": "false",
    "RAG_LLM_TOOL_ROUTING_ENABLED": "false",
    "RAG_MCP_CLIENT_ENABLED": "false",
    "RAG_CACHE_VERSION": f"integration-{uuid.uuid4().hex[:8]}",
}

QUESTION = "고영향 인공지능사업자는 어떤 조치를 해야 하나요?"


def database_rows(sql: str, *params):
    import psycopg

    async def run():
        async with await psycopg.AsyncConnection.connect(os.environ["DATABASE_URL"]) as connection:
            cursor = await connection.execute(sql, params)
            return await cursor.fetchall()

    return asyncio.run(run())


def wait_for_row(sql: str, *params, timeout: float = 5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        rows = database_rows(sql, *params)
        if rows:
            return rows
        time.sleep(0.1)
    raise AssertionError(f"row not found: {sql} {params}")


@unittest.skipUnless(ENABLED, SKIP_REASON)
class StackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.indexed = asyncio.run(index_law(shared_client()))
        patcher = patch.dict(os.environ, APP_ENV)
        patcher.start()
        cls.addClassCleanup(patcher.stop)

    def client(self, llm=None):
        from fastapi.testclient import TestClient

        from app.main import create_app

        return TestClient(create_app(lambda: make_pipeline(shared_client(), llm)))

    def test_ask_answers_from_qdrant_and_is_cached_and_traced(self):
        question = f"{QUESTION} ({uuid.uuid4().hex[:6]})"
        with self.client() as client:
            first = client.post("/ask", json={"question": question})
            second = client.post("/ask", json={"question": question})
        self.assertEqual(first.status_code, 200, first.text)
        body = first.json()
        self.assertTrue(body["sources"])
        self.assertIn("[S1]", body["answer"])
        self.assertFalse(body["cache_hit"])
        self.assertTrue(second.json()["cache_hit"])
        rows = wait_for_row(
            "SELECT endpoint, status FROM request_runs WHERE request_id = %s", body["request_id"]
        )
        self.assertEqual(rows[0][0], "/ask")

    def test_follow_up_uses_postgres_checkpointer(self):
        thread_id = f"it-{uuid.uuid4().hex}"
        with self.client() as client:
            first = client.post("/ask", json={"question": QUESTION, "thread_id": thread_id})
            second = client.post("/ask", json={"question": "그 조문의 제목은?", "thread_id": thread_id})
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        rows = database_rows("SELECT count(*) FROM checkpoints WHERE thread_id = %s", thread_id)
        self.assertGreater(rows[0][0], 0)

    def test_mcp_search_law_over_http(self):
        import httpx
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        from app.main import create_app

        async def scenario():
            app = create_app(lambda: make_pipeline(shared_client()))
            transport = httpx.ASGITransport(app=app)
            async with app.router.lifespan_context(app):
                async with httpx.AsyncClient(transport=transport, base_url="http://localhost:8000") as http:
                    async with streamable_http_client("http://localhost:8000/mcp", http_client=http) as (read, write, _):
                        async with ClientSession(read, write) as session:
                            await session.initialize()
                            return await session.call_tool("search_law", {"query": "국내대리인 지정", "top_k": 3})

        result = asyncio.run(scenario())
        self.assertFalse(result.isError)
        articles = {item["article"] for item in result.structuredContent["result"]}
        self.assertIn("제36조", articles)

    def test_sql_agent_on_seeded_usage_data(self):
        if not os.getenv("ANALYTICS_DATABASE_URL"):
            self.skipTest("ANALYTICS_DATABASE_URL 없음")
        from scripts.seed_observability import seed

        asyncio.run(seed(os.environ["DATABASE_URL"], days=2, per_day=20, seed_value=3, clear_only=False))
        try:
            with self.client() as client:
                response = client.post("/analytics/ask", json={"question": "채널별 도구 호출 수"})
            self.assertEqual(response.status_code, 200, response.text)
            body = response.json()
            self.assertTrue(body["ok"])
            self.assertEqual(body["columns"], ["channel", "calls"])
            self.assertIn("mcp", {row[0] for row in body["rows"]})
        finally:
            asyncio.run(seed(os.environ["DATABASE_URL"], days=2, per_day=20, seed_value=3, clear_only=True))

    # --- 장애 주입 ---

    def test_llm_429_is_retried(self):
        llm = ScriptedLLM(fail_with_429=1)
        with self.client(llm) as client:
            response = client.post("/ask", json={"question": f"{QUESTION} 재시도", "refresh": True})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(llm.calls, 2)

    def test_llm_429_exhausted_returns_busy_429_and_is_traced(self):
        llm = ScriptedLLM(fail_with_429=10)
        with self.client(llm) as client:
            response = client.post("/ask", json={"question": f"{QUESTION} 한도 초과", "refresh": True})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()["detail"], BUSY_MESSAGE)
        self.assertIn("Retry-After", response.headers)
        request_id = response.headers["X-Request-ID"]
        rows = wait_for_row("SELECT status FROM request_runs WHERE request_id = %s", request_id)
        self.assertEqual(rows[0][0], "rate_limited")

    def test_qdrant_down_returns_502(self):
        from qdrant_client import QdrantClient

        with self.client() as client:
            client.app.state.pipeline.retriever.client = QdrantClient(url="http://127.0.0.1:9", timeout=1)
            response = client.post("/ask", json={"question": f"{QUESTION} 장애", "refresh": True})
        self.assertEqual(response.status_code, 502)
        self.assertIn("RAG 처리 중 오류", response.json()["detail"])

    def test_external_mcp_server_down_is_skipped(self):
        from rag.mcp_client import load_external_tools

        dead = {"dead": {"transport": "streamable_http", "url": "http://127.0.0.1:9/mcp"}}
        self.assertEqual(asyncio.run(load_external_tools(dead, timeout=2)), [])
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump({"servers": dead}, handle)
        self.addCleanup(os.unlink, handle.name)
        with patch.dict(os.environ, {"RAG_MCP_CLIENT_ENABLED": "true", "RAG_MCP_SERVERS_CONFIG": handle.name}):
            with self.client() as client:
                response = client.post("/ask", json={"question": QUESTION})
        self.assertEqual(response.status_code, 200, response.text)
