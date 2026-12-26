"""Generate separately selectable sensitivity cases. Never edit catalog baselines."""

from __future__ import annotations

from functools import lru_cache
from hashlib import sha256
from math import hypot
from pathlib import Path

import numpy as np

from research.records import diagnostic_bytes

from examples.catalog.cases import components
from examples.catalog.family_studies import (
    FFI_COLUMNS, family_data, ffi_readings, ffi_screen, grade_calibration, hg4930_figure, related_coefficients,
)
from examples.qualification.horizon import RUNS, WINDOWS, window
from imu_error_model import AxisConfig, catalog
from imu_error_model.config import ProfileDocument
from imu_error_model.qualification import load_ledger, profile_scope, resolve_for_horizon
from imu_error_model.qualification.scenarios import RunScenario
from imu_error_model.processes import flicker_component_parameters, gauss_markov_parameters
from research.allan.models.axis_transfer import review as axis_review
from research.allan.models.component_transfer import screen
from research.allan.models.growth import bank, solve
from research.allan.models.window_fit import LIMIT, verify_windows

ROOT = Path(__file__).resolve().parents[3]
TARGET = ROOT / "src/imu_error_model/qualification/run_scenarios.json"
AXIS_FITS = Path(__file__).parents[1] / "reviewed/axis_fits.json"
TIMES = (1, 60, 600, 3600, 7200, 14400, 28800, 43200, 86400)


def family_fit(panel: dict) -> dict:
    """Fit a common effective flicker level to pooled FFI curves in SI units."""
    readings = ffi_readings(panel)
    bins, _, _, t, y = zip(*readings, strict=True)
    tau = np.array(t)
    observed = np.array([y])
    splits = {"alternate": np.array(bins) % 2 == 0, "tail": np.array(bins) < 11, "all": np.ones(len(t), bool)}
    fits = {}
    for split, train in splits.items():
        fits[split] = {}
        for code in ("N", "NR", "NF"):
            result = solve(tau, np.zeros_like(observed), observed, train, code)
            fits[split][code] = dict(coefficients_si=result["amplitudes"], held_out_log10_rms=result["test"])
        if split != "all":
            if any(fits[split]["NF"]["held_out_log10_rms"] >= fits[split][k]["held_out_log10_rms"] for k in ("N", "NR")):
                raise ValueError("Flicker no longer improves both family comparisons")
    return dict(url=panel["url"], sha256=panel["sha256"], figure=panel["figure"], selected=readings,
                columns=FFI_COLUMNS, fits=fits)


@lru_cache(maxsize=None)
def projection(axis: AxisConfig, dt: float, count: int) -> dict:
    """Exact native-grid first integral, checked by the existing 512-run ensemble."""
    return window(axis, dt, count, np.random.default_rng(37419))


def freeze(axis: AxisConfig) -> dict:
    """Hold the independent initial drift draw constant and preserve its marginal variance."""
    if not axis.bias_correlation_time or not isinstance(axis.bias_std, float) or not isinstance(axis.turn_on_bias_std, float):
        raise ValueError("Expected a scalar stationary bias")
    return dict(turn_on_bias_std=hypot(axis.turn_on_bias_std, axis.bias_std), bias_std=0., bias_correlation_time=None)


CHANNELS = (("gyroscope", "gyro"), ("accelerometer", "accel"))
RLG_ACCEL = {"hg1700": "quartz_rba", "hg5700": "quartz_vba", "hg9900": "quartz_qa"}
REPORTED = {
    "iphone_xr": ("bias_walk", "Capuano et al. · 4 h record · provisional Y readings only"),
    "iphone_13_pro": ("bias_walk", "Lago · Table 5.2 · 8 h record"),
    "livox_avia": ("m3dgr_experimental", "M3DGR · Livox Avia assembly"),
    "livox_mid_360": ("m3dgr_experimental", "M3DGR · Livox MID-360 assembly"),
}
COMPONENT = {"icm_20948", "ouster_os1_rev_c", "ouster_os1_rev_d"}


