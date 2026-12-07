"""A/A-adjusted paired log-speedup statistics for campaign evidence.

The helper is operator-neutral: it consumes per-workload baseline/candidate
medians and the measured A/A percentage, subtracts the A/A noise from the
absolute log effect, and reports a geometric effect with a 95% CI. It does
not decide a promotion; a campaign policy does that.
"""

from __future__ import annotations

import math
import statistics
from typing import Any, Iterable

# Two-sided 95% t critical values for df=1..30; normal approximation above.
_T975 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
    6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
    11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131,
    16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
    21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060,
    26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042,
}
_NORMAL_975 = 1.959964


class PairedStatsError(ValueError):
    """The paired-statistics input is missing or malformed."""


def _number(value: Any, *, positive: bool = False) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    return value > 0 if positive else True


def _t_critical(df: int) -> float:
    return _T975.get(df, _NORMAL_975)


def _summarize(values: list[float], confidence: float) -> dict:
    count = len(values)
    if count < 2:
        raise PairedStatsError(
            f"paired CI needs at least 2 items, got {count}")
    mean = statistics.mean(values)
    stdev = statistics.stdev(values)
    standard_error = stdev / math.sqrt(count)
    df = count - 1
    # Confidence is stored as a fraction; the table is two-sided 95%.
    critical = _t_critical(df) if abs(confidence - 0.95) < 1e-9 else (
        _t_critical(df) * (confidence / 0.95))
    low = mean - critical * standard_error
    high = mean + critical * standard_error
    return {
        "n": count,
        "mean_log": mean,
        "stdev_log": stdev,
        "se_log": standard_error,
        "t_critical": critical,
        "ci_low_log": low,
        "ci_high_log": high,
        "geometric_speedup": math.exp(mean),
        "geometric_ci_low": math.exp(low),
        "geometric_ci_high": math.exp(high),
    }


def paired_log_speedup_ci(rows: Iterable[dict], *,
                          confidence: float = 0.95,
                          mde_pct: float | None = None) -> dict:
    """Computes the A/A-adjusted paired log-speedup CI.

    Each row needs `baseline_median_ms`, `candidate_median_ms` and
    `aa_measured_pct`. `name`/`family` are optional labels. The adjustment is
    `sign(x) * max(abs(x) - log(1 + aa/100), 0)`, so noise cannot be counted
    as a speedup.
    """
    if not 0.5 < confidence < 1.0:
        raise PairedStatsError("confidence must be between 0.5 and 1.0")
    items: list[dict] = []
    families: dict[str, list[float]] = {}
    aa_values: list[float] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise PairedStatsError(f"row {index}: expected an object")
        baseline = row.get("baseline_median_ms")
        candidate = row.get("candidate_median_ms")
        aa_pct = row.get("aa_measured_pct")
        if not _number(baseline, positive=True):
            raise PairedStatsError(
                f"row {index}: baseline_median_ms must be positive")
        if not _number(candidate, positive=True):
            raise PairedStatsError(
                f"row {index}: candidate_median_ms must be positive")
        if not _number(aa_pct) or aa_pct < 0:
            raise PairedStatsError(
                f"row {index}: aa_measured_pct must be non-negative")
        log_speedup = math.log(baseline / candidate)
        aa_log = math.log1p(aa_pct / 100.0)
        adjusted = math.copysign(max(abs(log_speedup) - aa_log, 0.0),
                                 log_speedup)
        name = row.get("name", f"row_{index}")
        family = row.get("family", "pooled")
        item = {
            "name": name,
            "family": family,
            "baseline_median_ms": baseline,
            "candidate_median_ms": candidate,
            "aa_measured_pct": aa_pct,
            "log_speedup": log_speedup,
            "aa_log": aa_log,
            "adjusted_log_speedup": adjusted,
            "geometric_speedup": math.exp(adjusted),
        }
        items.append(item)
        families.setdefault(family, []).append(adjusted)
        aa_values.append(aa_pct)
    if len(items) < 2:
        raise PairedStatsError(
            f"paired CI needs at least 2 items, got {len(items)}")
    result = _summarize([item["adjusted_log_speedup"] for item in items],
                        confidence)
    result["aa_adjusted"] = True
    result["mean_aa_pct"] = statistics.mean(aa_values)
    result["items"] = items
    result["families"] = {
        family: _summarize(values, confidence)
        for family, values in sorted(families.items()) if len(values) >= 2
    }
    result["family_counts"] = {
        family: len(values) for family, values in sorted(families.items())
    }
    if mde_pct is not None:
        if not _number(mde_pct, positive=True):
            raise PairedStatsError("mde_pct must be positive")
        result["mde_pct"] = mde_pct
        result["mde_geometric"] = 1.0 + mde_pct / 100.0
        result["mde_exceeded"] = result["geometric_ci_low"] > (
            1.0 + mde_pct / 100.0)
    return result
