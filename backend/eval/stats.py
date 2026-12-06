"""Small statistics helpers for the evaluation scripts (no SciPy needed)."""

import math
from collections import Counter
from collections.abc import Sequence


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a proportion (95% by default).

    Better than the normal approximation for small n and rates near 0 or 1,
    which is exactly the case for 30-question evaluations.
    """
    if total <= 0:
        return (0.0, 0.0)
    if not 0 <= successes <= total:
        raise ValueError("successes must be between 0 and total")
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return (max(0.0, round(centre - margin, 4)), min(1.0, round(centre + margin, 4)))


def proportion(successes: int, total: int) -> dict[str, float | int]:
    low, high = wilson_interval(successes, total)
    return {
        "rate": round(successes / total, 4) if total else 0.0,
        "successes": successes,
        "total": total,
        "ci95_low": low,
        "ci95_high": high,
    }


def cohen_kappa(rater_a: Sequence, rater_b: Sequence, *, weights: str | None = None) -> float:
    """Cohen's kappa between two raters.

    `weights="quadratic"` gives weighted kappa for ordinal scores such as 0/1/2,
    where a 0-vs-2 disagreement counts more than 0-vs-1.
    """
    if len(rater_a) != len(rater_b):
        raise ValueError("raters must score the same items")
    n = len(rater_a)
    if n == 0:
        raise ValueError("no items to compare")
    labels = sorted(set(rater_a) | set(rater_b), key=str)
    if len(labels) == 1:
        return 1.0
    index = {label: position for position, label in enumerate(labels)}
    k = len(labels)

    def weight(i: int, j: int) -> float:
        if weights is None:
            return 0.0 if i == j else 1.0
        if weights == "quadratic":
            return ((i - j) / (k - 1)) ** 2
        if weights == "linear":
            return abs(i - j) / (k - 1)
        raise ValueError(f"unknown weights: {weights}")

    observed = Counter((index[a], index[b]) for a, b in zip(rater_a, rater_b))
    count_a = Counter(index[a] for a in rater_a)
    count_b = Counter(index[b] for b in rater_b)
    observed_disagreement = sum(weight(i, j) * c for (i, j), c in observed.items()) / n
    expected_disagreement = sum(
        weight(i, j) * count_a[i] * count_b[j] for i in range(k) for j in range(k)
    ) / (n * n)
    if expected_disagreement == 0:
        return 1.0
    return round(1 - observed_disagreement / expected_disagreement, 4)


def interpret_kappa(value: float) -> str:
    """Landis & Koch (1977) bands."""
    if value < 0:
        return "poor"
    for limit, label in ((0.2, "slight"), (0.4, "fair"), (0.6, "moderate"), (0.8, "substantial")):
        if value <= limit:
            return label
    return "almost perfect"
