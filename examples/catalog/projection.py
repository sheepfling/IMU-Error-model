"""Elapsed-time projections for the catalog, independent of any saved simulation report."""

from collections.abc import Mapping
from typing import Final, NotRequired, TypedDict

import numpy as np

from imu_error_model import AxisConfig, ImuConfig
from imu_error_model.config import ProfileDocument
from imu_catalog.qualification import RunScenario
from imu_catalog.qualification.engineering import with_startup

from examples.catalog.experiments import Example, plot, stochastic_reference
from examples.qualification.horizon import TIMES, TimingTrial, timing_study
from imu_catalog.qualification.transitions import NativeMoments, native_moments

__all__ = ["ELAPSED_S", "accumulation_example", "integral_variance", "interval_review", "projections", "review_windows"]

# Requested display times, never a hardware validity interval.
ELAPSED_S: Final = (1, 10, 60, 600, 3600, 7200, 14400, 28800, 43200, 86400)


def review_windows(axis: AxisConfig, dt: float) -> dict[int, NativeMoments]:
    """Map requested seconds to analytical moments at the nearest available native sample."""
    return {t: native_moments(axis, dt, round(t / dt)) for t in TIMES if t >= dt}
####


class _Case(TypedDict):
    """Export fields for one requested duration. Include only the modeled mechanisms."""

    elapsed_s: float
    white_equivalent_offset_si: NotRequired[list[float]]
    persistent_to_stationary_drift: NotRequired[list[float | None]]
    timing: NotRequired[list[dict[str, list[float]] | TimingTrial]]
####


def interval_review(
    axis: AxisConfig, dt: float, windows: Mapping[int, NativeMoments], *, hardware: bool,
) -> dict:
    """Keep integrated errors and equal-duration Allan windows distinct from source evidence."""
    cases = {}
    for requested, w in windows.items():
        t = w.tau_s
        terms = w.variance
        # Index 1 is the first integral, not the adjacent-average difference.
        case = _Case(elapsed_s=t)
        if "white" in terms:
            case["white_equivalent_offset_si"] = (np.sqrt(terms["white"][1]) / t).tolist()
        ####
        if "drift" in terms:
            sigma = np.sqrt(terms["drift"][1])
            persistent = np.broadcast_to(axis.bias_std, 3) * t
            case["persistent_to_stationary_drift"] = [
                float(b / s) if s > 0 else None for b, s in zip(persistent, sigma, strict=True)
            ]
        ####
        if hardware and (trials := timing_study(axis, dt, w)):
            reference = dict(allan_si=w.allan_deviation.tolist(), integral_si=w.integral_sigma.tolist())
            case["timing"] = [reference, *trials]
        ####
        cases[str(requested)] = case
    ####
    latest = windows[max(windows)].variance
    return {
        "terms": [k for k, v in latest.items() if np.any(v[1])],
        "drift_correlation_s": axis.bias_correlation_time if "drift" in latest else None,
        "cases": cases,
    }
####


def integral_variance(block: NativeMoments) -> dict[str, list[float]]:
    """Map each independent process to its XYZ first-integral variances in rad² or (m/s)²."""
    return {key: value[1].tolist() for key, value in block.variance.items()}
####


def projections(
    document: ProfileDocument, alternatives: Mapping[str, RunScenario], windows: Mapping[str, Mapping[int, NativeMoments]]
) -> list[dict]:
    """One row per sampled duration. Alternatives are keyed by the matching evidence record.

    Each channel stores component variances and total standard deviations in
    SI units. Keep the supplied alternative results at their exact time keys.
    Never extend a bounded study past its final example.
    """
    dt = document.sample_period_s
    rows = []
    base = document.config
    known = {
        role: with_startup(base, case, gyro_rad_s=0., accel_m_s2=0.)
        for role, case in alternatives.items()
    } if any(np.any(axis.turn_on_bias_std) for axis in (base.gyroscope, base.accelerometer)) else {}
    for requested in ELAPSED_S:
        if requested < dt:
            continue
        ####
        count = round(requested / dt)
        elapsed = count * dt
        row: dict = dict(requested_s=requested, elapsed_s=elapsed, samples=count)
        for key, name in (("gyro", "gyroscope"), ("accel", "accelerometer")):
            block = windows[key].get(requested)
            if block is None:
                block = native_moments(getattr(document, name), dt, count)
            ####
            other = {}
            for role, case in alternatives.items():
                if case.document.sample_period_s != dt:
                    raise ValueError("Projection comparison needs a common sampling grid")
                ####
                if not case.examples[0].seconds <= elapsed <= case.examples[-1].seconds:
                    continue
                ####
                sample = next((x for x in case.examples if x.seconds == elapsed), None)
                if sample:
                    other[role] = sample.scenario_gyro_rad if key == "gyro" else sample.scenario_accel_m_s
                else:
                    # The precomputed comparison grids omit 10 seconds.
                    other[role] = native_moments(getattr(case.document, name), dt, count).integral_sigma.tolist()
                ####
            ####
            variances = integral_variance(block)
            row[key] = dict(sigma_si=block.integral_sigma.tolist(), variance_si=variances, alternatives_si=other)
            if np.any(variances["startup"]):
                # Sum the remaining components directly to avoid cancellation against large startup terms.
                residual = sum((np.array(v) for k, v in variances.items() if k != "startup"), np.zeros(3))
                row[key]["known_turn_on"] = dict(
                    sigma_si=np.sqrt(residual).tolist(),
                    alternatives_si={
                        role: native_moments(getattr(known[role], name), dt, count).integral_sigma.tolist()
                        for role in other
                    },
                )
            ####
        ####
        rows.append(row)
    ####
    return rows
####


def accumulation_example() -> Example:
    """First-integral counterpart to the paper companion's illustrative gyro."""
    cfg, dt = stochastic_reference(), 1 / 16
    counts = np.unique(np.geomspace(1, 86400 / dt, 117).round().astype(int))
    results = [integral_variance(native_moments(cfg, dt, int(n))) for n in counts]
    labels = {
        "white": "White",
        "startup": "Turn-on bias",
        "drift": "Gauss–Markov",
        "flicker": "Flicker",
        "walk": "Walk",
    }
    values = {label: np.array([row[key][0] for row in results]) for key, label in labels.items()}
    lines = {"Combined": np.sqrt(sum(values.values())), **{key: np.sqrt(value) for key, value in values.items()}}
    return Example(
        reference_config=ImuConfig(gyroscope=cfg),
        settings={},
        dt=dt,
        paper="4, 6.3, 7.2–7.4",
        caption="Synthetic gyro at 16 Hz. Each dotted curve shows one contribution to angle spread. "
        "The dashed total includes all independent variances, even when a contribution is hidden.",
        plots=[
            plot(
                x=counts * dt,
                xlabel="Elapsed time (s)",
                unit="Angle σ (rad)",
                lines=lines,
                log=True,
                references=list(lines),
            )
        ],
    )
####
