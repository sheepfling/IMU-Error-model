"""Revisit the last white-only stress axis without changing the accepted MTi-630 offering."""

from __future__ import annotations

from typing import Any

import numpy as np

from examples.catalog.cases import prediction
from examples.catalog.projection import native_window
from imu_error_model.config import ProfileDocument
from imu_error_model.qualification import figure_comparison, stress_case

DEVICE = "xsens_mti_630"


def minimax(times: np.ndarray, observed: np.ndarray) -> tuple[float, float]:
    """Return N and K minimizing peak absolute log10 Allan deviation error.

    For tolerance d, the transformed observations t*y² define intervals [L,U]
    expanded by 10**(2d) in either direction. A line N² + K²*(t²/3)
    must cross each interval. Eliminate the nonnegative intercept by comparing
    every lower bound with every upper bound, then bisect on d.
    """
    t, y = np.asarray(times, dtype=float), np.asarray(observed, dtype=float)
    if t.ndim != 1 or len(t) < 2 or t.shape != y.shape or not np.all(np.diff(t) > 0):
        raise ValueError("Expected paired readings in increasing time order")
    if not np.isfinite([t, y]).all() or min(t.min(), y.min()) <= 0:
        raise ValueError("Expected positive finite readings")
    x, z = t * t / 3, t * y * y
    i, j = np.triu_indices(len(t), 1)
    dx = x[j] - x[i]

    def solution(error: float) -> tuple[float, float] | None:
        scale = 10 ** (2 * error)
        lower, upper = z / scale, z * scale
        left = max(0.0, float(np.max((lower[j] - upper[i]) / dx)))
        right = min(float(np.min(upper / x)), float(np.min((upper[j] - lower[i]) / dx)))
        if right < left:
            return None
        slope = (left + right) / 2
        return float(np.sqrt(max(0.0, float(np.min(upper - x * slope))))), float(np.sqrt(slope))

    lo, hi = 0.0, float(np.log10(z.max() / z.min()) / 2 + 1)
    for _ in range(55):
        mid = (lo + hi) / 2
        if solution(mid) is None:
            lo = mid
        else:
            hi = mid
    result = solution(hi)
    if result is None:
        raise ValueError("Infeasible fit")
    return result


def _trial(base: ProfileDocument, n: float, k: float) -> ProfileDocument:
    """Replace only the independent acceleration X white amplitude and walk drive."""
    data = base.model_dump(mode="json")
    axis = data["accelerometer"]
    cov = axis["noise_covariance"]
    if any(cov[0][1:]) or any(row[0] for row in cov[1:]) or axis["bias_random_walk_density"][0]:
        raise ValueError("Expected independent white X input")
    cov[0][0] = n * n
    axis["bias_random_walk_density"][0] = k
    data["model_name"] = "MTi-630 retrospective acceleration X sensitivity only"
    data["metadata"].update(active=False, grade="Unqualified retrospective sensitivity", revision="X minimax v1")
    return ProfileDocument.model_validate(data)


def diagnostic() -> tuple[dict[str, Any], ProfileDocument]:
    """Return the fit record and an inactive sensitivity document for replay only."""
    case = stress_case(DEVICE)
    figure = figure_comparison(DEVICE, sensor="accel")
    if not case or not figure or figure.provisional:
        raise ValueError("Missing MTi-630 measurements")
    source = next(r for r in case.traces if r.sensor == "accel" and r.axis == "X")
    if source.model != "W" or source.source_sha256 != figure.source_sha256:
        raise ValueError("Review the new X model or source before fitting")
    trace = figure.axes["X"]
    t, y = np.asarray(trace.tau_s), np.asarray(trace.observed_si)
    index = np.arange(len(t))
    splits = {f"prefix_{pct}": index < int(len(t) * pct / 100) for pct in (65, 75, 85)}
    splits["alternating"] = index % 2 == 0
    splits["all"] = index >= 0
    fits = {}
    trial = case.document
    for label, mask in splits.items():
        n, k = minimax(t[mask], y[mask])
        trial = _trial(case.document, n, k)
        model = np.asarray(prediction(trial, "accel", "X", trace.tau_s))
        errors = np.log10(model / y)
        held = errors[~mask]
        fits[label] = dict(
            white_si=n,
            walk_si=k,
            train_indices=index[mask].tolist(),
            peak_decades=float(np.max(abs(errors))),
            held_out_rms_decades=float(np.sqrt(np.mean(held**2))) if held.size else None,
        )
    projections = []
    dt = trial.sample_period_s
    for requested in (7200, 86400):
        count = round(requested / dt)
        old, new = [native_window(d.accelerometer, dt, count)["sigma"][1][0] for d in (case.document, trial)]
        projections.append(dict(elapsed_s=dt * count, stress_sigma_m_s=old, trial_sigma_m_s=new))
    return dict(
        velocity_error_x=projections,
        device=DEVICE,
        axis="accel X",
        source_url=figure.url,
        sha256=figure.source_sha256,
        condition=figure.condition,
        tau_s=t.tolist(),
        observed_m_s2=y.tolist(),
        fits=fits,
        white_unit="(m/s²)/√Hz",
        walk_unit="(m/s²)/√s",
        physical_run_limit_s=None,
        warning="The full-figure walk disappears in prefix fits. Use only to test sensitivity. No physical run duration is validated.",
    ), trial