def flicker_settings(level: float | tuple[float, ...]) -> dict:
    return dict(flicker_bias_std=level, flicker_min_correlation_time=1.,
                flicker_max_correlation_time=10000., flicker_components=16)


def grade_settings(scope, allan_coefficient: bool) -> dict:
    """Use the selected grade's stability scale once, never a donor's absolute amplitude."""
    changes = {}
    for name, channel in CHANNELS:
        ref = getattr(scope, channel).stability
        if not ref or len(set(ref.xyz)) != 1 or ref.is_allan_minimum or ref.xyz[0] <= 0:
            raise ValueError("Expected one positive grade scale per channel")
        if ref.unit != ("°/h" if channel == "gyro" else "µg"):
            raise ValueError("Unexpected stability unit")
        level = ref.xyz[0] * (np.pi / 180 / 3600 if channel == "gyro" else 9.80665e-6)
        if allan_coefficient:
            if "Allan coefficients" not in ref.source:
                raise ValueError("Coefficient convention requires review")
            target = level * 0.664
        else:
            # Sensitivity assumption: allocate the whole scale to stationary bias RMS.
            # Convert from RMS to the implementation's finite-bank Allan target.
            _, stds = flicker_component_parameters(bank(1.))
            target = level / np.linalg.norm(stds)
        changes[name] = flicker_settings(float(target))
    return changes


def check_technology(family: str, tags: tuple[str, ...]) -> None:
    gyro = "rlg" if family in RLG_ACCEL else "mems_vibratory"
    accel = RLG_ACCEL.get(family, "mems")
    actual = {v for v in tags if v.startswith(("gyro_technology_", "accel_technology_"))}
    if actual != {"gyro_technology_" + gyro, "accel_technology_" + accel}:
        raise ValueError("Recheck the gyro and accelerometer technologies")


def slow_terms(row, p, fits, coeff):
    d, key = row.device, row.profile
    family = catalog[d].identity.family
    scope = profile_scope(d, key)
    check_technology(family, p.metadata.tags)
    if scope.gyro.terms != ("white",) or scope.accel.terms != ("white",):
        raise ValueError("Cannot stack a proxy over existing bias dynamics")
    if d in COMPONENT:
        study = fits["components"]["icm_20948"]
        if row.source_device != "icm_20948" or not all(f["use_for_sensitivity"] for f in study.values()):
            raise ValueError("Component attribution or trend screen no longer holds")
        changes = {}
        for name, channel in CHANNELS:
            if getattr(scope, channel).density_si != getattr(profile_scope("icm_20948"), channel).density_si:
                raise ValueError("Changed component white coefficient")
            amps = study[channel]["fits"]["all"]["FR"]["amplitudes_si"]
            changes[name] = flicker_settings(amps["F"]) | {"bias_random_walk_density": amps["R"]}
        warning = ("Only the component was tested. Assembly filtering and mounting are unknown. " if d != "icm_20948"
                   else "The 100 Hz test differs from the 200 Hz configuration. ")
        warning += ("A common flicker and bias walk fit follows the rise but understates the late slope. "
                    "Fit points span 1–23,042 s of averaging. Longer times extrapolate. No startup bias.")
        return ("component", "ICM-20948 trend sensitivity", study["gyro"]["title"], warning,
                [study["gyro"]["url"]], changes)
    if not scope.source_inputs or scope.source_inputs.source_device != d:
        raise ValueError("Missing grade-specific source")
    if family == "hg1930":
        warning = ("Against an unidentified HG1930 at roughly 130–4,200 s averaging times, this scenario "
                   "reduces acceleration mismatch but increases gyro mismatch. The gyro text and plot disagree. "
                   "The 0.664 conversion and 1–10,000 s flicker band are assumptions. No startup bias or "
                   "unbounded walk. The roughly 41 h plot span does not validate elapsed accuracy.")
        return ("family", "HG1930 grade proxy", "FFI 2014/01970 · Figures 3.143 and 3.156 · Honeywell N61-1637-001-002",
                warning, [fits[k]["url"] for k, _ in CHANNELS], grade_settings(scope, True))
    if family == "hg4930" and key == "nominal" and "N61-3380-000-000" in scope.source_inputs.title:
        ratios = [getattr(scope, k).density_si[0] / coeff[k]["n_si"] for _, k in CHANNELS]
        warning = (f"Study grade unknown. The 30 h calibration stream is unclear (600 Hz or 100 Hz). This profile uses {1/p.sample_period_s:g} Hz. "
                   f"White coefficients are {ratios[0]:.2f}× and {ratios[1]:.2f}× the study values (gyro and acceleration). "
                   "Only the bias-walk drives transfer, equally to XYZ. The fit interval is unknown. "
                   "The same study supplied the drives. Its plotted late rise exceeds the expected slope if τ scales "
                   "with time. No grade validation. Startup bias is omitted.")
        changes = {name: {"bias_random_walk_density": coeff[k]["k_si"]} for name, k in CHANNELS}
        return ("family", "HG4930 family proxy", str(coeff["gyro"]["study"]), warning, [coeff["gyro"]["source"]], changes)
    if family not in {"hg1120", "hg1125", "hg4930"}:
        raise ValueError("No reviewed grade mapping")
    warning = ("Uses this grade and condition's stability values as the RMS of a stationary bias. "
               "The 1–10,000 s correlation band is assumed. The resulting flattening and eventual decline are unverified. "
               "No bias walk or startup error is inferred.")
    return ("grade", "Grade stability sensitivity", scope.source_inputs.title, warning, [], grade_settings(scope, False))


