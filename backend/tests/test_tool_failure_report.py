import asyncio
import os
import unittest

from agents.sql_agent import SqlAnswer
from scripts.tool_failure_report import markdown_table, report, top_failures_sql


class FakeExecutor:
    def __init__(self):
        self.sql = []

    async def execute(self, sql):
        self.sql.append(sql)
        return ["tool_name", "failures"], [["CreatePdf", 10], ["GetArticle", 4]]


class ToolFailureReportTest(unittest.TestCase):
    def test_fixed_query_passes_validation_with_limit(self):
        sql = top_failures_sql(7, 5)
        self.assertIn("LIMIT 5", sql)
        self.assertIn("INTERVAL '7 DAYS'", sql)
        with self.assertRaises(ValueError):
            top_failures_sql(0, 5)

    def test_report_runs_fixed_query(self):
        executor = FakeExecutor()
        sql, table = asyncio.run(report(executor, days=7, limit=5))
        self.assertEqual(executor.sql, [sql])
        self.assertIn("| CreatePdf | 10 |", table)

    def test_report_with_agent(self):
        class Agent:
            async def ask(self, question, *, channel):
                self.question = question
                return SqlAnswer(question=question, ok=True, sql="SELECT 1", columns=["n"], rows=[[1]])

        agent = Agent()
        sql, table = asyncio.run(report(FakeExecutor(), days=3, limit=5, agent=agent))
        self.assertEqual(sql, "SELECT 1")
        self.assertIn("최근 3일", agent.question)

    def test_failed_agent_raises(self):
        class Agent:
            async def ask(self, question, *, channel):
                return SqlAnswer(question=question, errors=["검증 실패"])

        with self.assertRaises(RuntimeError):
            asyncio.run(report(FakeExecutor(), days=7, limit=5, agent=Agent()))

    def test_empty_table(self):
        self.assertIn("없습니다", markdown_table(["a"], []))


@unittest.skipUnless(os.getenv("TEST_ANALYTICS_DATABASE_URL"), "TEST_ANALYTICS_DATABASE_URL이 없으면 건너뜀")
class ToolFailureReportDatabaseTest(unittest.TestCase):
    def test_runs_as_analytics_role(self):
        from agents.sql_agent import PostgresAnalyticsExecutor, create_analytics_pool

        async def scenario():
            executor = PostgresAnalyticsExecutor(create_analytics_pool(os.environ["TEST_ANALYTICS_DATABASE_URL"]))
            await executor.open()
            try:
                return await report(executor, days=7, limit=5)
            finally:
                await executor.close()

        _, table = asyncio.run(scenario())
        self.assertIn("tool_name", table)
