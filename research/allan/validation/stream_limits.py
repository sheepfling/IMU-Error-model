"""How much can extrapolations differ after a match on every recorded averaging time?

These are conditional, retrospective tests of individual stream marginals.
The reference tolerances compare deviations, never accumulated errors.
"""

from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass
from functools import lru_cache
from hashlib import sha256
from math import sqrt
from typing import Final
from zlib import crc32

import numpy as np

from imu_error_model import AxisConfig
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from imu_catalog.qualification.transitions import process_moments
from research.allan.capture.independent import support_chains
from research.allan.capture.field_records import Support
from research.run_export import CsvRow
from .drift import WalkInterval, interval
from .field import HOURS, simulated_window
from .forecast import Point
from .stream_fits import StreamForecast

__all__ = ["Discrepancy", "Screen", "Sensitivity", "sensitivity"]

FACTORS: Final = (1.10, 1.20, 1.25, 10**LOG_TOLERANCE)
# Illustrative duration from the use question, not a time constant inferred from a device.
RELAXATION_S: Final = 7200.0


@dataclass(frozen=True, slots=True, kw_only=True)
class Screen:
    """Sampling grid, white input and allowable deviation ratio for a sensitivity experiment."""

    sample_hz: float
    original_rows: int
    tolerance_factor: float
    n: float

    def __post_init__(self) -> None:
        if not np.isfinite((self.sample_hz, self.tolerance_factor, self.n)).all():
            raise ValueError("Expected finite sampling rate, tolerance and white level")
        ####
        if self.sample_hz <= 0 or self.original_rows < 2 or self.tolerance_factor < 1 or self.n <= 0:
            raise ValueError("Invalid measurement grid, white level or tolerance")
        ####
    ####
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Discrepancy:
    """Worst retained vertex and an upper bound on deviation ratios over all original rows."""

    worst_vertex_s: float
    worst_vertex_factor: float
    source_max_factor_limit: float
####


@dataclass(frozen=True, slots=True, kw_only=True)
class _Alternative:
    role: str
    axis: AxisConfig
    discrepancy: Discrepancy
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Sensitivity:
    """Limits and their conditional projection rows for the public CSVs."""

    limits: tuple[CsvRow, ...]
    projections: tuple[CsvRow, ...]
####


@lru_cache(maxsize=4)
def _stationary_variance(dt: float, count: int) -> np.ndarray:
    """Unit stationary Allan variance for all original averaging factors, using the actual sampled process."""
    step = round(0.1 / dt)
    if not step or not np.isclose(step * dt, 0.1, atol=1e-12, rtol=0):
        raise ValueError("Expected whole native samples per tenth second")
    ####
    return np.array([process_moments(dt, m, RELAXATION_S).variance[0] for m in range(step, count * step + 1, step)])
####


def _discrepancy(screen: Screen, support: Support, drive: float, stationary: bool) -> Discrepancy:
    """Bracket the largest deviation ratio in either direction on the original CSV.

    For a line in the transformed coordinates, the worst ratio occurs at a vertex.
    For other processes bound it using both chains evaluated at every original time.
    """
    if screen.original_rows != support.rows[-1]:
        raise ValueError("Support does not span the original recording")
    ####
    dt = 1 / screen.sample_hz
    t = np.asarray(support.tau_s)
    value = t * np.square(support.deviation_si)
    white = screen.n ** 2
    bound = None
    if stationary:
        tau = 0.1 * np.arange(1, screen.original_rows + 1)
        unit = _stationary_variance(dt, len(tau))
        curve = white + tau * (drive**2 * RELAXATION_S / 2) * unit
        lower, upper = support_chains(t, np.asarray(support.deviation_si))
        low = np.interp(tau**2, t[lower] ** 2, value[lower])
        high = np.interp(tau**2, t[upper] ** 2, value[upper])
        bound = float(np.sqrt(np.maximum(curve / low, high / curve).max()))
        expected = curve[np.asarray(support.rows) - 1]
    else:
        expected = white + drive**2 * (t**2 / 3 + dt**2 / 6)
    ####
    ratio = np.sqrt(np.maximum(value / expected, expected / value))
    i = int(ratio.argmax())
    peak = float(ratio[i])
    if bound is None and peak > screen.tolerance_factor * (1 + 1e-10):
        raise ValueError("Conditional drive violates the original reading limits")
    ####
    return Discrepancy(
        worst_vertex_s=float(t[i]),
        worst_vertex_factor=peak,
        source_max_factor_limit=peak if bound is None else max(peak, bound),
    )
####


