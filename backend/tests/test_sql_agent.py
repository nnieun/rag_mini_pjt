import asyncio
import os
import unittest

from agents.sql_agent import (
    ALLOWED_TABLES,
    MAX_LIMIT,
    SqlAgent,
    SqlPlan,
    SqlValidationError,
    schema_prompt,
    to_json_value,
    validate_sql,
)
from common.telemetry import RequestTrace, trace_scope

BLOCKED = {
    "write": "DELETE FROM request_runs",
    "update": "UPDATE tool_calls SET status = 'ok'",
    "ddl": "DROP TABLE request_runs",
    "two statements": "SELECT 1; DROP TABLE request_runs",
    "other table": "SELECT * FROM checkpoints",
    "other table in join": "SELECT * FROM request_runs r JOIN article_references a ON true",
    "catalog schema": "SELECT * FROM pg_catalog.pg_user",
    "information schema": "SELECT * FROM information_schema.tables",
    "sleep": "SELECT pg_sleep(10)",
    "server file": "SELECT pg_read_file('/etc/passwd')",
    "large object": "SELECT lo_import('/etc/passwd')",
    "settings": "SELECT current_setting('is_superuser')",
    "set config": "SELECT set_config('statement_timeout', '0', false)",
    "session user": "SELECT current_user",
    "version": "SELECT version()",
    "select into": "SELECT * INTO stolen FROM request_runs",
    "row lock": "SELECT * FROM request_runs FOR UPDATE",
    "writable cte": "WITH d AS (DELETE FROM request_runs RETURNING *) SELECT * FROM d",
    "copy": "COPY request_runs TO '/tmp/out'",
    "dblink": "SELECT * FROM dblink('host=evil', 'select 1') AS t(a int)",
    "set statement": "SET statement_timeout = 0",
    "dynamic limit": "SELECT * FROM request_runs LIMIT (SELECT 5)",
    "syntax error": "SELEC * FROM request_runs",
    "empty": "  ",
}


class ValidateSqlTest(unittest.TestCase):
    def test_blocked_queries(self):
        for label, sql in BLOCKED.items():
            with self.subTest(label), self.assertRaises(SqlValidationError):
                validate_sql(sql)

    def test_adds_limit_when_missing(self):
        self.assertTrue(validate_sql("SELECT count(*) FROM request_runs").endswith(f"LIMIT {MAX_LIMIT}"))

    def test_clamps_large_limit_and_keeps_small_one(self):
        self.assertIn(f"LIMIT {MAX_LIMIT}", validate_sql("SELECT * FROM tool_calls LIMIT 100000"))
        self.assertIn("LIMIT 20", validate_sql("SELECT * FROM tool_calls LIMIT 20"))

    def test_allows_ctes_joins_subqueries_and_trailing_semicolon(self):
        allowed = (
            "WITH failures AS (SELECT tool_name FROM tool_calls WHERE status = 'error') "
            "SELECT tool_name, count(*) AS n FROM failures GROUP BY 1 ORDER BY n DESC",
            "SELECT r.endpoint, avg(t.elapsed_ms) FROM request_runs r "
            "JOIN tool_calls t ON t.request_run_id = r.id GROUP BY 1;",
            "SELECT * FROM (SELECT status FROM compliance_runs) s",
            "SELECT date_trunc('day', created_at)::date AS day, sum(total_tokens) FROM model_calls "
            "WHERE created_at >= now() - interval '7 days' GROUP BY 1 ORDER BY 1",
        )
        for sql in allowed:
            with self.subTest(sql=sql):
                validate_sql(sql)

    def test_cte_cannot_shadow_unknown_schema_table(self):
        with self.assertRaises(SqlValidationError):
            validate_sql("WITH pg_user AS (SELECT 1) SELECT * FROM pg_catalog.pg_user")

    def test_prompt_lists_only_allowed_tables(self):
        prompt = schema_prompt()
        for table in ALLOWED_TABLES:
            self.assertIn(f"TABLE {table}", prompt)
        self.assertNotIn("checkpoints", prompt)
        self.assertNotIn("description_hash", prompt)

    def test_json_values(self):
        from datetime import date
        from decimal import Decimal
        from uuid import UUID

        self.assertEqual(to_json_value(Decimal("1.5")), 1.5)
        self.assertEqual(to_json_value(date(2026, 12, 6)), "2026-12-06")
        self.assertEqual(to_json_value(UUID(int=1)), "00000000-0000-0000-0000-000000000001")


