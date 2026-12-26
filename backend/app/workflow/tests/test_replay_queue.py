"""Unit tests for the pure FIFO queue replay model (Level 02 guide Section 11.1)."""

import math

import pytest

from backend.app.workflow.replay import estimate_drain_time, simulate_queue


def test_baseline_quota_9_grows_backlog_to_5400_after_300s():
    """arrivals 24/s, quota 9/s, worker capacity 32/s, backlog 900 -> 5,400 after 300 s."""
    res = simulate_queue(
        arrivals=24,
        quota=9,
        worker_capacity=32,
        initial_backlog=900,
        duration_s=300,
    )
    assert res.final_backlog == 5400.0
    assert res.backlog_delta == 4500.0
    assert res.peak_backlog == 5400.0
    assert res.total_arrivals == 24 * 300
    assert res.total_completed == 9 * 300
    assert res.saturated is False
    assert res.peak_offered == 9.0
    assert res.peak_overload == 0.0
    assert res.can_drain is False
    assert res.first_drained_second is None
    assert res.constant_rate_drain_seconds is None
    assert "cannot drain" in res.drain_reason
    assert res.steps[0].binding_limit == "quota"


def test_unpaced_quota_restore_48_saturates_worker_capacity_32():
    """quota restored to 48/s with no pacing offers 48/s against capacity 32/s -> saturated."""
    res = simulate_queue(
        arrivals=24,
        quota=48,
        worker_capacity=32,
        initial_backlog=900,
        duration_s=300,
    )
    assert res.saturated is True
    assert res.peak_offered == 48.0
    assert res.peak_overload == 16.0
    assert res.min_worker_headroom == -16.0
    assert res.steps[0].offered == 48.0
    assert res.steps[0].completed == 32.0
    assert res.steps[0].overload == 16.0
    assert res.steps[0].saturated is True
    assert res.steps[0].binding_limit == "worker_capacity"
    assert any("pressure" in line.lower() for line in res.limitations)


def test_paced_admission_30_drains_900_backlog_in_150s():
    """quota 48/s, paced admission 30/s, arrivals 24/s, capacity 32/s -> drains in 150 s."""
    res = simulate_queue(
        arrivals=24,
        quota=48,
        admission_limit=30,
        worker_capacity=32,
        initial_backlog=900,
        duration_s=300,
    )
    assert res.saturated is False
    assert res.peak_offered == 30.0
    assert res.peak_overload == 0.0
    assert res.min_worker_headroom == 2.0
    assert res.can_drain is True
    assert res.constant_rate_drain_seconds == 150.0
    assert res.first_drained_second == 150
    assert res.steps[149].backlog_end == 0.0
    assert res.final_backlog == 0.0
    assert res.steps[0].binding_limit == "admission_limit"
    assert res.steps[200].binding_limit == "demand"


def test_retries_tracked_separately_from_unique_completed():
    res = simulate_queue(
        arrivals=24,
        quota=48,
        admission_limit=30,
        worker_capacity=32,
        initial_backlog=900,
        duration_s=10,
        retries_per_item=0.5,
    )
    assert res.total_completed == 300.0
    assert res.total_retry_attempts == 150.0
    assert res.total_request_attempts == 450.0
    assert res.steps[0].request_attempts == 45.0
    assert res.steps[0].completed == 30.0


def test_estimate_drain_time_edges():
    zero = estimate_drain_time(0, 24, 30)
    assert zero.can_drain is True
    assert zero.drain_seconds == 0.0

    equal = estimate_drain_time(100, 24, 24)
    assert equal.can_drain is False
    assert equal.drain_seconds is None

    deficit = estimate_drain_time(0, 24, 9)
    assert deficit.can_drain is False
    assert deficit.drain_seconds is None


def test_time_varying_sequences_and_dict_serialization():
    res = simulate_queue(
        arrivals=[10, 10, 10, 10],
        quota=[5, 5, 20, 20],
        worker_capacity=[15, 15, 15, 15],
        initial_backlog=0,
        duration_s=4,
    )
    assert res.final_backlog == 0.0
    assert res.peak_backlog == 10.0
    assert res.first_drained_second == 0
    payload = res.to_dict()
    assert len(payload["steps"]) == 4
    assert isinstance(payload["limitations"], list)


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(arrivals=-1, quota=9, worker_capacity=32, duration_s=10),
        dict(arrivals=True, quota=9, worker_capacity=32, duration_s=10),
        dict(arrivals=math.nan, quota=9, worker_capacity=32, duration_s=10),
        dict(arrivals=math.inf, quota=9, worker_capacity=32, duration_s=10),
        dict(arrivals=24, quota=9, worker_capacity=32, duration_s=0),
        dict(arrivals=24, quota=9, worker_capacity=32, duration_s=True),
        dict(arrivals=[24, 24], quota=9, worker_capacity=32, duration_s=3),
        dict(arrivals=24, quota=9, worker_capacity=32, retries_per_item=-0.1, duration_s=5),
        dict(arrivals="24", quota=9, worker_capacity=32, duration_s=5),
    ],
)
def test_rejects_invalid_inputs(kwargs):
    with pytest.raises(ValueError):
        simulate_queue(**kwargs)
