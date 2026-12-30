"""Compare saved evidence with a numerical replay across math libraries."""

import csv
from io import StringIO
from math import isclose, isfinite, sqrt
from sys import float_info

from imu_error_model import AxisConfig
from imu_catalog import catalog

# Drawing from a nearly singular aggregate covariance takes square roots
# of its eigenvalues. O(eps) differences in a vanishing mode can contribute
# O(sqrt(eps)) to an ensemble RMS on different LAPACK builds.
ENSEMBLE_RTOL = sqrt(float_info.epsilon)
DERIVED_RTOL = 2e-12


def integral_rtol(axis: AxisConfig, dt: float, seconds: float) -> float:
    """Roundoff budget for the native-grid first integral, never for its inputs.

    A near-unit stationary pole raised to n samples magnifies an O(eps)
    perturbation by O(n). The geometric sum loses memory after about one
    correlation time. White noise and a free walk have exact poles 0 and 1.
    """
    from examples.qualification.horizon import processes

    slowest = max((t or 0. for _, t, _ in processes(axis)), default=0.)
    sensitive_steps = min(seconds, slowest) / dt
    return max(DERIVED_RTOL, min(sqrt(float_info.epsilon), sensitive_steps * float_info.epsilon))


def compare_scenarios(expected: dict, saved: dict, path: str) -> None:
    """Replay keyed run or stress cases with a separate check for integrated XYZ errors."""
    if expected.keys() != saved.keys():
        raise ValueError(f"{path} changed cases")
    for ident, case in expected.items():
        current, prior = case.copy(), saved[ident].copy()
        examples, previous = current.pop("examples"), prior.pop("examples")
        compare(current, prior, f"{path}/{ident}")
        base = catalog[case["device"]].resolve(case["profile"]).config
        doc = case["document"]
        channels = {"gyro_rad": base.gyroscope, "accel_m_s": base.accelerometer,
                    "scenario_gyro_rad": AxisConfig.model_validate(doc["gyroscope"]),
                    "scenario_accel_m_s": AxisConfig.model_validate(doc["accelerometer"])}
        for new, old in zip(examples, previous, strict=True):
            seconds = new["seconds"]
            if new.keys() != old.keys() or new.keys() != {"seconds", *channels} or seconds != old["seconds"]:
                raise ValueError(f"{path}/{ident} changed projection fields or duration")
            for key, axis in channels.items():
                tol = integral_rtol(axis, doc["sample_period_s"], seconds)
                for xyz, a, b in zip("XYZ", new[key], old[key], strict=True):
                    if not (isfinite(a) and isfinite(b) and isclose(a, b, rel_tol=tol)):
                        raise ValueError(f"{path}/{ident}/{seconds}/{key}/{xyz} changed from {b!r} to {a!r}")


def compare_csv(expected: str, saved: str, name: str, *, derived: set[str]) -> None:
    """Allow arithmetic roundoff only in the listed calculated columns.

    Row order, identifiers, times, quoted cells, missing values and decisions
    must still match. The original evidence digests are checked independently.
    """
    if expected == saved:
        return
    left, right = (csv.reader(StringIO(text)) for text in (expected, saved))
    header = next(left)
    if next(right, None) != header or not derived.issubset(header):
        raise ValueError(f"{name} changed columns")
    for line, (new, old) in enumerate(zip(left, right, strict=True), 2):
        for key, a, b in zip(header, new, old, strict=True):
            if a == b:
                continue
            if key in derived and a and b and isclose(float(a), float(b), rel_tol=DERIVED_RTOL):
                continue
            raise ValueError(f"{name}:{line} {key} changed from {b!r} to {a!r}")


def compare(expected, saved, path="ledger"):
    """Require exact keys and reviewed text, allowing only numerical round-off in derived samples."""
    if isinstance(expected, dict) and isinstance(saved, dict):
        if expected.keys() != saved.keys():
            raise ValueError(f"{path} changed fields: {sorted(expected.keys() ^ saved.keys())}")
        for key in expected:
            compare(expected[key], saved[key], f"{path}/{key}")
    elif isinstance(expected, list) and isinstance(saved, list):
        if len(expected) != len(saved):
            raise ValueError(f"{path} expected {len(expected)} items, found {len(saved)}")
        for j, (left, right) in enumerate(zip(expected, saved, strict=True)):
            compare(left, right, f"{path}/{j}")
    elif isinstance(expected, float) and isinstance(saved, float):
        # Subtracting nearly equal logs can amplify library roundoff in
        # slopes and residuals. Never apply an absolute tolerance to SI inputs.
        log_metric = "/late_log_rms/" in path or path.endswith(
            ("/change_log10", "/inner_change", "/late_slope", "/calibration_rms")
        )
        atol = 5e-13 if log_metric else 0.0
        ensemble = "/simulation/" in path and "/simulated_allan_si/" in path
        rtol = ENSEMBLE_RTOL if ensemble else DERIVED_RTOL
        if not (isfinite(expected) and isfinite(saved) and isclose(expected, saved, rel_tol=rtol, abs_tol=atol)):
            raise ValueError(f"{path} changed from {saved} to {expected}")
    elif type(expected) is not type(saved) or expected != saved:
        raise ValueError(f"{path} changed from {saved} to {expected}")
