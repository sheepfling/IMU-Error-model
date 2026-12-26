"""Screen a change to slow terms against component readings, never against a host assembly."""

import numpy as np

from imu_error_model.qualification import figure_comparison, horizon_evidence
from research.allan.models.growth import solve


def screen(device: str, sensor: str) -> dict:
    """Keep the configured white variance by axis. Test a common slow term against later data."""
    panel = figure_comparison(device, sensor=sensor)
    duration = horizon_evidence(device).source_record_s
    if not duration or not panel or panel.provisional or set(panel.axes) != set("XYZ"):
        raise ValueError("A recording length and three named component axes are required")
    readings = []
    for axis, trace in panel.axes.items():
        for index, (t, y, white) in enumerate(zip(trace.tau_s, trace.observed_si, trace.predicted_si, strict=True)):
            if 1 <= t <= duration / 10:
                readings.append((t, axis, index, y, white))
    readings.sort()
    times, axes, _, observed, predicted = zip(*readings, strict=True)
    tau = np.asarray(times)
    white_var = np.square([predicted])
    y = np.asarray([observed])
    # Hold out odd quarter decades together across axes, then the final decade.
    splits = {"alternate": np.floor(4 * np.log10(tau)) % 2 == 0, "late": tau < duration / 100,
              "all": np.ones(len(tau), bool)}
    fits = {}
    late = ~splits["late"]

    def slopes(values):
        result = {}
        for axis in "XYZ":
            subset = (np.asarray(axes) == axis) & late
            if subset.sum() < 4:
                raise ValueError("Sparse late readings")
            result[axis] = float(np.polyfit(np.log10(tau[subset]), np.log10(values[0, subset]), 1)[0])
        return result

    actual = slopes(y)
    for split, mask in splits.items():
        fits[split] = {}
        for model in ("W", "F", "R", "FR"):
            fit = solve(tau, white_var, y, mask, model)
            fits[split][model] = dict(log10_rms=fit["test"] if split != "all" else fit["train"],
                                      amplitudes_si=fit["amplitudes"], late_slopes=slopes(fit["prediction"]))
    # Require an improvement over both simpler additions on both held-out splits.
    # Reject mixed axis directions, and do not refit N to mask a bandwidth mismatch.
    passes = all(fits[s]["FR"]["log10_rms"] < min(fits[s][m]["log10_rms"] for m in ("W", "F", "R"))
                 for s in ("alternate", "late")) and all(
        actual[a] > 0 and fits[s]["FR"]["late_slopes"][a] > 0 for a in "XYZ" for s in ("late", "all")
    )
    return dict(title=panel.title, url=panel.url, sha256=panel.source_sha256, condition=panel.condition,
                columns=["tau_s", "axis", "point_index", "observed_si", "baseline_si"], selected=readings,
                duration_s=duration, observed_late_slopes=actual, fits=fits, use_for_sensitivity=passes)
