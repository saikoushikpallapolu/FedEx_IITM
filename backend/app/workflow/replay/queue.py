"""Pure, deterministic FIFO queue replay model for rate-limit and capacity checks.

No I/O, no network, no database, and no external dependencies.

Per discrete 1-second step `t` (consistent per-second units):
    available[t] = backlog[t] + arrivals[t]
    effective_cap[t] = min(quota[t], admission_limit[t])  (or quota[t] if unpaced)
    offered[t] = min(available[t], effective_cap[t])
    request_attempts[t] = offered[t] * (1 + retries_per_item)
    completed[t] = min(offered[t], worker_capacity[t])
    backlog[t + 1] = available[t] - completed[t]
    saturated[t] = offered[t] > worker_capacity[t]

Limitations:
- Assumes a lossless FIFO queue with uniform item size and no competing clients.
- Flags capacity pressure when offered load exceeds worker capacity; it does not
  by itself prove a live outage.
- Tracks retry attempts separately from unique completed records.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Sequence

Number = int | float
SeriesOrScalar = Number | Sequence[Number]

DEFAULT_LIMITATIONS: tuple[str, ...] = (
    "Simplified lossless FIFO queue assumes uniform items and no competing consumers.",
    "Capacity saturation flags predicted worker pressure, not a confirmed live outage.",
    "Retry attempts are accounted separately from unique completed records.",
)


def _check_number(value: object, name: str, *, allow_zero: bool = True) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite numeric value (bool rejected).")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"{name} must be finite.")
    if allow_zero:
        if num < 0:
            raise ValueError(f"{name} must be non-negative.")
    elif num <= 0:
        raise ValueError(f"{name} must be positive.")
    return num


def _check_duration(duration_s: object) -> int:
    if isinstance(duration_s, bool) or not isinstance(duration_s, int):
        raise ValueError("duration_s must be a positive integer.")
    if duration_s <= 0:
        raise ValueError("duration_s must be positive.")
    return duration_s


def _expand(value: SeriesOrScalar, duration_s: int, name: str) -> tuple[float, ...]:
    if isinstance(value, (str, bytes)):
        raise ValueError(f"{name} must be a number or numeric sequence.")
    if isinstance(value, Sequence):
        if len(value) != duration_s:
            raise ValueError(
                f"{name} length ({len(value)}) must match duration_s ({duration_s})."
            )
        return tuple(_check_number(item, f"{name}[{i}]") for i, item in enumerate(value))
    scalar = _check_number(value, name)
    return (scalar,) * duration_s


@dataclass(frozen=True)
class DrainEstimate:
    """Constant-rate estimate for clearing an existing backlog."""

    backlog: float
    arrival_rate: float
    sustainable_rate: float
    spare_throughput: float
    can_drain: bool
    drain_seconds: float | None
    reason: str
    time_unit: str = "second"

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class QueueStep:
    """One simulated 1-second interval."""

    second: int
    backlog_start: float
    arrivals: float
    available: float
    quota: float
    admission_limit: float | None
    offered: float
    request_attempts: float
    retry_attempts: float
    worker_capacity: float
    completed: float
    backlog_end: float
    overload: float
    saturated: bool
    binding_limit: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class QueueReplayResult:
    """Aggregated result and step trace for one bounded FIFO queue replay."""

    duration_s: int
    time_unit: str
    initial_backlog: float
    final_backlog: float
    backlog_delta: float
    peak_backlog: float
    peak_offered: float
    peak_overload: float
    min_worker_headroom: float
    saturated: bool
    saturated_steps: int
    total_arrivals: float
    total_completed: float
    total_request_attempts: float
    total_retry_attempts: float
    retries_per_item: float
    can_drain: bool
    first_drained_second: int | None
    constant_rate_drain_seconds: float | None
    drain_reason: str
    steps: tuple[QueueStep, ...]
    limitations: tuple[str, ...] = DEFAULT_LIMITATIONS

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["steps"] = [step.to_dict() for step in self.steps]
        data["limitations"] = list(self.limitations)
        return data


def estimate_drain_time(
    backlog: Number,
    arrival_rate: Number,
    sustainable_rate: Number,
) -> DrainEstimate:
    """Estimate seconds needed to clear `backlog` under constant per-second rates."""
    q = _check_number(backlog, "backlog")
    arr = _check_number(arrival_rate, "arrival_rate")
    cap = _check_number(sustainable_rate, "sustainable_rate")
    spare = cap - arr

    if q == 0.0:
        return DrainEstimate(
            backlog=q,
            arrival_rate=arr,
            sustainable_rate=cap,
            spare_throughput=spare,
            can_drain=spare >= 0.0,
            drain_seconds=0.0 if spare >= 0.0 else None,
            reason=(
                "no backlog to drain"
                if spare >= 0.0
                else "cannot drain under these assumptions"
            ),
        )

    if spare <= 0.0:
        return DrainEstimate(
            backlog=q,
            arrival_rate=arr,
            sustainable_rate=cap,
            spare_throughput=spare,
            can_drain=False,
            drain_seconds=None,
            reason="cannot drain under these assumptions",
        )

    return DrainEstimate(
        backlog=q,
        arrival_rate=arr,
        sustainable_rate=cap,
        spare_throughput=spare,
        can_drain=True,
        drain_seconds=q / spare,
        reason="backlog drains at constant spare throughput",
    )


def _binding_limit(
    available: float,
    quota: float,
    admission: float | None,
    worker_capacity: float,
    completed: float,
) -> str:
    if completed == worker_capacity and worker_capacity < available and (
        worker_capacity < quota and (admission is None or worker_capacity < admission)
    ):
        return "worker_capacity"
    if admission is not None and completed == admission and admission < quota and admission < available:
        return "admission_limit"
    if completed == quota and quota < available:
        return "quota"
    return "demand"


def simulate_queue(
    *,
    arrivals: SeriesOrScalar,
    quota: SeriesOrScalar,
    worker_capacity: SeriesOrScalar,
    initial_backlog: Number = 0,
    duration_s: int = 300,
    admission_limit: SeriesOrScalar | None = None,
    retries_per_item: Number = 0.0,
) -> QueueReplayResult:
    """Run a bounded discrete-time FIFO queue replay in consistent per-second units."""
    horizon = _check_duration(duration_s)
    backlog = _check_number(initial_backlog, "initial_backlog")
    retry_factor = _check_number(retries_per_item, "retries_per_item")

    arr_series = _expand(arrivals, horizon, "arrivals")
    quota_series = _expand(quota, horizon, "quota")
    cap_series = _expand(worker_capacity, horizon, "worker_capacity")
    adm_series = (
        _expand(admission_limit, horizon, "admission_limit")
        if admission_limit is not None
        else None
    )

    start_backlog = backlog
    steps: list[QueueStep] = []
    peak_backlog = backlog
    peak_offered = 0.0
    peak_overload = 0.0
    min_headroom = math.inf
    saturated_steps = 0
    total_arrivals = 0.0
    total_completed = 0.0
    total_attempts = 0.0
    total_retries = 0.0
    first_drained: int | None = 0 if backlog == 0.0 else None

    for t in range(horizon):
        arr = arr_series[t]
        q = quota_series[t]
        cap = cap_series[t]
        adm = adm_series[t] if adm_series is not None else None

        available = backlog + arr
        upstream_cap = min(q, adm) if adm is not None else q
        offered = min(available, upstream_cap)
        retry_attempts = offered * retry_factor
        request_attempts = offered + retry_attempts
        completed = min(offered, cap)
        backlog_end = available - completed
        overload = max(0.0, offered - cap)
        saturated = offered > cap
        headroom = cap - offered

        binding = _binding_limit(available, q, adm, cap, completed)
        steps.append(
            QueueStep(
                second=t,
                backlog_start=backlog,
                arrivals=arr,
                available=available,
                quota=q,
                admission_limit=adm,
                offered=offered,
                request_attempts=request_attempts,
                retry_attempts=retry_attempts,
                worker_capacity=cap,
                completed=completed,
                backlog_end=backlog_end,
                overload=overload,
                saturated=saturated,
                binding_limit=binding,
            )
        )

        peak_backlog = max(peak_backlog, backlog_end)
        peak_offered = max(peak_offered, offered)
        peak_overload = max(peak_overload, overload)
        min_headroom = min(min_headroom, headroom)
        if saturated:
            saturated_steps += 1
        if first_drained is None and backlog_end == 0.0:
            first_drained = t + 1

        total_arrivals += arr
        total_completed += completed
        total_attempts += request_attempts
        total_retries += retry_attempts
        backlog = backlog_end

    # Constant-rate drain summary uses the mean arrival/effective rates over the horizon.
    mean_arr = total_arrivals / horizon
    mean_quota = sum(quota_series) / horizon
    mean_cap = sum(cap_series) / horizon
    effective_rate = min(mean_quota, mean_cap)
    if adm_series is not None:
        effective_rate = min(effective_rate, sum(adm_series) / horizon)
    drain = estimate_drain_time(start_backlog, mean_arr, effective_rate)

    return QueueReplayResult(
        duration_s=horizon,
        time_unit="second",
        initial_backlog=start_backlog,
        final_backlog=backlog,
        backlog_delta=backlog - start_backlog,
        peak_backlog=peak_backlog,
        peak_offered=peak_offered,
        peak_overload=peak_overload,
        min_worker_headroom=min_headroom,
        saturated=saturated_steps > 0,
        saturated_steps=saturated_steps,
        total_arrivals=total_arrivals,
        total_completed=total_completed,
        total_request_attempts=total_attempts,
        total_retry_attempts=total_retries,
        retries_per_item=retry_factor,
        can_drain=drain.can_drain,
        first_drained_second=first_drained,
        constant_rate_drain_seconds=drain.drain_seconds,
        drain_reason=drain.reason,
        steps=tuple(steps),
    )
