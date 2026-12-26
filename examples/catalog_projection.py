"""Elapsed-time projections for the catalog, independent of any saved simulation report."""

import numpy as np

from imu_error_model import AxisConfig, ImuConfig
from imu_error_model.config import ProfileDocument
from imu_error_model.qualification import RunScenario

from .catalog_experiments import Example, plot, stochastic_reference
from .horizon import _moments, processes

# Requested display times, never a hardware validity interval.
ELAPSED_S = (1, 10, 60, 600, 3600, 7200, 14400, 28800, 43200, 86400)


def integral_variance(axis: AxisConfig, dt: float, count: int) -> dict[str, list[float]]:
    """Variance of each independent first integral in XYZ order, in rad² or (m/s)².

    Reuse the native-grid moments from horizon.window without generating
    Monte Carlo paths. A run-level offset persists for the entire interval.
    """
    startup = np.broadcast_to(axis.turn_on_bias_std, 3)
    components = {"startup": (dt * count) ** 2 * startup**2}
    for key, time, spatial in processes(axis):
        _, _, moments = _moments(dt, count, time)
        components.setdefault(key, np.zeros(3))[:] += moments[1] * np.diag(spatial)
    ####
    return {key: value.tolist() for key, value in components.items()}
####


def projections(document: ProfileDocument, alternatives: dict[str, RunScenario]) -> list[dict]:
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
            terms = integral_variance(getattr(document, name), dt, count)
            sigma = np.sqrt(np.sum(list(terms.values()), axis=0))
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
                    variances = integral_variance(getattr(case.document, name), dt, count)
                    other[role] = np.sqrt(np.sum(list(variances.values()), axis=0)).tolist()
                ####
            ####
            row[key] = dict(sigma_si=sigma.tolist(), variance_si=terms, alternatives_si=other)
        ####
        rows.append(row)
    ####
    return rows
####


def accumulation_example() -> Example:
    """First-integral counterpart to the paper companion's illustrative gyro."""
    cfg, dt = stochastic_reference(), 1 / 16
    counts = np.unique(np.geomspace(1, 86400 / dt, 117).round().astype(int))
    results = [integral_variance(cfg, dt, int(n)) for n in counts]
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
