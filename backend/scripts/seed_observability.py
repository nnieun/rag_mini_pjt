"""Fill the observability tables with synthetic traffic for the analytics demo.

Writes N days of fake requests into request_runs, model_calls, tool_calls and
compliance_runs, so the SQL agent (agents/sql_agent.py) and the dashboard have
something to answer from before real traffic exists.

Every seeded row is marked, so `--clear` removes only seeded data:
- request_runs.pipeline_version = 'seed-observability' (model_calls/tool_calls cascade)
- compliance_runs.thread_id starts with 'seed-'

Usage:
    uv run python scripts/seed_observability.py             # 7 days, ~60 requests/day
    uv run python scripts/seed_observability.py --days 14 --per-day 120 --seed 7
    uv run python scripts/seed_observability.py --clear     # remove seeded rows only
"""

import argparse
import hashlib
import json
import random
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))
from common.event_loop import run_async  # noqa: E402

SEED_MARKER = "seed-observability"
SEED_THREAD_PREFIX = "seed-"

MODELS = ("gpt-5.4-mini", "gpt-5.4-mini", "gpt-5.4-mini", "gpt-5.4")

# endpoint, 가중치, 채널, 호출할 수 있는 도구
ENDPOINTS = (
    ("/ask", 55, "api", ("SearchLaw", "GetArticle", "GetRelatedArticles", "CreatePdf")),
    ("/ask/stream", 15, "api", ("SearchLaw", "GetArticle")),
    ("mcp:SearchLaw", 12, "mcp", ("SearchLaw",)),
    ("mcp:GetArticle", 8, "mcp", ("GetArticle",)),
    ("mcp:GetRelatedArticles", 4, "mcp", ("GetRelatedArticles",)),
    ("mcp:ask_law", 6, "mcp", ("SearchLaw", "GetArticle")),
)

PURPOSES = ("analyze_and_select_tool", "rewrite_query", "generate", "validate")

TOOL_ERRORS = {
    "SearchLaw": ("QdrantTimeout", "ReadTimeout"),
    "GetArticle": ("ArticleNotFound",),
    "GetRelatedArticles": ("ArticleNotFound",),
    "CreatePdf": ("FontNotFound", "OSError"),
}
TOOL_ERROR_RATE = {"SearchLaw": 0.03, "GetArticle": 0.06, "GetRelatedArticles": 0.08, "CreatePdf": 0.1}
TOOL_LATENCY_MS = {"SearchLaw": 420, "GetArticle": 35, "GetRelatedArticles": 60, "CreatePdf": 900}

MODEL_ERRORS = ("RateLimitError", "APITimeoutError")

COMPLIANCE_STATUSES = (
    ("completed", 60),
    ("awaiting_approval", 15),
    ("rejected", 10),
    ("failed", 5),
    ("running", 2),
)
HIGH_IMPACT = (("yes", 45), ("no", 35), ("unclear", 20))


@dataclass
class SeedData:
    request_runs: list[dict[str, Any]] = field(default_factory=list)
    model_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    compliance_runs: list[dict[str, Any]] = field(default_factory=list)


def _weighted(rng: random.Random, options):
    values = [option[0] for option in options]
    weights = [option[1] for option in options]
    return rng.choices(values, weights=weights, k=1)[0]


def _timestamp(rng: random.Random, day_start: datetime) -> datetime:
    # 업무 시간(9~19시, KST 기준이 아니라 UTC 기준 단순 분포)에 몰리게 한다.
    hour = min(23, max(0, int(rng.gauss(14, 4))))
    return day_start + timedelta(hours=hour, minutes=rng.randrange(60), seconds=rng.randrange(60))


def _fake_hash(rng: random.Random) -> str:
    return hashlib.sha256(rng.randbytes(16)).hexdigest()


