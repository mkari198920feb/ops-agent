"""
SLO and error budget helpers.

These live as Python functions that the agent can call via tool_use.
Keeping the math here rather than trusting the LLM to do arithmetic correctly.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class BurnRateResult:
    burn_rate: float
    time_to_exhaustion_hours: float | None  # None if no budget being consumed
    budget_remaining_pct: float
    alert_threshold_1h: float   # 14.4x for 1h window (Google SRE book)
    alert_threshold_6h: float   # 6x for 6h window
    is_alerting_1h: bool
    is_alerting_6h: bool

    def summary(self) -> str:
        lines = [
            f"Burn rate:          {self.burn_rate:.2f}x",
            f"Budget remaining:   {self.budget_remaining_pct:.1f}%",
        ]
        if self.time_to_exhaustion_hours is not None:
            hrs = self.time_to_exhaustion_hours
            lines.append(f"Time to exhaustion: {hrs:.1f}h ({hrs/24:.1f}d)")
        else:
            lines.append("Time to exhaustion: ∞ (within budget)")

        lines.append(f"Alerting (1h/14.4x): {'YES 🔴' if self.is_alerting_1h else 'no'}")
        lines.append(f"Alerting (6h/6x):    {'YES 🔴' if self.is_alerting_6h else 'no'}")
        return "\n".join(lines)


def calculate_burn_rate(
    error_rate_pct: float,
    slo_target_pct: float = 99.9,
    window_hours: float = 1.0,
    total_budget_hours: float = 30 * 24,  # 30-day rolling window
) -> BurnRateResult:
    """
    Calculate SLO burn rate given an observed error rate.

    burn_rate = observed_error_rate / allowed_error_rate

    A burn rate of 1.0 means you're consuming budget at exactly the rate
    that would exhaust it in `total_budget_hours`. Anything above 1.0
    means you're burning faster than replenishment.

    Args:
        error_rate_pct: Observed error rate as a percentage (e.g. 2.0 for 2%)
        slo_target_pct: SLO target as a percentage (e.g. 99.9)
        window_hours: Observation window in hours
        total_budget_hours: Total error budget window (default 30 days)
    """
    allowed_error_rate_pct = 100.0 - slo_target_pct  # e.g. 0.1 for 99.9%

    if allowed_error_rate_pct <= 0:
        raise ValueError("SLO target must be < 100%")
    if error_rate_pct < 0 or error_rate_pct > 100:
        raise ValueError("error_rate_pct must be between 0 and 100")

    burn_rate = error_rate_pct / allowed_error_rate_pct

    # budget consumed so far in this window (as a fraction of total)
    budget_consumed_fraction = (error_rate_pct / 100) * (window_hours / total_budget_hours)
    budget_remaining_pct = max(0.0, (1.0 - budget_consumed_fraction) * 100)

    if burn_rate > 1.0:
        # hours until full exhaustion at current rate
        remaining_budget_fraction = budget_remaining_pct / 100
        time_to_exhaustion = (remaining_budget_fraction * total_budget_hours) / burn_rate
    else:
        time_to_exhaustion = None

    return BurnRateResult(
        burn_rate=burn_rate,
        time_to_exhaustion_hours=time_to_exhaustion,
        budget_remaining_pct=budget_remaining_pct,
        alert_threshold_1h=14.4,
        alert_threshold_6h=6.0,
        is_alerting_1h=burn_rate >= 14.4,
        is_alerting_6h=burn_rate >= 6.0,
    )


def latency_percentile_from_histogram(
    buckets: list[tuple[float, int]],
    percentile: float = 99.0,
) -> float | None:
    """
    Estimate a latency percentile from a Prometheus-style histogram.

    Args:
        buckets: List of (upper_bound_ms, cumulative_count) pairs, sorted ascending.
                 The +Inf bucket should be last.
        percentile: Target percentile (0-100), e.g. 99.0 for p99.

    Returns:
        Estimated latency in the same unit as the bucket bounds, or None if
        there's not enough data.

    Uses linear interpolation within the bucket that contains the target rank.
    Not perfectly accurate but good enough for alerting decisions.
    """
    if not buckets:
        return None

    total = buckets[-1][1]
    if total == 0:
        return None

    target_count = (percentile / 100.0) * total

    prev_bound = 0.0
    prev_count = 0

    for bound, count in buckets:
        if count >= target_count:
            # target falls in this bucket — interpolate
            if count == prev_count:
                return prev_bound
            fraction = (target_count - prev_count) / (count - prev_count)
            return prev_bound + fraction * (bound - prev_bound)
        prev_bound = bound
        prev_count = count

    # target is in the +Inf bucket — can't interpolate, return last known bound
    return buckets[-2][0] if len(buckets) >= 2 else None


def error_budget_remaining(
    slo_target_pct: float,
    total_requests: int,
    failed_requests: int,
    window_days: int = 30,
) -> dict:
    """
    Calculate remaining error budget given actual request counts.

    Returns a dict with budget stats in both absolute (request count)
    and percentage terms.
    """
    allowed_failure_rate = 1.0 - (slo_target_pct / 100.0)
    allowed_failures = math.floor(total_requests * allowed_failure_rate)
    remaining_failures = max(0, allowed_failures - failed_requests)
    actual_failure_rate = failed_requests / total_requests if total_requests > 0 else 0.0

    budget_consumed_pct = (failed_requests / allowed_failures * 100) if allowed_failures > 0 else 100.0

    return {
        "slo_target_pct": slo_target_pct,
        "total_requests": total_requests,
        "failed_requests": failed_requests,
        "actual_error_rate_pct": round(actual_failure_rate * 100, 4),
        "allowed_failures": allowed_failures,
        "remaining_failures": remaining_failures,
        "budget_consumed_pct": round(min(budget_consumed_pct, 100.0), 2),
        "budget_remaining_pct": round(max(0.0, 100.0 - budget_consumed_pct), 2),
        "within_slo": failed_requests <= allowed_failures,
    }
