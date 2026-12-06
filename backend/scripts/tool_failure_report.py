"""Top tool failures from tool_calls, through the analytics (SQL agent) path.

Default: a fixed query, validated by `validate_sql` and run as analytics_ro.
`--llm`: the same question goes to the SQL agent, which writes the query itself.

    uv run python scripts/tool_failure_report.py --days 7
    uv run python scripts/tool_failure_report.py --days 7 --llm
"""

import argparse
import os
import sys
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from agents.sql_agent import validate_sql  # noqa: E402
from common.event_loop import run_async  # noqa: E402

TOP_FAILURES_SQL = """
SELECT tool_name,
       coalesce(error_code, '(없음)') AS error_code,
       channel,
       count(*) AS failures,
       round(100.0 * count(*) / sum(count(*)) OVER (), 1) AS share_pct,
       round(avg(elapsed_ms)::numeric, 1) AS avg_ms,
       max(created_at)::date AS last_seen
FROM tool_calls
WHERE status = 'error' AND created_at >= now() - interval '{days} days'
GROUP BY tool_name, error_code, channel
ORDER BY failures DESC, tool_name, error_code
LIMIT {limit}
"""

QUESTION = "최근 {days}일 동안 실패한 도구 호출을 도구, 오류 코드, 채널별로 묶어 실패 건수가 많은 상위 {limit}개와 전체 실패 중 비율(%)"


def top_failures_sql(days: int = 7, limit: int = 5) -> str:
    if not (1 <= days <= 365 and 1 <= limit <= 50):
        raise ValueError("days 1~365, limit 1~50")
    return validate_sql(TOP_FAILURES_SQL.format(days=int(days), limit=int(limit)))


def markdown_table(columns: list[str], rows: list[list[Any]]) -> str:
    if not rows:
        return "실패한 도구 호출이 없습니다.\n"
    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    lines += ["| " + " | ".join("" if value is None else str(value) for value in row) + " |" for row in rows]
    return "\n".join(lines) + "\n"


async def report(executor, *, days: int, limit: int, agent=None) -> tuple[str, str]:
    """Returns (sql, markdown). With `agent`, the SQL agent writes the query."""
    if agent is not None:
        answer = await agent.ask(QUESTION.format(days=days, limit=limit), channel="script")
        if not answer.ok:
            raise RuntimeError("; ".join(answer.errors) or "SQL 에이전트 실패")
        return answer.sql, markdown_table(answer.columns, answer.rows)
    sql = top_failures_sql(days, limit)
    columns, rows = await executor.execute(sql)
    return sql, markdown_table(columns, rows)


async def main_async(args: argparse.Namespace) -> None:
    from agents.sql_agent import PostgresAnalyticsExecutor, SqlAgent, create_analytics_pool

    database_url = args.database_url or os.getenv("ANALYTICS_DATABASE_URL", "")
    if not database_url:
        raise SystemExit("ANALYTICS_DATABASE_URL(analytics_ro 계정)이 필요합니다.")
    executor = PostgresAnalyticsExecutor(create_analytics_pool(database_url))
    await executor.open()
    try:
        agent = None
        if args.llm:
            from common.ai_model import get_llm_model

            agent = SqlAgent(get_llm_model(max_tokens=800), executor)
        sql, table = await report(executor, days=args.days, limit=args.limit, agent=agent)
    finally:
        await executor.close()
    print(f"```sql\n{sql}\n```\n")
    print(table)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--llm", action="store_true", help="SQL 에이전트(LLM)가 쿼리를 쓰게 한다")
    parser.add_argument("--database-url", default="")
    return parser.parse_args(argv)


if __name__ == "__main__":
    run_async(main_async(parse_args()))