def generate(
    *, days: int = 7, per_day: int = 60, seed: int = 42, now: datetime | None = None
) -> SeedData:
    """Build synthetic rows in memory. Same seed and `now` give the same rows."""
    if days < 1 or per_day < 1:
        raise ValueError("days and per_day must be positive")
    rng = random.Random(seed)
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    data = SeedData()
    endpoint_weights = [(endpoint, weight) for endpoint, weight, _, _ in ENDPOINTS]
    endpoint_info = {endpoint: (channel, tools) for endpoint, _, channel, tools in ENDPOINTS}

    for offset in range(days - 1, -1, -1):
        day_start = today - timedelta(days=offset)
        # 요일마다 조금씩 다른 양
        count = max(1, int(per_day * rng.uniform(0.7, 1.3)))
        for _ in range(count):
            created = _timestamp(rng, day_start)
            if created > now:
                created = now - timedelta(seconds=rng.randrange(1, 3600))
            run_id = str(uuid.UUID(int=rng.getrandbits(128), version=4))
            endpoint = _weighted(rng, endpoint_weights)
            channel, tools = endpoint_info[endpoint]
            cache_hit = endpoint.startswith("/ask") and rng.random() < 0.18
            status, error_code = "ok", None
            elapsed = 0.0

            if not cache_hit and not endpoint.startswith("mcp:Get") and endpoint != "mcp:SearchLaw":
                for purpose in rng.sample(PURPOSES, k=rng.randint(2, 4)):
                    input_tokens = rng.randint(400, 3200)
                    output_tokens = rng.randint(40, 700) if purpose == "generate" else rng.randint(10, 120)
                    call_error = rng.choice(MODEL_ERRORS) if rng.random() < 0.02 else None
                    call_ms = round(rng.uniform(300, 4200), 2)
                    elapsed += call_ms
                    data.model_calls.append(
                        {
                            "request_run_id": run_id,
                            "purpose": purpose,
                            "model_name": rng.choice(MODELS),
                            "input_tokens": None if call_error else input_tokens,
                            "output_tokens": None if call_error else output_tokens,
                            "total_tokens": None if call_error else input_tokens + output_tokens,
                            "elapsed_ms": call_ms,
                            "error_code": call_error,
                            "created_at": created,
                        }
                    )
                    if call_error and rng.random() < 0.5:
                        status, error_code = "error", call_error

            if not cache_hit:
                for tool in rng.sample(tools, k=min(len(tools), rng.randint(1, 2))):
                    failed = rng.random() < TOOL_ERROR_RATE[tool]
                    tool_ms = round(max(5.0, rng.gauss(TOOL_LATENCY_MS[tool], TOOL_LATENCY_MS[tool] * 0.3)), 2)
                    elapsed += tool_ms
                    tool_error = rng.choice(TOOL_ERRORS[tool]) if failed else None
                    data.tool_calls.append(
                        {
                            "request_run_id": run_id,
                            "tool_name": tool,
                            "channel": channel,
                            "arguments_hash": _fake_hash(rng),
                            "status": "error" if failed else "ok",
                            "elapsed_ms": tool_ms,
                            "error_code": tool_error,
                            "created_at": created,
                        }
                    )
                    if failed and status == "ok" and channel == "mcp":
                        status, error_code = "error", tool_error
            else:
                elapsed = round(rng.uniform(8, 40), 2)

            data.request_runs.append(
                {
                    "id": run_id,
                    "request_id": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
                    "pipeline_version": SEED_MARKER,
                    "endpoint": endpoint,
                    "status": status,
                    "cache_hit": cache_hit,
                    "elapsed_ms": round(elapsed, 2),
                    "error_code": error_code,
                    "created_at": created,
                }
            )

        for _ in range(rng.randint(1, max(2, per_day // 12))):
            created = _timestamp(rng, day_start)
            if created > now:
                created = now - timedelta(seconds=rng.randrange(1, 3600))
            status = _weighted(rng, COMPLIANCE_STATUSES)
            done = status in {"completed", "awaiting_approval", "rejected"}
            high_impact = _weighted(rng, HIGH_IMPACT) if done else None
            confidence = round(rng.uniform(0.45, 0.97), 2) if done else None
            run_id = str(uuid.UUID(int=rng.getrandbits(128), version=4))
            data.compliance_runs.append(
                {
                    "id": run_id,
                    "thread_id": f"{SEED_THREAD_PREFIX}{run_id}",
                    "status": status,
                    "source_type": rng.choice(("text", "text", "pdf", "docx")),
                    "filename": None,
                    "description_hash": _fake_hash(rng),
                    "high_impact": high_impact,
                    "confidence": confidence,
                    "assessment": (
                        {"high_impact": high_impact, "confidence": confidence, "seeded": True}
                        if done
                        else None
                    ),
                    "review": (
                        {"decision": "approve" if status == "completed" else "reject", "seeded": True}
                        if status in {"completed", "rejected"} and confidence is not None and confidence < 0.7
                        else None
                    ),
                    "report_url": f"/reports/compliance-{run_id[:8]}.pdf" if status == "completed" else None,
                    "error_code": "LLMOutputInvalid" if status == "failed" else None,
                    "created_at": created,
                    "updated_at": created + timedelta(seconds=rng.randint(20, 400)),
                }
            )
    return data


INSERT_RUN = """
INSERT INTO request_runs (id, request_id, pipeline_version, endpoint, status, cache_hit,
                          elapsed_ms, error_code, created_at)
VALUES (%(id)s, %(request_id)s, %(pipeline_version)s, %(endpoint)s, %(status)s, %(cache_hit)s,
        %(elapsed_ms)s, %(error_code)s, %(created_at)s)
"""
INSERT_MODEL_CALL = """
INSERT INTO model_calls (request_run_id, purpose, model_name, input_tokens, output_tokens,
                         total_tokens, elapsed_ms, error_code, created_at)
VALUES (%(request_run_id)s, %(purpose)s, %(model_name)s, %(input_tokens)s, %(output_tokens)s,
        %(total_tokens)s, %(elapsed_ms)s, %(error_code)s, %(created_at)s)
"""
INSERT_TOOL_CALL = """
INSERT INTO tool_calls (request_run_id, tool_name, channel, arguments_hash, status,
                        elapsed_ms, error_code, created_at)
VALUES (%(request_run_id)s, %(tool_name)s, %(channel)s, %(arguments_hash)s, %(status)s,
        %(elapsed_ms)s, %(error_code)s, %(created_at)s)
"""
INSERT_COMPLIANCE_RUN = """
INSERT INTO compliance_runs (id, thread_id, status, source_type, filename, description_hash,
                             high_impact, confidence, assessment, review, report_url,
                             error_code, created_at, updated_at)
VALUES (%(id)s, %(thread_id)s, %(status)s, %(source_type)s, %(filename)s, %(description_hash)s,
        %(high_impact)s, %(confidence)s, %(assessment)s, %(review)s, %(report_url)s,
        %(error_code)s, %(created_at)s, %(updated_at)s)
"""


async def clear(connection) -> dict[str, int]:
    """Delete seeded rows only. Real traces are left alone."""
    removed = {}
    cursor = await connection.execute(
        "DELETE FROM request_runs WHERE pipeline_version = %s", (SEED_MARKER,)
    )
    removed["request_runs"] = cursor.rowcount
    cursor = await connection.execute(
        "DELETE FROM compliance_runs WHERE thread_id LIKE %s", (SEED_THREAD_PREFIX + "%",)
    )
    removed["compliance_runs"] = cursor.rowcount
    return removed


async def insert(connection, data: SeedData) -> dict[str, int]:
    from psycopg.types.json import Jsonb

    compliance_rows = [
        {
            **row,
            "assessment": Jsonb(row["assessment"]) if row["assessment"] is not None else None,
            "review": Jsonb(row["review"]) if row["review"] is not None else None,
        }
        for row in data.compliance_runs
    ]
    async with connection.cursor() as cursor:
        await cursor.executemany(INSERT_RUN, data.request_runs)
        await cursor.executemany(INSERT_MODEL_CALL, data.model_calls)
        await cursor.executemany(INSERT_TOOL_CALL, data.tool_calls)
        await cursor.executemany(INSERT_COMPLIANCE_RUN, compliance_rows)
    return {
        "request_runs": len(data.request_runs),
        "model_calls": len(data.model_calls),
        "tool_calls": len(data.tool_calls),
        "compliance_runs": len(data.compliance_runs),
    }


async def seed(
    database_url: str, *, days: int, per_day: int, seed_value: int, clear_only: bool
) -> dict[str, Any]:
    import psycopg

    async with await psycopg.AsyncConnection.connect(database_url) as connection:
        removed = await clear(connection)
        inserted: dict[str, int] = {}
        if not clear_only:
            inserted = await insert(
                connection, generate(days=days, per_day=per_day, seed=seed_value)
            )
        await connection.commit()
    return {"removed": removed, "inserted": inserted}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--per-day", type=int, default=60)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--clear", action="store_true", help="seed 데이터만 지우고 끝낸다")
    parser.add_argument("--database-url", default=None, help="기본값: DATABASE_URL")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if args.database_url:
        database_url = args.database_url
    else:
        from common.config import DATABASE_URL

        database_url = DATABASE_URL
    result = run_async(
        seed(
            database_url,
            days=args.days,
            per_day=args.per_day,
            seed_value=args.seed,
            clear_only=args.clear,
        )
    )
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
