"""Pure-Python statistics over recorded metric series.

Kept dependency-free (no numpy/pandas) so the analysis logic is easy to
read and trivially unit-testable.
"""

from __future__ import annotations

from statistics import mean

SPARK_CHARS = "▁▂▃▄▅▆▇█"


def summarize(values: list[float]) -> dict:
    """Min / max / mean / latest for a series."""
    if not values:
        raise ValueError("cannot summarize an empty series")
    return {
        "count": len(values),
        "min": min(values),
        "max": max(values),
        "mean": round(mean(values), 2),
        "latest": values[-1],
    }


def trend_slope(values: list[float]) -> float:
    """Least-squares slope per observation. Positive means rising."""
    n = len(values)
    if n < 2:
        return 0.0
    xs = range(n)
    x_mean = (n - 1) / 2
    y_mean = mean(values)
    denom = sum((x - x_mean) ** 2 for x in xs)
    num = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, values))
    return num / denom


def trend_direction(values: list[float], flat_threshold: float = 0.05) -> str:
    """Classify a series as rising, falling, or stable.

    The threshold is relative to the series mean, so it adapts to the
    metric's scale (a 0.5 °C/step drift matters; 0.5 AQI does not).
    """
    slope = trend_slope(values)
    scale = abs(mean(values)) or 1.0
    if abs(slope) / scale < flat_threshold:
        return "stable"
    return "rising" if slope > 0 else "falling"


def sparkline(values: list[float]) -> str:
    """Render a unicode sparkline, e.g. ▁▂▄▆█."""
    if not values:
        return ""
    lo, hi = min(values), max(values)
    if hi == lo:
        return SPARK_CHARS[0] * len(values)
    span = hi - lo
    out = []
    for v in values:
        idx = int((v - lo) / span * (len(SPARK_CHARS) - 1))
        out.append(SPARK_CHARS[idx])
    return "".join(out)
