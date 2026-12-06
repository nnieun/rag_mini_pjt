import os
import time
import unittest
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient

from agents.compliance_runs import (
    ComplianceRun,
    ComplianceService,
    InMemoryComplianceRunStore,
    PostgresComplianceRunStore,
    run_title,
)
from app.main import create_app
from tests.test_compliance_api import ENV, HIRING, assessment, make_pipeline_class, wait_for

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


def run(run_id=None, status="completed", created_at="2026-12-01T00:00:00+00:00", title="채용 AI"):
    run_id = run_id or str(uuid.uuid4())
    return ComplianceRun(
        id=run_id, thread_id=f"compliance-{run_id}", status=status, description_hash="0" * 64,
        title=title, created_at=created_at,
    )


class RunTitleTest(unittest.TestCase):
    def test_title(self):
        self.assertEqual(run_title("짧은 설명입니다"), "짧은 설명입니다")
        self.assertEqual(run_title("가" * 100, limit=10), "가" * 9 + "…")
        self.assertEqual(run_title("  여러   줄\n설명  "), "여러 줄 설명")
        self.assertEqual(run_title("설명", "service.pdf"), "service.pdf")


class ServiceHistoryTest(unittest.IsolatedAsyncioTestCase):
    async def test_list_newest_first_and_delete_rules(self):
        store = InMemoryComplianceRunStore()
        old, new = run(created_at="2026-12-01T00:00:00+00:00"), run(created_at="2026-12-02T00:00:00+00:00")
        running = run(status="running", created_at="2026-12-03T00:00:00+00:00")
        for item in (old, new, running):
            await store.create(item)
        service = ComplianceService(agent=None, store=store)
        self.assertEqual([item.id for item in await service.list_runs(2)], [running.id, new.id])
        with self.assertRaises(ValueError):
            await service.delete(running.id)
        self.assertTrue(await service.delete(old.id))
        self.assertFalse(await service.delete(old.id))
        self.assertIsNone(await store.get(old.id))


class ApiHistoryTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(os.environ, ENV)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_list_reopen_and_delete(self):
        with TestClient(create_app(make_pipeline_class(assessment("no")))) as client:
            first = client.post("/agents/compliance/runs", json={"description": HIRING}).json()["run_id"]
            wait_for(client, first, {"completed", "awaiting_approval"})
            time.sleep(0.01)
            second = client.post("/agents/compliance/runs", json={"description": "고객센터 상담을 돕는 생성형 챗봇 서비스입니다."}).json()["run_id"]
            wait_for(client, second, {"completed", "awaiting_approval"})

            listed = client.get("/agents/compliance/runs").json()
            self.assertEqual([item["run_id"] for item in listed], [second, first])
            self.assertEqual(listed[0]["title"], "고객센터 상담을 돕는 생성형 챗봇 서비스입니다.")
            self.assertIsNotNone(listed[1]["assessment"])  # 다시 열면 결과가 그대로 있다

            self.assertEqual(client.delete(f"/agents/compliance/runs/{first}").status_code, 204)
            self.assertEqual(client.get(f"/agents/compliance/runs/{first}").status_code, 404)
            self.assertEqual(client.delete(f"/agents/compliance/runs/{first}").status_code, 404)
            self.assertEqual([item["run_id"] for item in client.get("/agents/compliance/runs").json()], [second])
            self.assertEqual(client.get("/agents/compliance/runs?limit=0").status_code, 422)


@unittest.skipUnless(TEST_DATABASE_URL, "TEST_DATABASE_URL이 없으면 건너뜀")
class PostgresHistoryTest(unittest.TestCase):
    def test_title_list_and_delete(self):
        from psycopg_pool import AsyncConnectionPool

        from common.event_loop import run_async

        async def scenario():
            store = PostgresComplianceRunStore(AsyncConnectionPool(TEST_DATABASE_URL, open=False))
            await store.open()
            try:
                created = run(title="목록 테스트")
                await store.create(created)
                listed = await store.list_recent(100)
                self.assertIn(created.id, [item.id for item in listed])
                self.assertEqual((await store.get(created.id)).title, "목록 테스트")
                self.assertTrue(await store.delete(created.id))
                self.assertFalse(await store.delete(created.id))
                self.assertFalse(await store.delete("not-a-uuid"))
            finally:
                await store.close()

        run_async(scenario())
