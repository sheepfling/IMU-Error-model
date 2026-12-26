"""Elapsed-time projections for the catalog, independent of any saved simulation report."""

import numpy as np

from imu_error_model import AxisConfig, ImuConfig
from imu_error_model.config import ProfileDocument
from imu_error_model.qualification import RunScenario

from examples.catalog.experiments import Example, plot, stochastic_reference
from examples.qualification.horizon import TIMES, _moments, processes, timing_study

# Requested display times, never a hardware validity interval.
ELAPSED_S = (1, 10, 60, 600, 3600, 7200, 14400, 28800, 43200, 86400)


def native_window(axis: AxisConfig, dt: float, count: int) -> dict:
    """Analytical rows 0 (Allan) and 1 (first integral) of horizon.window, in SI.

    A run-level offset cancels in adjacent averages but persists through
    the integral. Omit all simulation fields when no reports are present.
    """
    tau = dt * count
    startup = np.broadcast_to(axis.turn_on_bias_std, 3)
    components = {"startup": np.outer([0.0, tau**2], startup**2)}
    for key, time, spatial in processes(axis):
        _, _, moments = _moments(dt, count, time)
        components.setdefault(key, np.zeros((2, 3)))[:] += np.outer(moments[:2], np.diag(spatial))
    ####
    return dict(
        tau_s=tau,
        native_samples=count,
        variance={key: value.tolist() for key, value in components.items()},
        sigma=np.sqrt(sum(components.values())).tolist(),
    )
####


def review_windows(axis: AxisConfig, dt: float, *, hardware: bool) -> list[dict]:
    """Calculate sensitivity at the same times as the optional ensemble checks."""
    windows = []
    for requested in TIMES:
        if requested < dt:
            continue
        ####
        block = native_window(axis, dt, round(requested / dt))
        block["requested_s"] = requested
        if hardware and (trials := timing_study(axis, dt, block)):
            block["stationary_timing"] = trials
        ####
        windows.append(block)
    ####
    return windows
####


def integral_variance(block: dict) -> dict[str, list[float]]:
    """Map each independent process to its XYZ first-integral variances in rad² or (m/s)²."""
    return {key: value[1] for key, value in block["variance"].items()}
####


def projections(
    document: ProfileDocument, alternatives: dict[str, RunScenario], windows: dict[str, list[dict]]
) -> list[dict]:
    """One row per sampled duration. Alternatives are keyed by the matching evidence record.

    Each channel stores component variances and total standard deviations in
    SI units. Keep the supplied alternative results at their exact time keys.
    Never extend a bounded study past its final example.
    """
    dt = document.sample_period_s
    rows = []
    for requested in ELAPSED_S:
        if requested < dt:
            continue
        ####
        count = round(requested / dt)
        elapsed = count * dt
        row: dict = dict(requested_s=requested, elapsed_s=elapsed, samples=count)
        for key, name in (("gyro", "gyroscope"), ("accel", "accelerometer")):
            block = next((w for w in windows[key] if w["native_samples"] == count), None)
            if block is None:
                block = native_window(getattr(document, name), dt, count)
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
                    other[role] = native_window(getattr(case.document, name), dt, count)["sigma"][1]
                ####
            ####
            row[key] = dict(sigma_si=block["sigma"][1], variance_si=integral_variance(block), alternatives_si=other)
        ####
        rows.append(row)
    ####
    return rows
####


def accumulation_example() -> Example:
    """First-integral counterpart to the paper companion's illustrative gyro."""
    cfg, dt = stochastic_reference(), 1 / 16
    counts = np.unique(np.geomspace(1, 86400 / dt, 117).round().astype(int))
    results = [integral_variance(native_window(cfg, dt, int(n))) for n in counts]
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
