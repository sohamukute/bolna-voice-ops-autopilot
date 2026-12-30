"""Statistical helpers: Wilson 95% confidence intervals, rate formatting, and latency histograms."""

from __future__ import annotations

import math
from collections.abc import Sequence


def wilson_ci(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """Return (lower, upper) Wilson score confidence interval bounds in [0.0, 1.0]."""
    if n <= 0:
        return (0.0, 0.0)
    k = max(0, min(k, n))
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    margin = (z / denom) * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)
    return (round(max(0.0, center - margin), 4), round(min(1.0, center + margin), 4))


def rate_with_ci(k: int, n: int) -> dict[str, float | int | str]:
    lo, hi = wilson_ci(k, n)
    pct = round((k / n) * 100.0, 1) if n > 0 else 0.0
    return {
        "k": k,
        "n": n,
        "rate": round(k / n, 4) if n > 0 else 0.0,
        "ci_low": lo,
        "ci_high": hi,
        "display": f"{k}/{n} ({pct:.1f}%, 95% CI {lo*100:.1f}–{hi*100:.1f}%)",
    }


def latency_histogram(values: Sequence[float], edges: Sequence[float] | None = None) -> list[dict[str, float | int | str]]:
    """Bucket turn latencies into fixed ms bins for ops-console distribution plots."""
    if edges is None:
        edges = [0, 500, 750, 1000, 1250, 1500, 2000, 2500, 3500, 10000]
    counts = [0] * (len(edges) - 1)
    for v in values:
        placed = False
        for i in range(len(edges) - 1):
            if edges[i] <= v < edges[i + 1]:
                counts[i] += 1
                placed = True
                break
        if not placed and v >= edges[-1]:
            counts[-1] += 1
    out: list[dict[str, float | int | str]] = []
    for i, c in enumerate(counts):
        lo, hi = edges[i], edges[i + 1]
        label = f"{lo}-{hi}" if hi < 10000 else f"{lo}+"
        out.append({"label": label, "lo_ms": lo, "hi_ms": hi, "count": c})
    return out
