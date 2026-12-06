"""Text-to-SQL evaluation for the usage analytics agent (eval/sql_set.jsonl).

Metrics
- execution success: the agent produced a query that passed validation and ran
- execution accuracy (EX): the query's result equals the gold query's result
  (rows compared as a multiset; column order and names are ignored, numbers are
  rounded to 2 decimals)

    # 실제 LLM으로 (ANALYTICS_DATABASE_URL, OPENAI_API_KEY 필요, 먼저 scripts/seed_observability.py)
    uv run python eval/run_sql_eval.py

    # LLM 없이 평가셋 자체 점검: gold SQL이 모두 검증을 통과하고 실행되는지
    uv run python eval/run_sql_eval.py --gold
"""

import argparse
import csv
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.sql_agent import (  # noqa: E402
    PostgresAnalyticsExecutor,
    SqlAgent,
    SqlAnswer,
    SqlValidationError,
    create_analytics_pool,
    validate_sql,
)
from common.event_loop import run_async  # noqa: E402

EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_SET = EVAL_DIR / "sql_set.jsonl"
RESULTS_DIR = EVAL_DIR / "results"


def load_cases(path: Path = DEFAULT_SET) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _normalize(value: Any) -> str:
    if isinstance(value, bool) or value is None:
        return repr(value)
    if isinstance(value, (int, float)):
        number = round(float(value), 2)
        return repr(0.0 if number == 0 else number)
    try:
        return repr(round(float(value), 2))  # 숫자처럼 보이는 문자열(Decimal 문자열 등)
    except (TypeError, ValueError):
        return repr(str(value))


def result_signature(rows: list[list[Any]]) -> Counter:
    """Rows as a multiset; each row's values sorted so column order does not matter."""
    return Counter(tuple(sorted(_normalize(value) for value in row)) for row in rows)


def results_match(gold_rows: list[list[Any]], predicted_rows: list[list[Any]]) -> bool:
    return result_signature(gold_rows) == result_signature(predicted_rows)


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    def rate(items: list[dict[str, Any]], key: str) -> float:
        return round(sum(1 for item in items if item[key]) / len(items), 4) if items else 0.0

    by_category: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        by_category[record["category"]].append(record)
    return {
        "cases": len(records),
        "execution_success": rate(records, "executed"),
        "execution_accuracy": rate(records, "correct"),
        "avg_attempts": round(sum(r["attempts"] for r in records) / len(records), 2) if records else 0.0,
        "regenerated": sum(1 for r in records if r["attempts"] > 1),
        "by_category": {
            category: {
                "cases": len(items),
                "execution_success": rate(items, "executed"),
                "execution_accuracy": rate(items, "correct"),
            }
            for category, items in sorted(by_category.items())
        },
    }


def markdown_report(summary: dict[str, Any], records: list[dict[str, Any]], *, mode: str, model: str) -> str:
    lines = [
        "# Text-to-SQL 평가 결과",
        "",
        f"- 실행 시각: {datetime.now().isoformat(timespec='seconds')}",
        f"- 모드: {mode}, 모델: {model}",
        f"- 문항: {summary['cases']}개",
        f"- 실행 성공률: {summary['execution_success']:.1%}",
        f"- Execution Accuracy: {summary['execution_accuracy']:.1%}",
        f"- 평균 시도 횟수: {summary['avg_attempts']} (재생성 {summary['regenerated']}건)",
        "",
        "| 분류 | 문항 | 실행 성공 | EX |",
        "|---|---:|---:|---:|",
    ]
    for category, item in summary["by_category"].items():
        lines.append(
            f"| {category} | {item['cases']} | {item['execution_success']:.0%} | {item['execution_accuracy']:.0%} |"
        )
    failures = [record for record in records if not record["correct"]]
    if failures:
        lines += ["", "## 틀린 문항", "", "| id | 질문 | 원인 |", "|---|---|---|"]
        for record in failures:
            reason = record["error"] or "결과 불일치"
            lines.append(f"| {record['id']} | {record['question']} | {reason.replace('|', '/')[:120]} |")
    return "\n".join(lines) + "\n"


