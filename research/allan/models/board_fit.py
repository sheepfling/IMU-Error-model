"""Reproduce the ICM-20948 board comparison. Never transfer this fit to a chip or host."""

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Final

import numpy as np

from imu_error_model import AxisConfig, ImuConfig
from imu_catalog.qualification import AxisTrace, figure_comparison, horizon_evidence, short_noise_case
from imu_catalog.qualification.analytical import components
from research.allan.models.agreement import weights
from research.allan.models.solver import solve
from research.index import Sensor

__all__ = ["BoardScreen", "Candidate", "Residuals", "build", "identify", "residuals"]

DEVICE: Final = "icm_20948"
SENSORS: Final[tuple[Sensor, Sensor]] = ("gyro", "accel")


@dataclass(frozen=True, slots=True, kw_only=True)
class Residuals:
    """Absolute multiplicative errors and the signed geometric mean prediction/reading ratio."""

    log10_rms: float
    median_factor: float
    max_factor: float
    geometric_ratio: float
####


def residuals(ratio: np.ndarray) -> Residuals:
    """Summarize prediction / observation on the actual sample grid."""
    if not ratio.size or not np.isfinite(ratio).all() or np.any(ratio <= 0):
        raise ValueError("Need at least one finite positive prediction/reading ratio")
    ####
    e = np.log10(ratio)
    return Residuals(log10_rms=float(np.sqrt(np.mean(e**2))), median_factor=float(10**np.median(abs(e))),
                max_factor=float(10**max(abs(e))), geometric_ratio=float(10**np.mean(e)))
####


@dataclass(frozen=True, slots=True, kw_only=True)
class Candidate:
    """Full fit and independently refitted prefix, in SI units by active process code."""

    amplitudes_si: dict[str, float]
    correlation_s: float | None
    grid_edge: bool
    weighted_log10_rms: float
    calibration: Residuals
    prefix_amplitudes_si: dict[str, float]
    prefix_correlation_s: float | None
    withheld: Residuals
####


@dataclass(frozen=True, slots=True, kw_only=True)
class BoardScreen:
    """Inclusive first and last tau per interval, chip control and results by model code."""

    calibration_s: list[float]
    withheld_s: list[float]
    chip: Residuals
    candidates: dict[str, Candidate]
####


def identify(axis: AxisConfig, i: int, trace: AxisTrace, duration: float) -> BoardScreen:
    """Fit additional variance only. Hold out the final decade of the screen as a block."""
    tau = np.asarray(trace.tau_s)
    y = np.asarray(trace.observed_si)
    white = np.asarray(sum(components(axis, tau).values()))[i:i+1]
    use = (tau >= 1) & (tau <= duration / 10)
    early = use & (tau <= duration / 100)
    late = use & ~early
    if use.sum() < 10 or late.sum() < 4 or not np.all(y > 0):
        raise ValueError("Insufficient positive ordinates for a blocked check")
    ####
    w = weights(trace, duration)
    candidates = {}
    for code in ("W", "F", "R", "FR", "FG", "FGR"):
        full, prefix = [solve(tau, white, y[None, :], mask, code, weights=w) for mask in (use, early)]
        ratio = full.prediction[0] / y
        candidates[code] = Candidate(
            amplitudes_si=full.amplitudes, correlation_s=full.time, grid_edge=full.edge,
            weighted_log10_rms=full.train, calibration=residuals(ratio[use]),
            prefix_amplitudes_si=prefix.amplitudes, prefix_correlation_s=prefix.time,
            withheld=residuals(prefix.prediction[0, late] / y[late]),
        )
    ####
    return BoardScreen(
        calibration_s=tau[use][[0, -1]].tolist(), withheld_s=tau[late][[0, -1]].tolist(),
        chip=residuals((np.asarray(trace.predicted_si) / y)[use]), candidates=candidates,
    )
####


def build() -> dict:
    """Export source identity, duration and configuration with panels indexed by sensor then XYZ.

    Each axis includes the chip control and candidates by fitted process code.
    The resulting board configuration remains experimental.
    """
    short = short_noise_case(DEVICE)
    duration = horizon_evidence(DEVICE).source_record_s
    if not short or not duration or short.document.sample_period_s != 0.01:
        raise ValueError("Expected the 100 Hz study")
    ####
    panels = {}
    config: dict[Sensor, AxisConfig] = {}
    for sensor in SENSORS:
        f = figure_comparison(DEVICE, sensor=sensor)
        if not f or f.provisional or f.source_sha256 != short.source_sha256:
            raise ValueError("White input and readings must come from the same study")
        ####
        base = short.document.gyroscope if sensor == "gyro" else short.document.accelerometer
        results = {a: identify(base, i, f.axes[a], duration) for i, a in enumerate("XYZ")}
        x, y, z = (results[a].candidates["FR"].amplitudes_si for a in "XYZ")
        # The chip control supplies only the white covariance. Never silently lose a new term.
        if base != AxisConfig(noise_covariance=base.noise_covariance) or base.noise_covariance is None:
            raise ValueError("The board fit requires a covariance-only white reference")
        ####
        config[sensor] = AxisConfig(
            noise_covariance=base.noise_covariance,
            flicker_bias_std=(x["F"], y["F"], z["F"]),
            flicker_min_correlation_time=1.0, flicker_max_correlation_time=10000.0, flicker_components=16,
            bias_random_walk_density=(x["R"], y["R"], z["R"]),
        )
        panels[sensor] = {label: asdict(result) for label, result in results.items()}
    ####
    model = ImuConfig(gyroscope=config["gyro"], accelerometer=config["accel"])
    return dict(device=DEVICE, source_sha256=short.source_sha256, record_s=duration,
                sample_period_s=short.document.sample_period_s, config=model.model_dump(mode="json"),
                panels=panels, status="Experimental board fit only. No physical run duration qualified.",
                method="Fixed 0.1–1 s board white input. F + R per axis on 1 s to record/10. "
                       "Withheld scores refit through record/100. Independent variances, log-decade and interval weights.")
####


if __name__ == "__main__":
    target = Path("artifacts/research/proposed/board_fit.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(build(), indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(target)
####
