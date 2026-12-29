"""Generate separately selectable sensitivity cases. Never edit catalog baselines."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType
from typing import Final, TypeAlias, TypedDict

import numpy as np
from pydantic import JsonValue

from examples.catalog.cases import components
from examples.catalog.family_studies import (
    FFI_COLUMNS, LUONG_INPUTS, LUONG_STUDY, LUONG_TABLE, StudyCoefficients, family_data,
    ffi_screen, grade_calibration, hg4930_figure,
)
from examples.qualification.horizon import RUNS, WINDOWS, EnsembleWindow, simulate_window
from imu_error_model import AxisConfig, ImuConfig, LoadedProfile
from imu_catalog import catalog
from imu_error_model.config import AxisValue, ProfileDocument, ProfileMetadata, ProfileSource
from imu_catalog.qualification import ProfileReview, ProfileScope, load_ledger, profile_scope, resolve_for_horizon
from imu_catalog.qualification.scenarios import RunComparison, RunScenario, ScenarioKind, XYZ
from imu_error_model.processes import flicker_component_parameters
from research.allan.capture import ffi_records
from research.allan.models.axis_transfer import review as axis_review
from research.allan.models.component_transfer import ComponentScreen, screen
from research.allan.models.scenario_channels import AxisStudy, freeze, remove_reversion, select_study, with_dynamics
from research.allan.models.solver import Solution, bank, solve
from research.allan.models.window_fit import LIMIT, verify_windows
from research.records import destination, diagnostic_bytes, proposal

__all__ = [
    "AXIS_FITS", "BiasChannel", "BiasReport", "CHANNELS", "INDUSTRIAL", "TARGET", "TIMES",
    "bias_review", "build", "check_technology",
    "grade_config", "projection", "remove_reversion",
]

_Report: TypeAlias = dict[str, object]
_SEED: Final = 37419
ROOT: Final = Path(__file__).resolve().parents[3]
TARGET: Final = ROOT / "packages/imu-catalog/src/imu_catalog/qualification/run_scenarios.json"
AXIS_FITS: Final = Path(__file__).parents[1] / "reviewed/axis_fits.json"
TIMES: Final = (1, 60, 600, 3600, 7200, 14400, 28800, 43200, 86400)


def _family_fit(panel: ffi_records.Figure, readings: tuple[ffi_records.Reading, ...]) -> _Report:
    """Export the original figure identity, selected SI points and scores by split and model."""
    bins = np.array([row.quarter_decade for row in readings])
    tau = np.array([row.tau_s for row in readings])
    observed = np.array([[row.deviation_si for row in readings]])
    splits = {"alternate": bins % 2 == 0, "tail": bins < 11, "all": np.ones(len(readings), bool)}
    fits = {}
    for split, train in splits.items():
        models: dict[str, Solution] = {
            code: solve(tau, np.zeros_like(observed), observed, train, code)
            for code in ("N", "NR", "NF")
        }
        if split != "all":
            combined = models["NF"].test
            for key in ("N", "NR"):
                alternative = models[key].test
                if combined is None or alternative is None or combined >= alternative:
                    raise ValueError("Flicker no longer improves both family comparisons")
                ####
            ####
        ####
        fits[split] = {
            code: dict(coefficients_si=fit.amplitudes, held_out_log10_rms=fit.test)
            for code, fit in models.items()
        }
    ####
    return dict(url=panel.url, sha256=panel.sha256, figure=panel.figure, selected=readings,
                columns=FFI_COLUMNS, fits=fits)
####


@lru_cache(maxsize=4096)
def _sample(key: tuple[AxisConfig, float, int]) -> EnsembleWindow:
    """Reuse the same seeded calculation for identical channel, sample period and interval."""
    axis, dt, count = key
    result = simulate_window(axis, dt, count, np.random.default_rng(_SEED))
    for array in (
        result.sigma, result.rms, result.continuous_deviation, result.allan_quantiles,
        result.integral_quantiles, result.position_quantiles, *result.variance.values(),
    ):
        array.setflags(write=False)
    ####
    return replace(result, variance=MappingProxyType(result.variance))
####


def projection(axis: AxisConfig, dt: float, count: int) -> EnsembleWindow:
    """Return exact and simulated native-grid moments. Callers share the read-only arrays."""
    return _sample((axis, dt, count))
####


CHANNELS: Final = (("gyroscope", "gyro"), ("accelerometer", "accel"))
RLG_ACCEL: Final = {"hg1700": "quartz_rba", "hg5700": "quartz_vba", "hg9900": "quartz_qa"}
REPORTED: Final = {
    "iphone_xr": ("bias_walk", "Capuano et al. · 4 h record · provisional Y readings only"),
    "iphone_13_pro": ("bias_walk", "Lago · Table 5.2 · 8 h record"),
    "livox_avia": ("m3dgr_experimental", "M3DGR · Livox Avia assembly"),
    "livox_mid_360": ("m3dgr_experimental", "M3DGR · Livox MID-360 assembly"),
}
COMPONENT: Final = {"icm_20948", "ouster_os1_rev_c", "ouster_os1_rev_d"}


def grade_config(base: ImuConfig, scope: ProfileScope, *, allan_coefficient: bool) -> ImuConfig:
    """Use the selected grade's stability scale once, never a donor's absolute amplitude."""
    def target(gyro: bool) -> float:
        """Convert the stated channel scale to a finite-bank SI deviation target."""
        ref = (scope.gyro if gyro else scope.accel).stability
        if not ref or len(set(ref.xyz)) != 1 or ref.is_allan_minimum or ref.xyz[0] <= 0:
            raise ValueError("Expected one positive grade scale per channel")
        ####
        if ref.unit != ("°/h" if gyro else "µg"):
            raise ValueError("Unexpected stability unit")
        ####
        level = ref.xyz[0] * (np.pi / 180 / 3600 if gyro else 9.80665e-6)
        if allan_coefficient:
            if "Allan coefficients" not in ref.source:
                raise ValueError("Coefficient convention requires review")
            ####
            return float(level * 0.664)
        ####
        # Allocate the entire scale to stationary RMS in the sensitivity case.
        _, stds = flicker_component_parameters(bank(1.0))
        return float(level / np.linalg.norm(stds))
    ####

    return base.model_copy(update={
        "gyroscope": with_dynamics(base.gyroscope, flicker=target(True)),
        "accelerometer": with_dynamics(base.accelerometer, flicker=target(False)),
    })
####


def check_technology(family: str, tags: tuple[str, ...]) -> None:
    """Check both transducer technologies before transferring any long-term assumptions."""
    gyro = "rlg" if family in RLG_ACCEL else "mems_vibratory"
    accel = RLG_ACCEL.get(family, "mems")
    actual = {v for v in tags if v.startswith(("gyro_technology_", "accel_technology_"))}
    if actual != {"gyro_technology_" + gyro, "accel_technology_" + accel}:
        raise ValueError("Recheck the gyro and accelerometer technologies")
    ####
####


@dataclass(frozen=True, slots=True, kw_only=True)
class _Transfer:
    """Provenance and runnable channels for a single optional slow-process hypothesis."""

    kind: ScenarioKind
    label: str
    source: str
    warning: str
    config: ImuConfig
    references: tuple[str, ...] = ()
####


@dataclass(frozen=True, slots=True, kw_only=True)
class _Transfers:
    """Only the selected inputs of the component and family screens enter scenario generation."""

    component_gyro: AxisConfig
    component_accel: AxisConfig
    component_title: str
    component_url: str
    ffi_urls: tuple[str, str]
    grade_gyro: StudyCoefficients
    grade_accel: StudyCoefficients
####


def _transfers(
    gyro_screen: ComponentScreen, accel_screen: ComponentScreen, panels: Mapping[str, ffi_records.Figure],
) -> _Transfers:
    """Use only recognized component results from the same chip, channels and source."""
    if (gyro_screen.device != "icm_20948" or accel_screen.device != gyro_screen.device
            or (gyro_screen.sensor, accel_screen.sensor) != ("gyro", "accel")
            or gyro_screen.sha256 != accel_screen.sha256):
        raise ValueError("Component source or channel mismatch")
    ####

    def icm(study: ComponentScreen) -> AxisConfig:
        """Use the full fit only after both out-of-sample tests pass."""
        if not study.use_for_sensitivity:
            raise ValueError("Component trend screen no longer holds")
        ####
        levels = study.fits["all", "FR"].amplitudes_si
        if levels.keys() != {"F", "R"}:
            raise ValueError("Expected flicker and walk in the component sensitivity fit")
        ####
        return with_dynamics(AxisConfig(), flicker=levels["F"], walk=levels["R"])
    ####

    (gyro,) = (r for r in LUONG_INPUTS if r.channel == "gyro")
    (accel,) = (r for r in LUONG_INPUTS if r.channel == "accel")
    return _Transfers(
        component_gyro=icm(gyro_screen), component_accel=icm(accel_screen),
        component_title=gyro_screen.title, component_url=gyro_screen.url,
        ffi_urls=(panels["gyroscope"].url, panels["accelerometer"].url),
        grade_gyro=gyro, grade_accel=accel,
    )
####


def _slow_terms(row: ProfileReview, p: LoadedProfile, inputs: _Transfers) -> _Transfer:
    """Return a reviewed hypothesis for this exact device and condition without stacking dynamics."""
    d, key = row.device, row.profile
    family = catalog[d].identity.family
    scope = profile_scope(d, key)
    check_technology(family, p.metadata.tags)
    if scope.gyro.terms != ("white",) or scope.accel.terms != ("white",):
        raise ValueError("Cannot stack a proxy over existing bias dynamics")
    ####
    if d in COMPONENT:
        donor = profile_scope("icm_20948")
        if (
            row.source_device != "icm_20948" or scope.gyro.density_si != donor.gyro.density_si
            or scope.accel.density_si != donor.accel.density_si
        ):
            raise ValueError("Component attribution or white coefficient changed")
        ####
        def transfer(base: AxisConfig, model: AxisConfig) -> AxisConfig:
            return with_dynamics(base, flicker=model.flicker_bias_std, walk=model.bias_random_walk_density)
        ####

        warning = ("Only the component was tested. Assembly filtering and mounting are unknown. " if d != "icm_20948"
                   else "The 100 Hz test differs from the 200 Hz configuration. ")
        warning += ("A common flicker and bias walk fit follows the rise but understates the late slope. "
                    "Fit points span 1–23,042 s of averaging. Longer times extrapolate. No startup bias.")
        return _Transfer(
            kind="component", label="ICM-20948 trend sensitivity", source=inputs.component_title,
            warning=warning, references=(inputs.component_url,),
            config=ImuConfig(
                gyroscope=transfer(p.config.gyroscope, inputs.component_gyro),
                accelerometer=transfer(p.config.accelerometer, inputs.component_accel),
            ),
        )
    ####
    if not scope.source_inputs or scope.source_inputs.source_device != d:
        raise ValueError("Missing grade-specific source")
    ####
    if family == "hg1930":
        warning = ("Against an unidentified HG1930 at roughly 130–4,200 s averaging times, this scenario "
                   "reduces acceleration mismatch but increases gyro mismatch. The gyro text and plot disagree. "
                   "The 0.664 conversion and 1–10,000 s flicker band are assumptions. No startup bias or "
                   "unbounded walk. The roughly 41 h plot span does not validate elapsed accuracy.")
        return _Transfer(
            kind="family", label="HG1930 grade proxy",
            source="FFI 2014/01970 · Figures 3.143 and 3.156 · Honeywell N61-1637-001-002",
            warning=warning, references=inputs.ffi_urls, config=grade_config(p.config, scope, allan_coefficient=True),
        )
    ####
    if family == "hg4930" and key == "nominal" and "N61-3380-000-000" in scope.source_inputs.title:
        ratios = (
            scope.gyro.density_si[0] / inputs.grade_gyro.white,
            scope.accel.density_si[0] / inputs.grade_accel.white,
        )
        warning = ("Study grade unknown. The 30 h calibration stream is unclear (600 Hz or 100 Hz). "
                   f"This profile uses {1/p.sample_period_s:g} Hz. "
                   f"White coefficients are {ratios[0]:.2f}× and {ratios[1]:.2f}× the study values "
                   "(gyro and acceleration). "
                   "Only the bias-walk drives transfer, equally to XYZ. The fit interval is unknown. "
                   "The same study supplied the drives. Its plotted late rise exceeds the expected slope if τ scales "
                   "with time. No grade validation. Startup bias is omitted.")
        return _Transfer(
            kind="family", label="HG4930 family proxy", source=LUONG_STUDY, warning=warning,
            references=(LUONG_TABLE,),
            config=ImuConfig(
                gyroscope=with_dynamics(p.config.gyroscope, walk=inputs.grade_gyro.walk),
                accelerometer=with_dynamics(p.config.accelerometer, walk=inputs.grade_accel.walk),
            ),
        )
    ####
    if family not in {"hg1120", "hg1125", "hg4930"}:
        raise ValueError("No reviewed grade mapping")
    ####
    warning = ("Uses this grade and condition's stability values as the RMS of a stationary bias. "
               "The 1–10,000 s correlation band is assumed. The resulting flattening and eventual decline "
               "are unverified. "
               "No bias walk or startup error is inferred.")
    return _Transfer(
        kind="grade", label="Grade stability sensitivity", source=scope.source_inputs.title, warning=warning,
        config=grade_config(p.config, scope, allan_coefficient=False),
    )
####


# Use the named proxy records only. A new heavy-equipment model does not inherit this stress test.
INDUSTRIAL: Final = {
    "trimble_gs520", "trimble_gs510", "trimble_ec520", "cat_3338538",
    "cat_4336936", "cat_5630598", "cat_5967347", "cat_6700535",
}


def _axis_checks(axis: AxisConfig, dt: float, bounded: bool) -> dict[str, JsonValue]:
    """Export native simulated RMS and analytical deviations for each eligible time."""
    checks: list[JsonValue] = []
    for t in TIMES:
        if bounded and t > LIMIT:
            continue
        ####
        n = round(t / dt)
        result = projection(axis, dt, n)
        checks.append(dict(
            tau_s=result.tau_s, native_samples=n,
            sigma_si=result.allan_deviation.tolist(), rms_si=result.rms[0].tolist(),
        ))
    ####
    return {"runs": RUNS, "windows": WINDOWS, "seed": _SEED, "estimates": checks}
####


def _axis_transfer(review: AxisStudy, base: ImuConfig) -> _Transfer:
    """Build the approved comparison and retain the caveat of the corresponding review method."""
    gyro, accel = review.gyro, review.accel
    source = " · ".join((gyro.title, accel.title))
    if review.kind == "window_fit":
        label = "Bounded figure fit"
        warning = ("Only for comparing Allan deviation at 0.1–7,200 s at 25 °C. Uses separate white "
                   "estimates from 0.1–1 s and assumes independent axes and a 1–10,000 s flicker band. "
                   "A fitted walk approximates the rise. The full figure check failed. "
                   "The 2 h averaging point does not validate 2 h of accumulated drift.")
        if review.sensitive:
            warning += " Reading uncertainty can change the result."
        ####
    elif review.kind == "replay":
        label = "Figure reproduction"
        spans = [
            f"{sensor} {panel.first_s:.5g}–{panel.last_s:.5g} s"
            for sensor, panel in (("gyro", gyro), ("accel", accel))
        ]
        warning = ("This fit reproduces the figure but failed a separate prediction check. "
                   "Sampled XYZ averaging times · "
                   + ", ".join(spans) + ". "
                   "The 1–10,000 s flicker band is assumed. A fitted walk can mimic a rise in this range. "
                   "Its continued growth is unverified. Accumulated errors are projections only.")
        if review.sensitive:
            warning += " Reading uncertainty can change this result."
        ####
    else:
        label = "Axis-specific sensitivity fit"
        warning = ("The shared-axis fit was withheld. Separate XYZ fits suggest rising acceleration deviation. "
                   "Gyro changes are within plot resolution. The 1–10,000 s flicker band is assumed. "
                   "Readings are shared across variants. ")
        if review.sensitive:
            warning += "The result is sensitive to digitization. "
        ####
        if review.band_sensitive:
            warning += "Changing the flicker band can reverse the decision. "
        ####
        warning += "No elapsed run is qualified."
    ####
    return _Transfer(
        kind=review.kind, label=label, source=source, warning=warning, references=(gyro.url, accel.url),
        config=ImuConfig(gyroscope=gyro.apply(base.gyroscope), accelerometer=accel.apply(base.accelerometer)),
    )
####


class BiasChannel(TypedDict):
    """Channel columns in the exported report. Deviation rows give X, Y and Z in averaging-time order."""

    unit: str
    correlation_s: float | None
    thermal_bias_coefficient: AxisValue
    variance_terms: list[str]
    deviation_xyz: list[list[float]]
####


class BiasReport(TypedDict):
    """Extrapolations at the same averaging times for the gyroscope and accelerometer."""

    averaging_s: list[float]
    channels: dict[str, BiasChannel]
    scope: str
####


def bias_review(config: ImuConfig | ProfileDocument) -> BiasReport:
    """Export the two channel predictions and active variance terms at 2 and 24 hours of averaging."""
    tau = np.array([7200., 86400.])
    result: dict[str, BiasChannel] = {}
    for name, axis, unit in (
        ("gyroscope", config.gyroscope, "rad/s"), ("accelerometer", config.accelerometer, "m/s²")
    ):
        terms = components(axis, tau)
        result[name] = BiasChannel(
            unit=unit, correlation_s=axis.bias_correlation_time, thermal_bias_coefficient=axis.thermal_bias_coefficient,
            variance_terms=list(terms), deviation_xyz=np.sqrt(sum(terms.values())).tolist(),
        )
    ####
    return BiasReport(averaging_s=tau.tolist(), channels=result, scope="Additive model extrapolation only")
####


def _references(urls: tuple[str, ...]) -> tuple[ProfileSource, ...]:
    """Attach the original dated study references in sensor order."""
    return tuple(ProfileSource.model_validate(dict(url=url, date="2026-12-26")) for url in urls)
####


def _examples(base: ImuConfig, alternate: ImuConfig, dt: float, bounded: bool) -> tuple[RunComparison, ...]:
    """Pair XYZ integral spreads in radians and m/s on the same native grid in increasing time order."""
    result = []
    for t in TIMES:
        if bounded and t > LIMIT:
            continue
        ####
        count = round(t / dt)
        def spread(axis: AxisConfig) -> XYZ:
            values = projection(axis, dt, count).integral_sigma
            return float(values[0]), float(values[1]), float(values[2])
        ####

        result.append(RunComparison(
            seconds=count * dt, gyro_rad=spread(base.gyroscope), accel_m_s=spread(base.accelerometer),
            scenario_gyro_rad=spread(alternate.gyroscope), scenario_accel_m_s=spread(alternate.accelerometer),
        ))
    ####
    return tuple(result)
####


def build() -> tuple[dict[str, dict], dict]:
    """Export scenarios by device/profile plus family, component and fit diagnostics for the ledger."""
    ffi = next(f for f in family_data() if f["family"] == "hg1930")
    panels = ffi_records.channels(ffi["figures"])
    # The comparison export lists the gyro first. The figure register keeps PDF order.
    selected = {name: panels[name].selected() for name, _ in CHANNELS}
    fits: dict = {name: _family_fit(panel, selected[name]) for name, panel in panels.items()}
    comparisons: dict[str, dict] = {}
    fits["hg1930"] = dict(
        tested_suffix=None, static_windows=ffi["static_windows"], comparisons=comparisons,
        scope="One unidentified unit. Compare each observed axis with every distinct grade prediction "
              "on the selected Allan points. No axis mapping, refit, performance ranking or validation. "
              "The elapsed-time plots are separate and never enter the Allan scores.",
    )
    fits["hg4930"] = dict(coordinate_review=hg4930_figure(), predictions={})
    fits["hg5700"] = dict(
        calibration=grade_calibration(), predictions={},
        scope="Only AA01 has residuals by sensor temperature. No timed bias data to test correlation or persistence.",
    )
    component_reports = {
        name: {"gyro": screen(name, "gyro"), "accel": screen(name, "accel")}
        for name in ("icm_20948", "bmi088")
    }
    icm = component_reports["icm_20948"]
    inputs = _transfers(icm["gyro"], icm["accel"], panels)
    screens = axis_review()
    verify_windows(screens)
    decisions = {key: select_study(result) for key, result in screens.items()}
    fits["components"] = {
        device: {name: result.export() for name, result in results.items()}
        for device, results in component_reports.items()
    }
    fits["axis_screen"] = screens
    cases = {}
    for row in load_ledger().reviews:
        d, key = row.device, row.profile
        device = catalog[d]
        family = device.identity.family
        review = decisions.get(d)
        paired = key == "nominal" and (d in (REPORTED.keys() | COMPONENT | INDUSTRIAL) or review is not None)
        if not paired and row.decision != "experimental" and family not in {
            "hg4930", "hg1930", "hg1120", "hg1125", "hg5700", "hg9900", "hg1700"
        }:
            continue
        ####
        p = device.resolve(key)
        if sha256(p.config.model_dump_json().encode()).hexdigest() != row.config_sha256:
            raise ValueError(f"Unreviewed input {d}/{key}")
        ####
        base = p.config
        if family in ("hg4930", "hg5700"):
            fits[family]["predictions"][f"{d}/{key}"] = dict(profile=bias_review(base))
        ####
        sources = p.metadata.sources
        kind: ScenarioKind
        basis_profile = None
        if d in INDUSTRIAL:
            if "heavy_equipment" not in p.metadata.tags or row.decision not in ("proxy", "assumption"):
                raise ValueError("Recheck machine-control model provenance")
            ####
            kind, label = "stress", "Drift stress test"
            source = "GS520 engineering assumptions · shared across eight nominal machine-control models"
            warning = ("No measured drift law. This stress test removes the assumed 300 s return toward zero "
                       "while preserving initial variance and each sample’s random input variance. "
                       "Continued growth is hypothetical. The eight results share the same assumptions.")
            alternate = ImuConfig(
                gyroscope=remove_reversion(base.gyroscope, p.sample_period_s),
                accelerometer=remove_reversion(base.accelerometer, p.sample_period_s),
            )
        elif review is not None:
            axis_fit = _axis_transfer(review, base)
            kind, label, source, warning = axis_fit.kind, axis_fit.label, axis_fit.source, axis_fit.warning
            alternate = axis_fit.config
            panels_to_export = screens[d]["panels"]
            for sensor, channel in (("gyro", alternate.gyroscope), ("accel", alternate.accelerometer)):
                if not isinstance(panels_to_export, dict) or not isinstance(panel_export := panels_to_export[sensor], dict):
                    raise ValueError(f"Missing axis screen for {d}/{sensor}")
                ####
                panel_export["simulation"] = _axis_checks(
                    channel, p.sample_period_s, kind == "window_fit"
                )
            ####
            sources += _references(axis_fit.references)
        elif d in REPORTED:
            kind = "reported"
            basis_profile, source = REPORTED[d]
            candidate = device.resolve(basis_profile)
            if p.sample_period_s != candidate.sample_period_s:
                raise ValueError("Mismatched sample periods")
            ####
            scope = profile_scope(d, basis_profile)
            if any(set(getattr(scope, k).terms) != {"white", "walk"} for _, k in CHANNELS):
                raise ValueError("Expected a reported noise and walk pair")
            ####
            label = "Assembly study" if d.startswith("livox") else "Phone study with bias walk"
            warning = ("Replaces the chip proxy, including both white inputs, with the assembly fit. "
                       if d.startswith("livox") else "Adds the phone study’s bias walk to its white terms. ")
            warning += scope.restriction + " Continued growth outside the observations is assumed."
            alternate = candidate.config
            sources = candidate.metadata.sources
        elif row.decision == "experimental":
            basis_profile = "long-fit-v1"
            candidate = resolve_for_horizon(d, "long-fit-v1", duration_s=7200, mode="research").profile
            kind, label = "experimental", "Experimental fit"
            source = "long-fit-v1 · digitized device figures"
            warning = (
                "This separate fit replaces the selected error model. Its local Allan checks do not validate "
                "accumulated drift. Outside screened intervals the fit extrapolates."
            )
            alternate = candidate.config
            sources = candidate.metadata.sources
        elif family in ("hg1700", "hg5700", "hg9900"):
            if key != "nominal":
                continue
            ####
            check_technology(family, p.metadata.tags)
            kind, label = "persistence", "Persistent initial bias"
            source = "Selected profile · sensitivity to assumed drift correlation"
            warning = (
                "The initial drift is held fixed for the run. Its variance moves into the independent turn-on draw. "
                "This tests persistence only and gives no upper bound on real drift."
            )
            if family == "hg5700":
                warning += " The nominal 300 s gyro and 250 s accelerometer correlation times remain unverified."
                if d == "hg5700aa01":
                    warning += " Measured calibration residuals vary with temperature. Both models omit thermal bias."
                ####
            ####
            alternate = ImuConfig(gyroscope=freeze(base.gyroscope), accelerometer=freeze(base.accelerometer))
        else:
            slow = _slow_terms(row, p, inputs)
            kind, label, source, warning = slow.kind, slow.label, slow.source, slow.warning
            alternate = slow.config
            sources += _references(slow.references)
        ####
        metadata = ProfileMetadata(
            family=p.metadata.family, vendor=p.metadata.vendor, grade="Unqualified sensitivity study",
            revision=f"{d}/{key} · {label} · v2", source_date=p.metadata.source_date, sources=sources,
            tags=("unqualified_run", kind, "sensitivity", *(t for t in p.metadata.tags if "_technology_" in t)),
            active=False,
        )
        doc = ProfileDocument(
            model_name=f"{d}/{key} · {label} · unqualified", metadata=metadata, sample_period_s=p.sample_period_s,
            gyroscope=alternate.gyroscope, accelerometer=alternate.accelerometer,
        )
        if family == "hg1930":
            comparisons[f"{d}/{key}"] = ffi_screen(selected, base, doc)
        ####
        if family in ("hg4930", "hg5700"):
            fits[family]["predictions"][f"{d}/{key}"]["scenario"] = bias_review(doc)
        ####
        changed_white = any(getattr(doc, name).white_noise_density != getattr(base, name).white_noise_density
                            or getattr(doc, name).noise_covariance != getattr(base, name).noise_covariance
                            for name, _ in CHANNELS)
        if changed_white and kind not in ("reported", "experimental", "window_fit"):
            raise ValueError("A slow-term transfer changed white input")
        ####
        case = RunScenario(
            device=d, profile=key, base_sha256=row.config_sha256, kind=kind,
            label=label, source=source, warning=warning, document=doc,
            examples=_examples(base, alternate, p.sample_period_s, kind == "window_fit"),
            basis_profile=basis_profile, changes_white_input=changed_white,
            allan_window_s=(0.1, LIMIT) if kind == "window_fit" else None,
        )
        omitted = {"allan_window_s"} if not case.allan_window_s else set()
        cases[f"{d}/{key}"] = case.model_dump(mode="json", exclude=omitted)
    ####
    return cases, fits
####


if __name__ == "__main__":
    scenarios, diagnostics = build()

    proposal(TARGET.name).write_bytes(diagnostic_bytes(scenarios))
    destination("allan.family_transfer").write_bytes(diagnostic_bytes(diagnostics))
    print(f"Generated {len(scenarios)} sensitivity cases")
####
