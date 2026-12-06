import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.ai_model import get_llm_model
from eval.stats import proportion
from rag.pipeline import RAGPipeline, is_abstention
from rag.retry import retry_rate_limit
from common.event_loop import run_async  # noqa: E402


DEFAULT_GOLDEN_SET = ROOT / "eval" / "golden_set_v2.jsonl"
DEFAULT_RESULT_DIR = ROOT / "eval" / "results"


@dataclass
class JudgeScore:
    correctness: int
    relevance: int
    faithfulness: int
    hallucination: bool
    reason: str


def load_golden_set(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def parse_json_object(text: str) -> dict[str, Any]:
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise ValueError(f"Judge JSON을 찾지 못했습니다: {text[:300]}")
    return json.loads(match.group())


async def judge_answer(
    judge: Any,
    item: dict[str, Any],
    answer: str,
    sources: list[dict[str, str]],
    *,
    max_retries: int,
    wait_seconds: int,
) -> JudgeScore:
    evidence = "\n\n".join(
        f"[{source['source_id']}] {source['article']} {source['title']}\n"
        f"{source['content']}"
        for source in sources
    )[:16000]
    prompt = f"""다음 AI 기본법 답변을 평가하세요.

질문: {item['question']}
정답 핵심: {json.dumps(item['answer_points'], ensure_ascii=False)}
정답 조문: {json.dumps(item['answer_articles'], ensure_ascii=False)}
답변: {answer}
검색 근거:
{evidence}

0~2 정수로 채점하세요.
- correctness: 핵심 내용과 조건의 정확성
- relevance: 질문에 직접 답하는 정도
- faithfulness: 답변의 핵심 주장이 검색 근거로 뒷받침되는 정도
- hallucination: 검색 근거에 없는 법률 사실을 단정했으면 true

JSON 객체만 출력하세요:
{{"correctness": 0, "relevance": 0, "faithfulness": 0,
  "hallucination": false, "reason": "간단한 근거"}}
"""
    response = await retry_rate_limit(
        lambda: judge.ainvoke(
            [
                ("system", "당신은 법률 RAG 평가자입니다. 반드시 JSON만 출력하세요."),
                ("human", prompt),
            ]
        ),
        label="LLM Judge",
        max_retries=max_retries,
        wait_seconds=wait_seconds,
    )
    parsed = parse_json_object(str(response.content))
    scores = {
        name: max(0, min(2, int(parsed[name])))
        for name in ("correctness", "relevance", "faithfulness")
    }
    return JudgeScore(
        **scores,
        hallucination=bool(parsed["hallucination"]),
        reason=str(parsed.get("reason", "")),
    )


async def evaluate_answer_quality(
    pipeline: RAGPipeline,
    judge: Any,
    items: list[dict[str, Any]],
    *,
    use_reranking: bool,
    runs: int = 1,
) -> list[dict[str, Any]]:
    """Answer and judge every item `runs` times (answer cache bypassed)."""
    rows = []
    jobs = [(run, item) for run in range(1, runs + 1) for item in items]
    for index, (run, item) in enumerate(jobs, start=1):
        result = await pipeline.answer(
            item["question"],
            use_reranking=use_reranking,
            bypass_cache=True,
        )
        source_dicts = [source.as_dict() for source in result.sources]
        score = await judge_answer(
            judge,
            item,
            result.answer,
            source_dicts,
            max_retries=pipeline.max_retries,
            wait_seconds=pipeline.retry_wait_seconds,
        )
        rows.append(
            {
                "question_id": item["id"],
                "run": run,
                "question": item["question"],
                "method": result.method,
                "correctness": score.correctness,
                "relevance": score.relevance,
                "faithfulness": score.faithfulness,
                "hallucination": score.hallucination,
                "judge_reason": score.reason,
                "answer": result.answer,
                "gold_articles": json.dumps(item["answer_articles"], ensure_ascii=False),
                "retrieved_articles": json.dumps(result.retrieved_articles, ensure_ascii=False),
                "sources": json.dumps(source_dicts, ensure_ascii=False),
                "processing_ms": result.processing_ms,
                "input_tokens": result.model_usage.get("input_tokens"),
                "output_tokens": result.model_usage.get("output_tokens"),
                "total_tokens": result.model_usage.get("total_tokens"),
            }
        )
        print(f"[답변 평가 {index}/{len(jobs)}] run {run} {item['id']} 완료")
    return rows


async def evaluate_abstention(
    pipeline: RAGPipeline,
    items: list[dict[str, Any]],
    *,
    use_reranking: bool,
) -> list[dict[str, Any]]:
    rows = []
    for index, item in enumerate(items, start=1):
        result = await pipeline.answer(
            item["question"],
            use_reranking=use_reranking,
            bypass_cache=True,
        )
        abstained = is_abstention(result.answer)
        rows.append(
            {
                "question_id": item["id"],
                "question": item["question"],
                "expected_abstention": True,
                "abstained": abstained,
                "correct": abstained,
                "answer": result.answer,
                "retrieved_articles": json.dumps(result.retrieved_articles, ensure_ascii=False),
                "processing_ms": result.processing_ms,
                "total_tokens": result.model_usage.get("total_tokens"),
            }
        )
        print(f"[Abstention {index}/{len(items)}] {item['id']} 완료: {abstained}")
    return rows


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


HUMAN_TEMPLATE_FIELDS = (
    "question_id", "run", "question", "answer", "gold_articles",
    "judge_correctness", "judge_faithfulness", "judge_hallucination",
    "human_correctness", "human_faithfulness", "human_hallucination", "human_notes",
)


def summarize_quality(
    answer_rows: list[dict[str, Any]],
    abstention_rows: list[dict[str, Any]],
    compliance: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Means of the 0-2 judge scores plus Wilson 95% intervals for the rates.

    A "pass" is a score of 2 (fully correct / fully grounded). With several runs per
    question, `consistency` is the share of questions whose correctness score was the
    same in every run.
    """
    n = len(answer_rows)
    if n == 0:
        raise ValueError("no answer rows")

    def mean(key: str) -> float:
        return round(sum(row[key] for row in answer_rows) / n, 4)

    by_question: dict[str, set[int]] = {}
    for row in answer_rows:
        by_question.setdefault(row["question_id"], set()).add(row["correctness"])
    stable = sum(1 for scores in by_question.values() if len(scores) == 1)
    tokens = [row["total_tokens"] for row in answer_rows if row.get("total_tokens") is not None]
    summary: dict[str, Any] = {
        "judge": "LLM Judge (사람 검수 필요: human_scoring 템플릿과 eval/agreement.py)",
        "answer_question_count": len(by_question),
        "runs": max(row.get("run", 1) for row in answer_rows),
        "answer_rows": n,
        "average_correctness": mean("correctness"),
        "average_relevance": mean("relevance"),
        "average_faithfulness": mean("faithfulness"),
        "correct": proportion(sum(row["correctness"] == 2 for row in answer_rows), n),
        "faithful": proportion(sum(row["faithfulness"] == 2 for row in answer_rows), n),
        "hallucination": proportion(sum(bool(row["hallucination"]) for row in answer_rows), n),
        "consistency": proportion(stable, len(by_question)),
        "average_processing_ms": round(sum(row["processing_ms"] for row in answer_rows) / n, 1),
        "average_total_tokens": round(sum(tokens) / len(tokens), 1) if tokens else None,
    }
    if abstention_rows:
        summary["abstention"] = proportion(
            sum(bool(row["correct"]) for row in abstention_rows), len(abstention_rows)
        )
    if compliance is not None:
        summary["compliance"] = compliance
    return summary


def human_template_rows(answer_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "question_id": row["question_id"],
            "run": row.get("run", 1),
            "question": row["question"],
            "answer": row["answer"],
            "gold_articles": row["gold_articles"],
            "judge_correctness": row["correctness"],
            "judge_faithfulness": row["faithfulness"],
            "judge_hallucination": row["hallucination"],
            "human_correctness": "",
            "human_faithfulness": "",
            "human_hallucination": "",
            "human_notes": "",
        }
        for row in answer_rows
    ]


async def evaluate_compliance() -> dict[str, Any]:
    """Compliance agent decision accuracy on eval/compliance_set.jsonl, with a Wilson CI."""
    from eval.run_compliance import predict
    from eval.score_compliance import load_cases, score_predictions

    cases = load_cases()
    predictions = await predict(cases, rule_baseline=False)
    scores, summary = score_predictions(cases, predictions)
    summary["decision"] = proportion(sum(score.decision_correct for score in scores), len(scores))
    return summary


def markdown_summary(summary: dict[str, Any]) -> str:
    def rate(item: dict[str, Any]) -> str:
        return f"{item['rate']:.1%} ({item['successes']}/{item['total']}, 95% CI {item['ci95_low']:.1%}~{item['ci95_high']:.1%})"

    lines = [
        "| 지표 | 값 |",
        "|---|---|",
        f"| 문항 × 반복 | {summary['answer_question_count']} × {summary['runs']} = {summary['answer_rows']} |",
        f"| 평균 correctness / relevance / faithfulness (0~2) | {summary['average_correctness']:.2f} / "
        f"{summary['average_relevance']:.2f} / {summary['average_faithfulness']:.2f} |",
        f"| 정답(correctness=2) 비율 | {rate(summary['correct'])} |",
        f"| 근거 충실(faithfulness=2) 비율 | {rate(summary['faithful'])} |",
        f"| 환각 비율 | {rate(summary['hallucination'])} |",
        f"| 반복 간 일관성 | {rate(summary['consistency'])} |",
    ]
    if "abstention" in summary:
        lines.append(f"| 범위 밖 질문 거절 정확도 | {rate(summary['abstention'])} |")
    if "compliance" in summary:
        lines.append(f"| 컴플라이언스 판정 정확도 | {rate(summary['compliance']['decision'])} |")
    return "\n".join(lines) + "\n"


async def main() -> None:
    parser = argparse.ArgumentParser(description="AI 기본법 답변 및 Abstention 평가")
    parser.add_argument("--golden-set", type=Path, default=DEFAULT_GOLDEN_SET)
    parser.add_argument("--answer-count", type=int, default=30)
    parser.add_argument("--runs", type=int, default=5, help="문항마다 반복 횟수(답변 캐시는 건너뜀)")
    parser.add_argument("--rerank", action="store_true")
    parser.add_argument("--with-compliance", action="store_true", help="컴플라이언스 20문항 정확도도 측정")
    parser.add_argument("--result-dir", type=Path, default=DEFAULT_RESULT_DIR)
    args = parser.parse_args()
    if args.answer_count < 10:
        raise ValueError("답변 품질 평가는 최소 10문항이어야 합니다.")
    if args.runs < 1:
        raise ValueError("--runs는 1 이상이어야 합니다.")

    golden_set = load_golden_set(args.golden_set)
    answer_items = [item for item in golden_set if item["answerable"]][
        : args.answer_count
    ]
    abstention_items = [
        item
        for item in golden_set
        if not item["answerable"] and item.get("added_in") == "v2"
    ]
    if len(abstention_items) != 5:
        raise ValueError(f"v2 범위 밖 질문은 5개여야 합니다: {len(abstention_items)}개")

    pipeline = RAGPipeline.create_default()
    judge = get_llm_model(max_tokens=500)
    try:
        answer_rows = await evaluate_answer_quality(
            pipeline,
            judge,
            answer_items,
            use_reranking=args.rerank,
            runs=args.runs,
        )
        abstention_rows = await evaluate_abstention(
            pipeline,
            abstention_items,
            use_reranking=args.rerank,
        )
    finally:
        pipeline.close()
    compliance = await evaluate_compliance() if args.with_compliance else None

    args.result_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    answer_path = args.result_dir / f"answer_quality_{timestamp}.csv"
    abstention_path = args.result_dir / f"abstention_{timestamp}.csv"
    human_path = args.result_dir / f"human_scoring_{timestamp}.csv"
    summary_path = args.result_dir / f"quality_summary_{timestamp}.json"
    report_path = args.result_dir / f"quality_summary_{timestamp}.md"
    write_csv(answer_path, answer_rows)
    write_csv(abstention_path, abstention_rows)
    write_csv(human_path, human_template_rows(answer_rows))

    summary = summarize_quality(answer_rows, abstention_rows, compliance)
    summary.update(
        {
            "answer_csv": answer_path.name,
            "abstention_csv": abstention_path.name,
            "human_scoring_csv": human_path.name,
        }
    )
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    report_path.write_text(markdown_summary(summary), encoding="utf-8")
    print(markdown_summary(summary))
    print(f"요약 저장: {summary_path}")
    print(f"사람 채점 템플릿: {human_path} (human_* 열을 채운 뒤 eval/agreement.py 실행)")


if __name__ == "__main__":
    run_async(main())
