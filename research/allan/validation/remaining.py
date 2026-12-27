"""Replay unresolved evidence without selecting a new profile or assigning a time horizon."""

from __future__ import annotations

import json
from math import log10
from typing import Any

import numpy as np

from examples.catalog.family_studies import grade_calibration, hg4930_figure, related_coefficients
from examples.qualification.horizon import support
from imu_error_model import catalog
from imu_error_model.qualification import run_scenario
from research import ingestion
from research.allan.long_profiles import FIELDS, review_candidates
from research.allan.models.fit import HERE, UNITS
from research.allan.models.growth import MODELS, candidate


def clock_bounds(series: list[list[float]], n: float, k: float) -> dict[str, Any]:
    """Bound seconds per printed unit if both positive variance terms apply to this trace.

    Each contribution must separately fit below the observed squared deviation.
    Allowing d decades of multiplicative deviation relaxes each bound by 10**(2d).
    These necessary conditions cannot establish which units were printed.
    """
    if not series or not np.isfinite([n, k]).all() or min(n, k) <= 0:
        raise ValueError("Expected a populated trace and positive finite coefficients")
    bounds = []
    for x, y in series:
        if min(x, y) <= 0 or not np.isfinite([x, y]).all():
            raise ValueError("Expected positive finite coordinates")
        bounds.append(dict(x=x, y=y, lower=(n / y) ** 2 / x, upper=3 * (y / k) ** 2 / x))
    low = max(bounds, key=lambda r: r["lower"])
    high = min(bounds, key=lambda r: r["upper"])
    return dict(
        points=len(series),
        white_constraint=low,
        walk_constraint=high,
        minimum_peak_error_decades=max(0.0, log10(low["lower"] / high["upper"]) / 4),
    )


def luong() -> dict:
    """Map channel and axis to conditional bounds, without treating a family table as axis-specific."""
    coefficients = {c["channel"]: c for c in related_coefficients() if c["family"] == "hg4930"}
    result = {}
    for panel in hg4930_figure()["figures"]:
        sensor, unit = {"Gyroscope": ("gyro", "rad/s"), "Accelerometer": ("accel", "m/s²")}[panel["channel"]]
        c = coefficients[sensor]
        if panel["unit"] != unit or panel["x_unit"] is not None or panel["sha256"] != c["source_sha256"]:
            raise ValueError("Recheck Luong edition and units")
        n, k = c["n_si"], c["k_si"]
        if not isinstance(n, float) or not isinstance(k, float):
            raise ValueError("Missing Table 6.3 coefficient")
        result[sensor] = dict(
            source=panel["url"],
            table=c["source"],
            sha256=panel["sha256"],
            n_si=c["n_si"],
            k_si=c["k_si"],
            unit=unit,
            axes={a: clock_bounds(v, n, k) for a, v in panel["series"].items()},
        )
    return result


def thermal() -> dict:
    """Compare AA01 temperature contrasts with the two configurations' deterministic bias responses."""
    name = "hg5700aa01"
    alternative = run_scenario(name)
    if alternative is None:
        raise ValueError("Missing AA01 alternative")
    result = {}
    for panel in grade_calibration()[name]["panels"]:
        bands = panel.get("bias_bands")
        if not bands:
            continue
        field = {5: "accelerometer", 8: "gyroscope"}[panel["figure"]]
        base = getattr(catalog[name].resolve().config, field)
        other = getattr(alternative.document, field)
        if any(np.any(axis.thermal_bias_coefficient) for axis in (base, other)):
            raise ValueError("Recompute temperature contrasts for a temperature-dependent bias model")
        result[field] = dict(
            source=panel["url"],
            sha256=panel["sha256"],
            figure=panel["figure"],
            unit=panel["unit"],
            nominal_correlation_s=base.bias_correlation_time,
            modeled_thermal_shift=0.0,
            opposing_pixel_shift=bands["difference_shift"],
            warm_minus_cold={a: r["difference"] for a, r in bands["axes"].items()},
        )
    return result


def alternatives() -> dict:
    """Map withheld devices to channel diagnostics. Scores reuse the selection data, never a new test."""
    studies = json.loads((HERE / "reviewed/fits.json").read_bytes())
    trials = json.loads((HERE / "reviewed/growth.json").read_bytes())["studies"]
    reviewed = review_candidates()
    results = {}
    for name, review in reviewed.items():
        if review["document"] is not None:
            continue
        results[name] = {}
        for sensor, field in FIELDS.items():
            trial = trials[name]["fits"][sensor]
            scores = review["scores"][sensor]
            base = getattr(catalog[name].resolve().config, field)
            axis_errors = scores["baseline"]["axes"]
            simple = [trial["models"][k] for k in ("W", "F", "G", "R")]
            test_limit = min(0.15, 0.8 * min(m["test"] for m in simple))
            tail_limit = min(0.15, min(m["tail"] for m in simple))
            models = {}
            for code in MODELS:
                fit = trial["models"][code]
                cfg = candidate(base, fit["amplitudes"], UNITS[trial["unit"]], fit["time"])
                late = support(name, sensor, cfg)
                if not late or not axis_errors or late["axes"].keys() != axis_errors.keys():
                    raise ValueError(f"Incomplete comparison for {name}/{sensor}/{code}")
                errors = {a: s["log_rms"] for a, s in late["axes"].items()}
                passes = (
                    fit["test"] < min(0.15, 0.8 * trial["baseline_test"])
                    and fit["tail"] <= 0.15
                    and all(v <= 0.15 and v < axis_errors[a]["log_rms"] for a, v in errors.items())
                )
                models[code] = dict(
                    alternating=fit["test"],
                    last_quarter=fit["tail"],
                    late_axes=errors,
                    passes=bool(passes),
                    grid_edge=fit["edge"],
                    improves_simple=fit["test"] < test_limit and fit["tail"] <= tail_limit,
                    amplitudes=fit["amplitudes"],
                    correlation_s=fit["time"],
                    early_amplitudes=fit["early_amplitudes"],
                    early_correlation_s=fit["early_time"],
                )
            selected = scores["code"]
            if models[selected]["passes"] != (not scores["failures"]):
                raise ValueError("Diagnostic differs from original screen")
            figure = studies[name]["fits"][sensor]["figure"]
            results[name][sensor] = dict(
                source={k: figure[k] for k in ("page", "revision", "condition", "figure", "image_url") if k in figure},
                source_sha256=trial["source_sha256"],
                selected=selected,
                failures=scores["failures"],
                models=models,
                simple_test_limit=test_limit,
                simple_tail_limit=tail_limit,
                unit=trial["unit"],
                tau_s=trial["tau_s"],
                early_max_s=trial["early_max_s"],
            )
    return results


def report() -> str:
    """Serialize the same checked diagnostics for the CLI and review archive."""
    reviewed = ingestion.review()
    withheld = alternatives()
    if set(withheld) != {r.device for r in reviewed.evidence.reviews if r.decision == "withheld"}:
        raise ValueError("Reconcile screened candidates with current decisions")
    return json.dumps(dict(hg4930=luong(), hg5700aa01=thermal(), withheld=withheld), indent=2, allow_nan=False)


if __name__ == "__main__":
    print(report())