class GoldAgent:
    """Uses the gold SQL as the prediction: checks the set, not the model."""

    def __init__(self, executor, cases: list[dict[str, Any]]):
        self.executor = executor
        self.gold = {case["question"]: case["gold_sql"] for case in cases}

    async def ask(self, question: str, *, channel: str = "eval") -> SqlAnswer:
        answer = SqlAnswer(question=question, attempts=1)
        try:
            answer.sql = validate_sql(self.gold[question])
            answer.columns, answer.rows = await self.executor.execute(answer.sql)
            answer.ok = True
        except (SqlValidationError, Exception) as error:
            answer.errors.append(str(error).splitlines()[0])
        return answer


async def evaluate(cases: list[dict[str, Any]], agent, executor) -> list[dict[str, Any]]:
    records = []
    for case in cases:
        gold_sql = validate_sql(case["gold_sql"])
        _, gold_rows = await executor.execute(gold_sql)
        answer = await agent.ask(case["question"], channel="eval")
        correct = answer.ok and results_match(gold_rows, answer.rows)
        records.append(
            {
                "id": case["id"],
                "category": case["category"],
                "question": case["question"],
                "executed": answer.ok,
                "correct": correct,
                "attempts": answer.attempts,
                "gold_rows": len(gold_rows),
                "predicted_rows": len(answer.rows),
                "predicted_sql": answer.sql,
                "error": "; ".join(answer.errors) if not answer.ok else "",
            }
        )
        mark = "O" if correct else "X"
        print(f"[{mark}] {case['id']} {case['question']} (시도 {answer.attempts})", flush=True)
    return records


def write_results(records, summary, report, stamp: str, out_dir: Path = RESULTS_DIR) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / f"sql_eval_{stamp}.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    json_path = out_dir / f"sql_eval_{stamp}.json"
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path = out_dir / f"sql_eval_{stamp}.md"
    md_path.write_text(report, encoding="utf-8")
    return [csv_path, json_path, md_path]


async def main_async(args: argparse.Namespace) -> dict[str, Any]:
    cases = load_cases(Path(args.set))
    if args.limit:
        cases = cases[: args.limit]
    database_url = args.database_url or os.getenv("ANALYTICS_DATABASE_URL", "")
    if not database_url:
        raise SystemExit("ANALYTICS_DATABASE_URL(analytics_ro 계정)이 필요합니다.")
    executor = PostgresAnalyticsExecutor(create_analytics_pool(database_url))
    await executor.open()
    try:
        if args.gold:
            agent, model = GoldAgent(executor, cases), "gold"
        else:
            from common.ai_model import get_llm_model
            from common.config import MODEL

            agent, model = SqlAgent(get_llm_model(max_tokens=800), executor), MODEL
        records = await evaluate(cases, agent, executor)
    finally:
        await executor.close()
    summary = summarize(records)
    summary["mode"], summary["model"] = ("gold" if args.gold else "llm"), model
    report = markdown_report(summary, records, mode=summary["mode"], model=model)
    print(report)
    if not args.no_write:
        stamp = "gold_check" if args.gold else datetime.now().strftime("%Y%m%d_%H%M%S")
        for path in write_results(records, summary, report, stamp):
            print(f"saved {path}")
    return summary


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Text-to-SQL 평가")
    parser.add_argument("--set", default=str(DEFAULT_SET))
    parser.add_argument("--gold", action="store_true", help="gold SQL을 예측으로 써서 평가셋만 점검")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--database-url", default="")
    parser.add_argument("--no-write", action="store_true")
    return parser.parse_args(argv)


if __name__ == "__main__":
    run_async(main_async(parse_args()))
