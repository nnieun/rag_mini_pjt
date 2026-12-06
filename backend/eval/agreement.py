"""Judge-vs-human agreement on a filled human_scoring_*.csv.

    uv run python eval/agreement.py eval/results/human_scoring_<시각>.csv

Rows whose human_* cell is empty are skipped for that metric. Prints Cohen's kappa
(quadratic-weighted for the 0-2 scores, plain for hallucination) and the exact
agreement rate, with the Landis & Koch label.
"""

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.stats import cohen_kappa, interpret_kappa, proportion  # noqa: E402

METRICS = {
    "correctness": "quadratic",
    "faithfulness": "quadratic",
    "hallucination": None,
}


def _value(raw: str, metric: str):
    text = str(raw).strip().lower()
    if metric == "hallucination":
        return text in {"true", "1", "y", "yes", "o", "예"}
    return int(float(text))


def agreement(rows: list[dict[str, str]]) -> dict[str, dict]:
    result = {}
    for metric, weights in METRICS.items():
        pairs = [
            (_value(row[f"judge_{metric}"], metric), _value(row[f"human_{metric}"], metric))
            for row in rows
            if str(row.get(f"human_{metric}", "")).strip()
        ]
        if not pairs:
            continue
        judge, human = zip(*pairs)
        kappa = cohen_kappa(judge, human, weights=weights)
        result[metric] = {
            "items": len(pairs),
            "kappa": kappa,
            "kappa_weights": weights or "none",
            "interpretation": interpret_kappa(kappa),
            "exact_agreement": proportion(sum(a == b for a, b in pairs), len(pairs)),
        }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("csv_path", type=Path)
    args = parser.parse_args()
    with args.csv_path.open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    result = agreement(rows)
    if not result:
        raise SystemExit("human_* 열이 비어 있습니다. 사람 채점을 먼저 채워 주세요.")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
