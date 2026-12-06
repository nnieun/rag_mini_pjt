import asyncio
import os
import unittest
from datetime import datetime, timedelta, timezone

from scripts.seed_observability import SEED_MARKER, SEED_THREAD_PREFIX, generate, parse_args

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


class GenerateTest(unittest.TestCase):
    def test_same_seed_gives_same_rows(self):
        first = generate(days=3, per_day=20, seed=1, now=NOW)
        second = generate(days=3, per_day=20, seed=1, now=NOW)
        self.assertEqual(first, second)
        self.assertNotEqual(first, generate(days=3, per_day=20, seed=2, now=NOW))

    def test_rows_cover_requested_days_and_never_the_future(self):
        data = generate(days=7, per_day=30, seed=3, now=NOW)
        days = {row["created_at"].date() for row in data.request_runs}
        self.assertEqual(len(days), 7)
        oldest = (NOW - timedelta(days=6)).date()
        for row in data.request_runs + data.compliance_runs:
            self.assertLessEqual(row["created_at"], NOW)
            self.assertGreaterEqual(row["created_at"].date(), oldest)

    def test_every_row_is_marked_and_children_point_to_runs(self):
        data = generate(days=2, per_day=40, seed=4, now=NOW)
        run_ids = {row["id"] for row in data.request_runs}
        self.assertTrue(all(row["pipeline_version"] == SEED_MARKER for row in data.request_runs))
        self.assertTrue(all(row["thread_id"].startswith(SEED_THREAD_PREFIX) for row in data.compliance_runs))
        self.assertTrue(all(call["request_run_id"] in run_ids for call in data.model_calls))
        self.assertTrue(all(call["request_run_id"] in run_ids for call in data.tool_calls))

    def test_data_has_variety_for_analytics_questions(self):
        data = generate(days=7, per_day=60, seed=42, now=NOW)
        self.assertEqual({call["channel"] for call in data.tool_calls}, {"api", "mcp"})
        self.assertIn("error", {call["status"] for call in data.tool_calls})
        self.assertTrue(any(row["cache_hit"] for row in data.request_runs))
        self.assertGreater(len({row["status"] for row in data.compliance_runs}), 2)
        for call in data.model_calls:
            if call["error_code"] is None:
                self.assertEqual(call["total_tokens"], call["input_tokens"] + call["output_tokens"])

    def test_rejects_empty_ranges(self):
        with self.assertRaises(ValueError):
            generate(days=0)

    def test_cli_defaults(self):
        args = parse_args([])
        self.assertEqual((args.days, args.per_day, args.clear), (7, 60, False))
        self.assertTrue(parse_args(["--clear"]).clear)


@unittest.skipUnless(TEST_DATABASE_URL, "TEST_DATABASE_URL이 없으면 건너뜀")
class PostgresSeedTest(unittest.TestCase):
    """Runs against a database where docker/postgres-init/*.sql has been applied."""

    def run_async(self, coroutine):
        return asyncio.run(coroutine)

    async def count(self, sql, *params):
        import psycopg

        async with await psycopg.AsyncConnection.connect(TEST_DATABASE_URL) as connection:
            cursor = await connection.execute(sql, params)
            return (await cursor.fetchone())[0]

    def test_seed_is_idempotent_and_clear_keeps_real_rows(self):
        from scripts.seed_observability import seed

        async def scenario():
            import psycopg

            async with await psycopg.AsyncConnection.connect(TEST_DATABASE_URL) as connection:
                await connection.execute(
                    "INSERT INTO request_runs (request_id, pipeline_version, status) "
                    "VALUES (gen_random_uuid(), 'real-traffic-test', 'ok')"
                )
                await connection.commit()
            try:
                first = await seed(TEST_DATABASE_URL, days=2, per_day=10, seed_value=1, clear_only=False)
                second = await seed(TEST_DATABASE_URL, days=2, per_day=10, seed_value=1, clear_only=False)
                seeded = await self.count(
                    "SELECT count(*) FROM request_runs WHERE pipeline_version = %s", SEED_MARKER
                )
                cleared = await seed(TEST_DATABASE_URL, days=2, per_day=10, seed_value=1, clear_only=True)
                remaining = await self.count(
                    "SELECT count(*) FROM request_runs WHERE pipeline_version = %s", SEED_MARKER
                )
                real = await self.count(
                    "SELECT count(*) FROM request_runs WHERE pipeline_version = 'real-traffic-test'"
                )
            finally:
                async with await psycopg.AsyncConnection.connect(TEST_DATABASE_URL) as connection:
                    await connection.execute(
                        "DELETE FROM request_runs WHERE pipeline_version = 'real-traffic-test'"
                    )
                    await connection.commit()
            return first, second, seeded, cleared, remaining, real

        first, second, seeded, cleared, remaining, real = self.run_async(scenario())
        self.assertEqual(seeded, first["inserted"]["request_runs"])
        self.assertEqual(second["removed"]["request_runs"], first["inserted"]["request_runs"])
        self.assertEqual(cleared["inserted"], {})
        self.assertEqual(remaining, 0)
        self.assertEqual(real, 1)


@unittest.skipUnless(os.getenv("TEST_ANALYTICS_DATABASE_URL"), "TEST_ANALYTICS_DATABASE_URL이 없으면 건너뜀")
class AnalyticsRoleTest(unittest.TestCase):
    """The analytics_ro role from 007_analytics_ro.sql can read four tables and nothing else."""

    def query(self, sql):
        import psycopg

        async def run():
            async with await psycopg.AsyncConnection.connect(
                os.environ["TEST_ANALYTICS_DATABASE_URL"]
            ) as connection:
                cursor = await connection.execute(sql)
                return await cursor.fetchall() if cursor.description else None

        return asyncio.run(run())

    def test_can_select_observability_tables(self):
        for table in ("request_runs", "model_calls", "tool_calls", "compliance_runs"):
            self.assertIsNotNone(self.query(f"SELECT count(*) FROM {table}"))

    def test_session_is_read_only_with_timeout(self):
        self.assertEqual(self.query("SHOW default_transaction_read_only"), [("on",)])
        self.assertEqual(self.query("SHOW statement_timeout"), [("5s",)])

    def test_writes_and_other_tables_are_refused(self):
        import psycopg

        refused = (
            "DELETE FROM request_runs",
            "SELECT * FROM checkpoints",
            "SELECT * FROM article_references",
            "CREATE TABLE analytics_scratch (id int)",
        )
        for sql in refused:
            with self.subTest(sql=sql), self.assertRaises(psycopg.Error):
                self.query(sql)

    def test_long_queries_are_cancelled(self):
        import psycopg

        with self.assertRaises(psycopg.errors.QueryCanceled):
            self.query("SELECT pg_sleep(6)")