# Use the named proxy records only. A new heavy-equipment model does not inherit this stress test.
INDUSTRIAL = {
    "trimble_gs520", "trimble_gs510", "trimble_ec520", "cat_3338538",
    "cat_4336936", "cat_5630598", "cat_5967347", "cat_6700535",
}


def remove_reversion(axis: AxisConfig, dt: float, expected_time: float = 300.) -> dict:
    """Preserve initial variance and one-step innovation variance, then remove mean reversion."""
    if (not isinstance(axis.bias_std, float) or axis.bias_std <= 0 or axis.bias_correlation_time != expected_time
            or np.any(axis.bias_random_walk_density) or np.any(axis.flicker_bias_std)):
        raise ValueError("Recheck the original stationary engineering assumption")
    _, variance = gauss_markov_parameters(axis.bias_std, axis.bias_correlation_time, dt)
    return axis.model_dump() | freeze(axis) | {"bias_random_walk_density": float(np.sqrt(variance / dt))}


def axis_case(review: dict, base, dt: float) -> dict:
    """Reconstruct each selected profile and test its simulation in SI."""
    axes = {}
    for name, sensor in CHANNELS:
        panel = review["panels"][sensor]
        selected = [panel["axes"][a] for a in "XYZ"]
        if review.get("window_passes"):
            rows = [s["window"] for s in selected]
            amps = [r["models"][r["model"]]["amplitudes_si"] for r in rows]
        elif review.get("replay_passes"):
            rows = [s["replay"] for s in selected]
            amps = [r["models"][r["model"]]["checks"]["both"]["amplitudes_si"] for r in rows]
        else:
            amps = [s["models"][s["model"]]["amplitudes_si"] for s in selected]
        cfg = getattr(base, name).model_dump() | flicker_settings(tuple(a["F"] for a in amps))
        if review.get("window_passes"):
            cfg["white_noise_density"] = 0.
            cfg["noise_covariance"] = np.diag([r["white_si"]**2 for r in rows]).tolist()
        cfg["bias_random_walk_density"] = tuple(a.get("R", 0.) for a in amps)
        axes[name] = axis = AxisConfig.model_validate(cfg)
        # Native-grid Monte Carlo verification, distinct from agreement with the source.
        checks = []
        for t in TIMES:
            if review.get("window_passes") and t > LIMIT:
                continue
            n = round(t / dt)
            w = projection(axis, dt, n)
            checks.append(dict(tau_s=w["tau_s"], native_samples=n, sigma_si=w["sigma"][0], rms_si=w["rms"][0]))
        panel["simulation"] = dict(runs=RUNS, windows=WINDOWS, seed=37419, estimates=checks)
    return axes


