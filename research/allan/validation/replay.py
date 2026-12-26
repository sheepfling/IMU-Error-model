"""Compare saved evidence with a numerical replay across math libraries."""

import csv
from io import StringIO
from math import isclose, isfinite, sqrt
from sys import float_info

# Drawing from a nearly singular aggregate covariance takes square roots
# of its eigenvalues. O(eps) differences in a vanishing mode can contribute
# O(sqrt(eps)) to an ensemble RMS on different LAPACK builds.
ENSEMBLE_RTOL = sqrt(float_info.epsilon)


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
            if key in derived and a and b and isclose(float(a), float(b), rel_tol=2e-12):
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
        rtol = ENSEMBLE_RTOL if ensemble else 2e-12
        if not (isfinite(expected) and isfinite(saved) and isclose(expected, saved, rel_tol=rtol, abs_tol=atol)):
            raise ValueError(f"{path} changed from {saved} to {expected}")
    elif type(expected) is not type(saved) or expected != saved:
        raise ValueError(f"{path} changed from {saved} to {expected}")