class PlanLLM:
    """with_structured_output(SqlPlan) returns scripted plans in order."""

    def __init__(self, plans):
        self.plans = list(plans)
        self.calls = []

    def with_structured_output(self, schema):
        assert schema is SqlPlan
        return self

    async def ainvoke(self, messages):
        self.calls.append(messages)
        plan = self.plans.pop(0)
        if isinstance(plan, Exception):
            raise plan
        return plan


class FakeExecutor:
    def __init__(self, failures=()):
        self.failures = list(failures)
        self.executed = []

    async def execute(self, sql):
        self.executed.append(sql)
        if self.failures:
            raise self.failures.pop(0)
        return ["n"], [[3]]


def plan(sql, chart="number"):
    return SqlPlan(sql=sql, explanation="설명", chart_hint=chart)


class SqlAgentTest(unittest.TestCase):
    def test_first_valid_plan_runs_once(self):
        llm = PlanLLM([plan("SELECT count(*) AS n FROM request_runs")])
        executor = FakeExecutor()
        trace = RequestTrace()
        with trace_scope(trace):
            answer = asyncio.run(SqlAgent(llm, executor).ask("요청 수는?"))
        self.assertTrue(answer.ok)
        self.assertEqual((answer.columns, answer.rows, answer.attempts), (["n"], [[3]], 1))
        self.assertTrue(answer.sql.endswith("LIMIT 500"))
        self.assertEqual(executor.executed, [answer.sql])
        self.assertEqual(trace.tool_calls[0]["tool_name"], "AnalyticsSQL")
        self.assertEqual(trace.tool_calls[0]["status"], "ok")

    def test_blocked_plan_is_regenerated_with_feedback_and_never_executed(self):
        llm = PlanLLM([plan("DELETE FROM request_runs"), plan("SELECT count(*) FROM request_runs")])
        executor = FakeExecutor()
        answer = asyncio.run(SqlAgent(llm, executor).ask("요청 수는?"))
        self.assertTrue(answer.ok)
        self.assertEqual(answer.attempts, 2)
        self.assertEqual(len(executor.executed), 1)
        self.assertIn("DELETE", llm.calls[1][-1][1])
        self.assertTrue(answer.errors[0].startswith("검증 실패"))

    def test_execution_error_is_fed_back(self):
        llm = PlanLLM([plan("SELECT nope FROM request_runs"), plan("SELECT count(*) FROM request_runs")])
        executor = FakeExecutor([RuntimeError('column "nope" does not exist')])
        answer = asyncio.run(SqlAgent(llm, executor).ask("요청 수는?"))
        self.assertTrue(answer.ok)
        self.assertIn('column "nope" does not exist', llm.calls[1][-1][1])

    def test_gives_up_after_two_regenerations(self):
        llm = PlanLLM([plan("DROP TABLE request_runs")] * 3 + [plan("SELECT 1")])
        executor = FakeExecutor()
        answer = asyncio.run(SqlAgent(llm, executor).ask("다 지워"))
        self.assertFalse(answer.ok)
        self.assertEqual(answer.attempts, 3)
        self.assertEqual(len(answer.errors), 3)
        self.assertEqual(executor.executed, [])
        self.assertEqual(len(llm.plans), 1)

    def test_structured_output_failure_counts_as_attempt(self):
        llm = PlanLLM([ValueError("bad json"), plan("SELECT count(*) FROM tool_calls")])
        answer = asyncio.run(SqlAgent(llm, FakeExecutor()).ask("도구 호출 수"))
        self.assertTrue(answer.ok)
        self.assertEqual(answer.attempts, 2)


@unittest.skipUnless(os.getenv("TEST_ANALYTICS_DATABASE_URL"), "TEST_ANALYTICS_DATABASE_URL이 없으면 건너뜀")
class PostgresAnalyticsExecutorTest(unittest.TestCase):
    def run_query(self, sql):
        from agents.sql_agent import PostgresAnalyticsExecutor, create_analytics_pool

        async def scenario():
            executor = PostgresAnalyticsExecutor(create_analytics_pool(os.environ["TEST_ANALYTICS_DATABASE_URL"]))
            await executor.open()
            try:
                return await executor.execute(sql)
            finally:
                await executor.close()

        return asyncio.run(scenario())

    def test_runs_validated_query(self):
        columns, rows = self.run_query(
            validate_sql("SELECT channel, count(*) AS calls FROM tool_calls GROUP BY 1 ORDER BY 1")
        )
        self.assertEqual(columns, ["channel", "calls"])
        self.assertTrue(all(isinstance(row[1], int) for row in rows))

    def test_database_refuses_writes_even_if_validation_is_bypassed(self):
        import psycopg

        with self.assertRaises(psycopg.Error):
            self.run_query("DELETE FROM request_runs")