def bias_review(config: ImuConfig | ProfileDocument) -> dict:
    """Show what each channel assumes at long averaging times, independently of the physical studies."""
    tau = np.array([7200., 86400.])
    result = {}
    for name, unit in (("gyroscope", "rad/s"), ("accelerometer", "m/s²")):
        axis = getattr(config, name)
        terms = components(axis, tau)
        result[name] = dict(
            unit=unit, correlation_s=axis.bias_correlation_time, thermal_bias_coefficient=axis.thermal_bias_coefficient,
            variance_terms=list(terms), deviation_xyz=np.sqrt(sum(terms.values())).tolist(),
        )
    return dict(averaging_s=tau.tolist(), channels=result, scope="Additive model extrapolation only")


def build() -> tuple[dict, dict]:
    ffi = next(f for f in family_data() if f["family"] == "hg1930")
    fits = {p["channel"].lower(): family_fit(p) for p in ffi["figures"]}
    fits["hg1930"] = dict(
        tested_suffix=None, static_windows=ffi["static_windows"], comparisons={},
        scope="One unidentified unit. Compare each observed axis with every distinct grade prediction "
              "on the selected Allan points. No axis mapping, refit, performance ranking or validation. "
              "The elapsed-time plots are separate and never enter the Allan scores.",
    )
    fits["hg4930"] = dict(coordinate_review=hg4930_figure(), predictions={})
    fits["hg5700"] = dict(
        calibration=grade_calibration(), predictions={},
        scope="Only AA01 has residuals by sensor temperature. No timed bias data to test correlation or persistence.",
    )
    fits["components"] = {d: {channel: screen(d, channel) for _, channel in CHANNELS}
                          for d in ("icm_20948", "bmi088")}
    fits["axis_screen"] = axis_review()
    verify_windows(fits["axis_screen"])
    coeff = {p["channel"]: p for p in related_coefficients() if p["family"] == "hg4930"}
    cases = {}
    for row in load_ledger().reviews:
        d, key = row.device, row.profile
        device = catalog[d]
        family = device.identity.family
        review = fits["axis_screen"].get(d)
        paired = key == "nominal" and (d in (REPORTED.keys() | COMPONENT | INDUSTRIAL)
                                       or (review is not None and (review["passes"] or review.get("replay_passes")
                                                                    or review.get("window_passes"))))
        if not paired and row.decision != "experimental" and family not in {
            "hg4930", "hg1930", "hg1120", "hg1125", "hg5700", "hg9900", "hg1700"
        }:
            continue
        p = device.resolve(key)
        if sha256(p.config.model_dump_json().encode()).hexdigest() != row.config_sha256:
            raise ValueError(f"Unreviewed input {d}/{key}")
        base = p.config
        if family in ("hg4930", "hg5700"):
            fits[family]["predictions"][f"{d}/{key}"] = dict(profile=bias_review(base))
        sources = [s.model_dump(mode="json") for s in p.metadata.sources]
        basis_profile = None
        if d in INDUSTRIAL:
            if "heavy_equipment" not in p.metadata.tags or row.decision not in ("proxy", "assumption"):
                raise ValueError("Recheck machine-control model provenance")
            kind, label = "stress", "Drift stress test"
            source = "GS520 engineering assumptions · shared across eight nominal machine-control models"
            warning = ("No measured drift law. This stress test removes the assumed 300 s return toward zero "
                       "while preserving initial variance and each sample’s random input variance. "
                       "Continued growth is hypothetical. The eight results share the same assumptions.")
            axes = {name: remove_reversion(getattr(base, name), p.sample_period_s) for name, _ in CHANNELS}
        elif review is not None and review.get("window_passes"):
            kind, label = "window_fit", "Bounded figure fit"
            source = " · ".join(panel["title"] for panel in review["panels"].values())
            warning = ("Only for comparing Allan deviation at 0.1–7,200 s at 25 °C. Uses separate white "
                       "estimates from 0.1–1 s and assumes independent axes and a 1–10,000 s flicker band. "
                       "A fitted walk approximates the rise. The full figure check failed. "
                       "The 2 h averaging point does not validate 2 h of accumulated drift.")
            if review["window_sensitive"]:
                warning += " Reading uncertainty can change the result."
            axes = axis_case(review, base, p.sample_period_s)
            sources.extend(dict(url=panel["source"], date="2026-12-26", role="reference")
                           for panel in review["panels"].values())
        elif review is not None and review.get("replay_passes"):
            kind, label = "replay", "Figure reproduction"
            source = " · ".join(panel["title"] for panel in review["panels"].values())
            spans = []
            for sensor, panel in review["panels"].items():
                rows = [a["replay"] for a in panel["axes"].values()]
                lo, hi = max(r["first_s"] for r in rows), min(r["last_s"] for r in rows)
                spans.append(f"{sensor} {lo:.5g}–{hi:.5g} s")
            warning = ("This fit reproduces the figure but failed a separate prediction check. Sampled XYZ averaging times · "
                       + ", ".join(spans) + ". "
                       "The 1–10,000 s flicker band is assumed. A fitted walk can mimic a rise in this range. "
                       "Its continued growth is unverified. Accumulated errors are projections only.")
            if review["replay_sensitive"]:
                warning += " Reading uncertainty can change this result."
            axes = axis_case(review, base, p.sample_period_s)
            sources.extend(dict(url=panel["source"], date="2026-12-26", role="reference")
                           for panel in review["panels"].values())
        elif review is not None and review["passes"]:
            kind, label = "axis_fit", "Axis-specific sensitivity fit"
            source = " · ".join(panel["title"] for panel in review["panels"].values())
            warning = ("The shared-axis fit was withheld. Separate XYZ fits suggest rising acceleration deviation. "
                       "Gyro changes are within plot resolution. The 1–10,000 s flicker band is assumed. "
                       "Readings are shared across variants. ")
            if review["reading_sensitive"]:
                warning += "The result is sensitive to digitization. "
            if any(not result["passes"] for result in review["band_checks"].values()):
                warning += "Changing the flicker band can reverse the decision. "
            warning += "No elapsed run is qualified."
            axes = axis_case(review, base, p.sample_period_s)
            sources.extend(dict(url=panel["source"], date="2026-12-26", role="reference")
                           for panel in review["panels"].values())
        elif d in REPORTED:
            kind = "reported"
            basis_profile, source = REPORTED[d]
            candidate = device.resolve(basis_profile)
            if p.sample_period_s != candidate.sample_period_s:
                raise ValueError("Mismatched sample periods")
            scope = profile_scope(d, basis_profile)
            if any(set(getattr(scope, k).terms) != {"white", "walk"} for _, k in CHANNELS):
                raise ValueError("Expected a reported noise and walk pair")
            label = "Assembly study" if d.startswith("livox") else "Phone study with bias walk"
            warning = ("Replaces the chip proxy, including both white inputs, with the assembly fit. "
                       if d.startswith("livox") else "Adds the phone study’s bias walk to its white terms. ")
            warning += scope.restriction + " Continued growth outside the observations is assumed."
            axes = {name: getattr(candidate.config, name) for name, _ in CHANNELS}
            sources = [s.model_dump(mode="json") for s in candidate.metadata.sources]
        elif row.decision == "experimental":
            basis_profile = "long-fit-v1"
            candidate = resolve_for_horizon(d, "long-fit-v1", duration_s=7200, mode="research").profile
            kind, label = "experimental", "Experimental fit"
            source = "long-fit-v1 · digitized device figures"
            warning = "This separate fit replaces the selected error model. Its local Allan checks do not validate accumulated drift. Outside screened intervals the fit extrapolates."
            axes = {"gyroscope": candidate.config.gyroscope, "accelerometer": candidate.config.accelerometer}
            sources = [s.model_dump(mode="json") for s in candidate.metadata.sources]
        elif family in ("hg1700", "hg5700", "hg9900"):
            if key != "nominal":
                continue
            check_technology(family, p.metadata.tags)
            kind, label = "persistence", "Persistent initial bias"
            source = "Selected profile · sensitivity to assumed drift correlation"
            warning = "The initial drift is held fixed for the run. Its variance moves into the independent turn-on draw. This tests persistence only and gives no upper bound on real drift."
            if family == "hg5700":
                warning += " The nominal 300 s gyro and 250 s accelerometer correlation times remain unverified."
                if d == "hg5700aa01":
                    warning += " Measured calibration residuals vary with temperature. Both models omit thermal bias."
            axes = {name: dict(getattr(base, name).model_dump() | freeze(getattr(base, name))) for name in ("gyroscope", "accelerometer")}
        else:
            kind, label, source, warning, extra, changes = slow_terms(row, p, fits, coeff)
            axes = {name: getattr(base, name).model_dump() | update for name, update in changes.items()}
            sources.extend(dict(url=url, date="2026-12-26", role="reference") for url in extra)
        metadata = p.metadata.model_dump(mode="json")
        metadata.update(active=False, grade="Unqualified sensitivity study", sources=sources,
                        revision=f"{d}/{key} · {label} · v2",
                        tags=["unqualified_run", kind, "sensitivity", *(t for t in p.metadata.tags if "_technology_" in t)])
        doc = ProfileDocument.model_validate(dict(model_name=f"{d}/{key} · {label} · unqualified", metadata=metadata,
                                                   sample_period_s=p.sample_period_s, **axes))
        if family == "hg1930":
            fits["hg1930"]["comparisons"][f"{d}/{key}"] = ffi_screen(
                {name: fits[name]["selected"] for name, _ in CHANNELS}, base, doc
            )
        if family in ("hg4930", "hg5700"):
            fits[family]["predictions"][f"{d}/{key}"]["scenario"] = bias_review(doc)
        changed_white = any(getattr(doc, name).white_noise_density != getattr(base, name).white_noise_density
                            or getattr(doc, name).noise_covariance != getattr(base, name).noise_covariance
                            for name, _ in CHANNELS)
        if changed_white and kind not in ("reported", "experimental", "window_fit"):
            raise ValueError("A slow-term transfer changed white input")
        examples = []
        for t in TIMES:
            if kind == "window_fit" and t > LIMIT:
                continue
            count = round(t / p.sample_period_s)
            values = {}
            for name, output in (("gyroscope", "gyro_rad"), ("accelerometer", "accel_m_s")):
                values[output] = projection(getattr(base, name), p.sample_period_s, count)["sigma"][1]
                values["scenario_" + output] = projection(getattr(doc, name), p.sample_period_s, count)["sigma"][1]
            examples.append({"seconds": count * p.sample_period_s, **values})
        case = RunScenario.model_validate(dict(device=d, profile=key, base_sha256=row.config_sha256, kind=kind,
                                               label=label, source=source, warning=warning, document=doc, examples=examples,
                                               basis_profile=basis_profile, changes_white_input=changed_white,
                                               allan_window_s=(0.1, LIMIT) if kind == "window_fit" else None))
        cases[f"{d}/{key}"] = case.model_dump(mode="json", exclude={"allan_window_s"} if not case.allan_window_s else set())
    return cases, fits


if __name__ == "__main__":
    scenarios, diagnostics = build()
    from research.records import diagnostic_bytes, proposal

    proposal(TARGET.name).write_bytes(diagnostic_bytes(scenarios))
    from research.records import destination
    destination("allan.family_transfer").write_bytes(diagnostic_bytes(diagnostics))
    print(f"Generated {len(scenarios)} sensitivity cases")
