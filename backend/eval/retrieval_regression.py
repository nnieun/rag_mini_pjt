"""Retrieval regression check: Hybrid search Hit@5 / Recall@5 / MRR@5 on the golden set.

Fails (exit 1) when Recall@5 falls more than `--tolerance` below `--baseline`
(README 8.2: Hybrid(C) Recall@5 = 0.8929). Used by .github/workflows/eval.yml.

    uv run python eval/retrieval_regression.py                    # Qdrant + embedding API 필요
    uv run python eval/retrieval_regression.py --baseline 0.8929 --tolerance 0.02 --out eval/results/retrieval.csv
"""

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.event_loop import run_async  # noqa: E402

BASELINE_RECALL_AT_5 = 0.8929
TOLERANCE = 0.02
GOLDEN_SET = Path(__file__).resolve().parent / "golden_set_v2.jsonl"


def load_items(path: Path = GOLDEN_SET) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        items = [json.loads(line) for line in handle if line.strip()]
    return [item for item in items if item.get("answerable") and item.get("answer_articles")]


def score(found: list[str], answers: list[str], k: int = 5) -> dict[str, float]:
    top = found[:k]
    gold = set(answers)
    hits = [article for article in top if article in gold]
    first = next((rank for rank, article in enumerate(top, start=1) if article in gold), None)
    return {
        "hit": 1.0 if hits else 0.0,
        "recall": len(set(hits)) / len(gold) if gold else 0.0,
        "rr": 1.0 / first if first else 0.0,
    }


def aggregate(rows: list[dict[str, Any]]) -> dict[str, float]:
    n = len(rows) or 1
    return {
        "questions": len(rows),
        "Hit@5": round(sum(row["hit"] for row in rows) / n, 4),
        "Recall@5": round(sum(row["recall"] for row in rows) / n, 4),
        "MRR@5": round(sum(row["rr"] for row in rows) / n, 4),
    }


def check(summary: dict[str, float], baseline: float, tolerance: float) -> tuple[bool, str]:
    floor = round(baseline - tolerance, 4)
    recall = summary["Recall@5"]
    passed = recall >= floor
    verdict = "통과" if passed else "회귀"
    return passed, f"Recall@5 {recall:.4f} (기준 {baseline:.4f}, 하한 {floor:.4f}) -> {verdict}"


async def run(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from rag.pipeline import RAGPipeline

    pipeline = RAGPipeline.create_default()
    rows = []
    try:
        for item in items:
            # 리랭커 없이 Hybrid(Dense + BM25 + RRF)만: README 8.2의 Hybrid(C)와 같은 조건
            results = await pipeline.retriever.search(item["question"], k=5)
            found = pipeline.retriever.unique_articles(results)
            rows.append(
                {
                    "id": item["id"],
                    "type": item.get("type", ""),
                    "question": item["question"],
                    "answers": "|".join(item["answer_articles"]),
                    "top5": "|".join(found[:5]),
                    **score(found, item["answer_articles"]),
                }
            )
    finally:
        pipeline.close()
    return rows


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--baseline", type=float, default=BASELINE_RECALL_AT_5)
    parser.add_argument("--tolerance", type=float, default=TOLERANCE)
    parser.add_argument("--out", type=Path, default=Path("eval/results/retrieval_regression.csv"))
    parser.add_argument("--summary", type=Path, default=None, help="요약 JSON 저장 경로")
    args = parser.parse_args(argv)

    rows = run_async(run(load_items()))
    summary = aggregate(rows)
    passed, message = check(summary, args.baseline, args.tolerance)
    summary.update({"baseline": args.baseline, "tolerance": args.tolerance, "passed": passed})
    write_csv(args.out, rows)
    if args.summary:
        args.summary.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    print(message)
    misses = [row for row in rows if row["recall"] < 1]
    if misses:
        print("\n정답 조문을 다 찾지 못한 문항:")
        for row in misses:
            print(f"- {row['id']} {row['question']} 정답 {row['answers']} / 검색 {row['top5']}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
