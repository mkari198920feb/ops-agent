"""Tests for SLO calculation tools."""

from __future__ import annotations

import pytest

from ops_agent.tools.slo import (
    BurnRateResult,
    calculate_burn_rate,
    error_budget_remaining,
    latency_percentile_from_histogram,
)


class TestCalculateBurnRate:
    def test_baseline_burn_rate_at_slo_boundary(self):
        # error rate == allowed error rate → burn rate exactly 1.0
        result = calculate_burn_rate(error_rate_pct=0.1, slo_target_pct=99.9)
        assert result.burn_rate == pytest.approx(1.0, rel=1e-6)

    def test_zero_errors_within_budget(self):
        result = calculate_burn_rate(error_rate_pct=0.0, slo_target_pct=99.9)
        assert result.burn_rate == 0.0
        assert result.time_to_exhaustion_hours is None
        assert result.budget_remaining_pct > 0

    def test_high_burn_rate_triggers_alerts(self):
        # 2% error rate on 99.9% SLO → 20x burn rate, should alert on both windows
        result = calculate_burn_rate(error_rate_pct=2.0, slo_target_pct=99.9)
        assert result.burn_rate == pytest.approx(20.0, rel=1e-6)
        assert result.is_alerting_1h is True
        assert result.is_alerting_6h is True

    def test_moderate_burn_rate_alerts_only_6h(self):
        # 0.6% error on 99.9% SLO → 6x burn rate: triggers 6h but not 1h (14.4x threshold)
        result = calculate_burn_rate(error_rate_pct=0.6, slo_target_pct=99.9)
        assert result.burn_rate == pytest.approx(6.0, rel=1e-6)
        assert result.is_alerting_1h is False
        assert result.is_alerting_6h is True

    def test_time_to_exhaustion_calculated_when_burning(self):
        result = calculate_burn_rate(error_rate_pct=2.0, slo_target_pct=99.9)
        assert result.time_to_exhaustion_hours is not None
        assert result.time_to_exhaustion_hours > 0

    def test_invalid_error_rate_raises(self):
        with pytest.raises(ValueError):
            calculate_burn_rate(error_rate_pct=101.0)

    def test_invalid_slo_raises(self):
        with pytest.raises(ValueError):
            calculate_burn_rate(error_rate_pct=1.0, slo_target_pct=100.0)

    def test_summary_returns_string(self):
        result = calculate_burn_rate(error_rate_pct=0.5)
        s = result.summary()
        assert isinstance(s, str)
        assert "Burn rate" in s


class TestErrorBudgetRemaining:
    def test_perfect_service_full_budget(self):
        result = error_budget_remaining(
            slo_target_pct=99.9,
            total_requests=1_000_000,
            failed_requests=0,
        )
        assert result["within_slo"] is True
        assert result["budget_remaining_pct"] == pytest.approx(100.0)

    def test_exceeding_budget(self):
        # 99.9% SLO allows 1000 failures per million; 2000 failures → over budget
        result = error_budget_remaining(
            slo_target_pct=99.9,
            total_requests=1_000_000,
            failed_requests=2_000,
        )
        assert result["within_slo"] is False
        assert result["budget_consumed_pct"] > 100.0 or result["budget_remaining_pct"] == 0.0

    def test_exactly_at_budget(self):
        result = error_budget_remaining(
            slo_target_pct=99.9,
            total_requests=1_000_000,
            failed_requests=1_000,
        )
        assert result["within_slo"] is True
        assert result["remaining_failures"] == 0

    def test_zero_requests(self):
        result = error_budget_remaining(
            slo_target_pct=99.9,
            total_requests=0,
            failed_requests=0,
        )
        assert result["actual_error_rate_pct"] == 0.0


class TestLatencyPercentile:
    def test_p99_basic(self):
        # 100 requests all in the 0-100ms bucket
        buckets = [(100.0, 100), (500.0, 100), (float("inf"), 100)]
        p99 = latency_percentile_from_histogram(buckets, percentile=99.0)
        assert p99 is not None
        assert p99 <= 100.0

    def test_empty_buckets_returns_none(self):
        assert latency_percentile_from_histogram([]) is None

    def test_zero_count_returns_none(self):
        assert latency_percentile_from_histogram([(100.0, 0), (float("inf"), 0)]) is None

    def test_p50_midpoint(self):
        # uniform distribution: 50 in first bucket, 50 in second
        buckets = [(100.0, 50), (200.0, 100), (float("inf"), 100)]
        p50 = latency_percentile_from_histogram(buckets, percentile=50.0)
        assert p50 is not None
        assert 0 <= p50 <= 100.0