def _limits(screen: Screen, support: Support) -> WalkInterval:
    """Constrain a new diffusion coefficient with fixed earlier white input and all source rows."""
    samples = tuple(Point(x, y, y, y, 0.0) for x, y in zip(support.tau_s, support.deviation_si, strict=True))
    # Multiplying the squared Allan limits by τ makes both constraints
    # linear in (τ², τ σ²). Extrema are attained on the stored chains.
    return interval(
        samples, screen.n**2 / np.asarray(support.tau_s), 0.0, robust=True,
        tolerance=screen.tolerance_factor, native_period_s=1 / screen.sample_hz,
    )
####


def _alternatives(screen: Screen, support: Support, bounds: WalkInterval) -> Iterator[_Alternative]:
    """Project both feasible endpoints and test a stationary alternative at factor 1.20."""
    q = bounds.allowed_max_si
    if not bounds.feasible or q is None:
        return
    ####
    for name, drive in (("least_walk", bounds.required_min_si), ("most_walk", q)):
        yield _Alternative(
            role=name,
            axis=AxisConfig(white_noise_density=screen.n, bias_random_walk_density=drive),
            discrepancy=_discrepancy(screen, support, drive, False),
        )
    ####
    if screen.tolerance_factor == 1.20 and q > 0:
        # Equal short-lag diffusion, with a restoring force.
        yield _Alternative(
            role="stationary_instead",
            axis=AxisConfig(
                white_noise_density=screen.n, bias_std=q * sqrt(RELAXATION_S / 2), bias_correlation_time=RELAXATION_S,
            ),
            discrepancy=_discrepancy(screen, support, q, True),
        )
    ####
####


def _limit_record(fit: StreamForecast, screen: Screen, bounds: WalkInterval) -> CsvRow:
    """Keep the declared acquisition and the scope of the retrospective check in field-limits.csv."""
    source = fit.source
    return dict(
        study=source.stream, sensor=fit.sensor, axis=fit.axis, source_sha256=source.sha256,
        source_url=source.url, condition=source.conditions[fit.sensor],
        white_unit=f"({fit.unit})/√Hz", drive_unit=f"({fit.unit})/√s", train_before_s=fit.train_before_s,
        train_count=fit.train_count, train_last_s=fit.train_last_s, n=screen.n,
        record_s=source.record_s, uses_later=True, sample_hz=source.sample_hz, original_rows=source.source_count,
        retained_vertices=bounds.readings, tolerance_factor=screen.tolerance_factor,
        supports_white_only=bounds.compatible, first_s=bounds.first_s, last_s=bounds.last_s,
        feasible=bounds.feasible, required_min_si=bounds.required_min_si, allowed_max_si=bounds.allowed_max_si,
        lower_at_s=bounds.lower_at_s, upper_at_s=bounds.upper_at_s,
        non_walk_already_high=bounds.non_walk_already_high, physical_run_limit_s=None,
    )
####


def sensitivity(forecasts: Sequence[StreamForecast]) -> Sensitivity:
    """Join each earlier white fit to its own stream and project the same marginal over all horizons."""
    screens: list[CsvRow] = []
    runs: list[CsvRow] = []
    for fit in forecasts:
        source = fit.source
        if fit.method != "early_fit" or fit.terms != "N" or source.stream == "adis":
            continue
        ####
        if fit.estimate is None or fit.uses_later:
            raise ValueError("Expected the earlier white estimate")
        ####
        support = source.white_walk_support[fit.sensor][fit.axis]
        for factor in FACTORS:
            screen = Screen(
                sample_hz=source.sample_hz, original_rows=source.source_count, tolerance_factor=factor,
                n=fit.estimate.n,
            )
            bounds = _limits(screen, support)
            screens.append(_limit_record(fit, screen, bounds))
            for case in _alternatives(screen, support, bounds):
                ch = case.axis
                tag = sha256(ch.model_dump_json().encode()).hexdigest()
                for hours in HOURS:
                    seed = crc32(f"stream-v1/{tag}/{fit.axis}/{hours}".encode())
                    runs.append(dict(
                        study=source.stream, sensor=fit.sensor, axis=fit.axis, source_sha256=source.sha256,
                        train_before_s=fit.train_before_s, tolerance_factor=factor, n=screen.n,
                        white_unit=f"({fit.unit})/√Hz", drive_unit=f"({fit.unit})/√s", uses_later=True,
                        role=case.role, **asdict(case.discrepancy), marginal_config_sha256=tag,
                        startup="no independent offset",
                        q_si=float(np.broadcast_to(ch.bias_random_walk_density, 3)[0]),
                        stationary_std_si=float(np.broadcast_to(ch.bias_std, 3)[0]),
                        correlation_s=ch.bias_correlation_time,
                        **asdict(simulated_window(
                            ch, "XYZ".index(fit.axis), 1 / source.sample_hz, hours, seed, fit.sensor
                        )),
                    ))
                ####
            ####
        ####
    ####
    return Sensitivity(limits=tuple(screens), projections=tuple(runs))
####
