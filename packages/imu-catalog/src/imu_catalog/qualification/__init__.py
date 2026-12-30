"""Opt-in, evidence-aware profile resolution. Existing device defaults remain unchanged."""

from bisect import bisect_left
from dataclasses import dataclass, field
from functools import lru_cache
from hashlib import sha256
from importlib.resources import files
from io import StringIO
import json
import math
from typing import Literal
import warnings

from .classes import InstrumentClass, instrument_class
from .comparison import AdditiveLimits, AxisTrace, FigureComparison, LocalComparison, RepeatedStudy, StudyRange, close_in_time, passes
from .ledger import (
    AllanCurve,
    ArchiveCapture,
    ChannelEvidence,
    ChannelReview,
    EvidenceLedger,
    EvidenceSource,
    FitReview,
    ParameterChange,
    ProfileReview,
    load_evidence,
    load_ledger,
)
from .engineering import EngineeringRun, engineering_role, run_options, with_startup
from imu_error_model.config import AxisValue
from .coverage import ModelCoverage, model_coverage
from .guide import IntegratedSpread, ModelGuide, ReadingAgreement, RunProjection, model_guide
from .growth import growth_case
from .walk import walk_axes, walk_case
from .scenarios import RunComparison, RunScenario, ShortNoiseCase, StressCase, StressTrace, run_scenario, short_noise_case, stress_case
from .usage import (
    ChannelScope,
    WalkCrossing,
    InputCell,
    SourceInputs,
    OperatingCondition,
    ProfileScope,
    StabilityReference,
    operating_conditions,
    profile_scope,
)
from ..catalogs import Catalog, catalog
from imu_error_model.profiles import LoadedProfile, load_profile_document_stream

__all__ = [
    "IntegratedSpread",
    "ModelGuide",
    "ReadingAgreement",
    "RunProjection",
    "model_guide",
    "InstrumentClass",
    "instrument_class",
    "EngineeringRun",
    "ModelCoverage",
    "model_coverage",
    "AllanCurve",
    "ArchiveCapture",
    "ChannelEvidence",
    "ChannelReview",
    "EvidenceLedger",
    "EvidenceSource",
    "FitReview",
    "ParameterChange",
    "ProfileReview",
    "load_evidence",
    "load_ledger",
    "ChannelScope",
    "WalkCrossing",
    "InputCell",
    "SourceInputs",
    "OperatingCondition",
    "operating_conditions",
    "ProfileScope",
    "StabilityReference",
    "profile_scope",
    "AdditiveLimits",
    "AxisTrace",
    "FigureComparison",
    "LocalComparison",
    "RepeatedStudy",
    "StudyRange",
    "repeated_studies",
    "figure_comparison",
    "ShortNoiseCase",
    "short_noise_case",
    "RunComparison",
    "RunScenario",
    "growth_case",
    "walk_case",
    "run_scenario",
    "StressCase",
    "StressTrace",
    "stress_case",
    "HorizonEvidence",
    "horizon_evidence",
    "HorizonWarning",
    "HorizonResult",
    "resolve_for_horizon",
]


class HorizonWarning(UserWarning):
    """The requested prediction lacks matching characterization."""
####


@dataclass(frozen=True)
class HorizonResult:
    """A simulation configuration and the limitations that travel with its use."""

    profile: LoadedProfile
    averaging_s: float | None
    duration_s: float | None
    sensor: str
    figure_ranges_s: dict[str, tuple[float, float]]
    limitations: tuple[str, ...]
    issues: tuple[str, ...]
    comparisons: dict[str, dict[str, LocalComparison]] = field(default_factory=dict)
    independent: tuple[StudyRange, ...] = ()
    source_whole_windows: int | None = None
    duration_cases: tuple[RunScenario, ...] = ()
    case_intervals_s: dict[str, list[tuple[float, float]]] = field(default_factory=dict)

    def engineering_runs(
        self, *, gyro_startup_rad_s: AxisValue | None = None, accel_startup_m_s2: AxisValue | None = None
    ) -> tuple[EngineeringRun, ...]:
        """Return all applicable cases and the selected control for paired elapsed-time studies.

        Pass scalar or XYZ residual standard deviations only for independently
        characterized turn-on offsets. Zero is an isolation experiment.
        """
        if self.duration_s is None:
            raise ValueError("Supply duration_s for elapsed-time comparisons")
        ####
        base = self.profile.config
        adjusted = gyro_startup_rad_s is not None or accel_startup_m_s2 is not None
        runs = []
        for case in (*self.duration_cases, None):
            config = with_startup(base, case, gyro_rad_s=gyro_startup_rad_s, accel_m_s2=accel_startup_m_s2)
            runs.append(EngineeringRun(engineering_role(case, self.case_intervals_s) if case else "control", config, case, adjusted))
        ####
        return tuple(runs)
    ####
####


@lru_cache(maxsize=1)
def _figures() -> dict:
    return json.loads(files("imu_catalog.qualification").joinpath("figures.json").read_bytes())
####


def _study(device: str, index: Catalog) -> dict | None:
    selected = index[device]
    device = selected.name
    study = _figures().get(device) if device in catalog and selected == catalog[device] else None
    if study:
        baseline = selected.resolve()
        if (
            baseline.sample_period_s != study["sample_period_s"]
            or sha256(baseline.config.model_dump_json().encode()).hexdigest() != study["baseline_sha256"]
        ):
            study = None
        ####
    ####
    return study
####


@dataclass(frozen=True)
class HorizonEvidence:
    """Source time spans in seconds. Empty intervals mean no eligible comparison."""

    basis: str
    note: str
    source_record_s: float | None
    figure_ranges_s: dict[str, tuple[float, float]]
    screened_intervals_s: dict[str, list[tuple[float, float]]]
    physical_run_limit_s: float | None = None
    alternative_intervals_s: dict[str, list[tuple[float, float]]] = field(default_factory=dict)
    conditions: tuple[OperatingCondition, ...] = ()
    primary_fit_intervals_s: dict[str, list[tuple[float, float]]] = field(default_factory=dict)
    coordinate_fit_intervals_s: dict[str, list[tuple[float, float]]] = field(default_factory=dict)

    def whole_windows(self, averaging_s: float) -> int | None:
        """Count complete disjoint windows that could fit in the stated record.

        The calculation is geometric. It does not assert an estimator, number
        of independent differences, or continuity of the underlying samples.
        None indicates an unknown record length.
        """
        if not math.isfinite(averaging_s) or averaging_s <= 0:
            raise ValueError("Averaging time must be finite and positive")
        ####
        if self.source_record_s is None:
            return None
        ####
        return math.floor(self.source_record_s / averaging_s)
    ####
####


def _profile_study(index: Catalog, device: str, profile: str) -> dict | None:
    selected = index[device]
    study = _study(selected.name, index)
    if profile not in selected.profiles and not (profile == "long-fit-v1" and study and study["document"]):
        raise ValueError(f"Unknown horizon profile {device}/{profile}")
    ####
    if not study or profile not in study["profiles"]:
        return None
    ####
    record = study["profiles"][profile]
    if profile != "long-fit-v1":
        p = selected.resolve(profile)
        if (
            p.sample_period_s != record["period_s"]
            or sha256(p.config.model_dump_json().encode()).hexdigest() != record["config_sha256"]
        ):
            return None
        ####
    ####
    return study
####


def repeated_studies(device: str, profile: str = "nominal", *, index: Catalog = catalog) -> tuple[RepeatedStudy, ...]:
    """Check a profile against external repeats, kept apart from the primary figure."""
    info = _profile_study(index, device, profile)
    if not info:
        return ()
    ####
    period = info["profiles"][profile]["period_s"]
    return tuple(
        RepeatedStudy(
            item["title"],
            item["source"],
            item["sha256"],
            item["condition"],
            item["sensor"],
            item["axis"],
            item["group"],
            item["printed_statistic"],
            item["sample_hz"],
            3600 * item["record_hours"] if item["record_hours"] else None,
            {
                label: AxisTrace(
                    tuple(trace["tau_s"][start:]),
                    tuple(trace["observed_si"][start:]),
                    tuple(trace["predictions"].get(profile, ())),
                    item["reading_allowance_decades"],
                    tuple(trace["printed_values"][start:]),
                    item["printed_unit"],
                    printed_statistic=item["printed_statistic"],
                )
                for label, trace in item["traces"].items()
                if (start := bisect_left(trace["tau_s"], period)) < len(trace["tau_s"])
            },
        )
        for item in info.get("repeats", [])
        if any(trace["tau_s"] and trace["tau_s"][-1] >= period for trace in item["traces"].values())
    )
####


def figure_comparison(
    device: str,
    profile: str = "nominal",
    *,
    sensor: Literal["gyro", "accel"],
    index: Catalog = catalog,
) -> FigureComparison | None:
    """Return digitized points and the specified profile's additive Allan prediction.

    No match returns None. Axes are exactly those printed, with an unspecified
    trace compared only when all three predictions coincide. A close pair of
    readings is descriptive and never qualifies a physical run.
    """
    if sensor not in ("gyro", "accel"):
        raise ValueError("Unknown sensor")
    ####
    study = _profile_study(index, device, profile)
    if not study:
        return None
    ####
    info = study["channels"].get(sensor)
    if not info:
        return None
    ####
    axes = {
        axis: AxisTrace(
            tuple(trace["tau_s"]),
            tuple(trace["observed_si"]),
            tuple(trace["predictions"].get(profile, ())),
            info.get("reading_allowance_decades", 0.0),
            tuple(trace["printed_values"]),
            info["printed_unit"],
            tuple(sorted(info.get("supplemental_s", []) + trace.get("extra_s", []))),
            info.get("edge_position_decades", 0.0),
            info.get("edge_height_decades", 0.0),
            tuple((lo, hi) for lo, hi in trace.get("source_interval_si", [])),
            info["printed_statistic"],
        )
        for axis, trace in info["traces"].items()
    }
    return FigureComparison(
        sensor,
        info["title"],
        info["url"],
        info["source_sha256"],
        info["condition"],
        tuple(info["shared_devices"]),
        axes,
        info.get("provisional", False),
        tuple(info.get("supplemental_s", ())),
        info.get("coordinate_check"),
    )
####


def _intervals(channel: dict, *, stress: bool = False) -> list[tuple[float, float]]:
    """Merge adjacent eligible brackets without bridging rejected points."""
    result: list[tuple[float, float]] = []
    ratios = channel["fit_over_figure"]
    allowance = channel.get("reading_allowance_decades", 0.0) if stress else 0.0
    for j, t in enumerate(channel["tau_s"]):
        if ratios and all(passes(values[j], allowance) for values in ratios.values()):
            if result and j and result[-1][1] == channel["tau_s"][j - 1] and close_in_time(result[-1][1], t):
                result[-1] = (result[-1][0], t)
            else:
                result.append((t, t))
            ####
        ####
    ####
    return result
####


def _check_repeats(
    device: str, primary: dict[str, list[tuple[float, float]]], index: Catalog
) -> dict[str, list[tuple[float, float]]]:
    """Keep the fit's original screen, narrowed by any independent named-axis panel.

    For a repeated study require a close bracket for every trace. This is a
    conservative conflict veto, not a confidence test or a prediction bound.
    """
    screened = primary.copy()
    for panel in repeated_studies(device, "long-fit-v1", index=index):
        if panel.axis == "unspecified" or panel.sensor not in screened:
            continue
        ####
        spans = screened[panel.sensor]
        for trace in panel.traces.values():
            if not spans:
                break
            ####
            close = trace.matching_brackets()
            spans = [(max(a, c), min(b, d)) for a, b in spans for c, d in close if max(a, c) <= min(b, d)]
        ####
        screened[panel.sensor] = spans
    ####
    return screened
####


_RECORDS = {
    "bmi088": (
        43200,
        "Huang et al. (2023), Figure 9. One unit at 100 Hz. A separate X-accelerometer trace reaches further, with no reported record length.",
    ),
    "ICM-42688-P": (
        28800,
        "Zhu et al. (2026), Figure 2. Only a single unnamed gyro axis is shown for eight devices at 200 Hz.",
    ),
    "icm_20948": (
        237600,
        "Jain (2026), Figure B.20. A separate 100 Hz device test with unknown filtering differs from this 200 Hz noise model.",
    ),
    "iphone_xr": (14400, "Capuano et al. (2023), Tables 4–5. Only Y has printed curves."),
    "iphone_4": (
        28800,
        "Niu et al. (2015), Figure 2 and Table 3. The one-second interpretation is provisional. Table 3 labels conflict with the plotted units.",
    ),
    "iphone_13_pro": (28800, "Lago (2023), Table 5.2. The axis aggregation is uncertain."),
    "xsens_mti_630": (10800, "IILABS stationary plots. The white model understates late deviations."),
}


def horizon_evidence(device: str, profile: str = "nominal", *, index: Catalog = catalog) -> HorizonEvidence:
    """Inspect a profile's evidence without selecting an arbitrary averaging time."""
    selected = index[device]
    device = selected.name
    study = _study(device, index)
    conditions = operating_conditions(device, index=index)
    ranges = {k: (c["first_s"], c["last_s"]) for k, c in study["channels"].items()} if study else {}
    primary = {}
    coordinate = {}
    intervals = {}
    if profile in ("nominal", "long-fit-v1") and study and study["document"]:
        primary = {k: _intervals(c) for k, c in study["channels"].items()}
        coordinate = {k: _intervals(c, stress=True) for k, c in study["channels"].items()}
        intervals = _check_repeats(device, coordinate, index)
    ####
    if profile == "long-fit-v1" and primary:
        return HorizonEvidence(
            "experimental fit",
            "Local agreement with digitized figures only.",
            None,
            ranges,
            intervals,
            conditions=conditions,
            primary_fit_intervals_s=primary,
            coordinate_fit_intervals_s=coordinate,
        )
    ####
    row = next((o for o in selected.offerings if o.profile == profile), None)
    if row is None:
        raise ValueError(f"Unknown horizon profile {device}/{profile}")
    ####
    duration = None
    if device not in catalog or selected != catalog[device]:
        basis, note = "extension", "No matching built-in characterization review."
    elif device in _RECORDS:
        duration, note = _RECORDS[device]
        basis = "stationary study"
        note += f" The {duration / 3600:g}-hour recording does not qualify an averaging interval."
    elif device in ("ideal", "human"):
        basis = "reference"
        note = (
            "No hardware claim."
            if device == "ideal"
            else "Threshold approximation. No validated physiological interval."
        )
    elif profile == "m3dgr_experimental":
        basis, note = (
            "assembly fit",
            "M3DGR reports fitted N and K without a record duration or supported averaging interval.",
        )
    elif any(rel.kind == "uses_estimate" for rel in selected.identity.relationships):
        basis, note = "proxy", "Borrowed inputs are a proxy. Donor time support does not transfer to this device."
    elif device in ("hg1930aa50", "hg1930ba50", "hg1930ca50"):
        basis, note = (
            "specifications",
            "FFI 2014/01970 does not identify the tested HG1930 suffix. Its curves cannot qualify this grade.",
        )
    elif selected.identity.family == "hg4930":
        basis, note = (
            "specifications",
            "Luong (2025) reports about 30 hours of stationary HG4930 data. The grade and exact stream "
            "used for calibration are unclear. The fitted coefficients cannot qualify this configuration.",
        )
    elif selected.identity.family == "hg1700":
        basis, note = (
            "specifications",
            "Published HG1700 studies lack the ordering suffix. They cannot establish this grade's drift.",
        )
    elif device == "bmi085" and study:
        basis, note = (
            "separate studies",
            "Buchanan reports 3 h at 100 Hz for acceleration. Bakalli et al. report 12 h replicates at 200 Hz "
            "for X with inconsistent wavelet scaling. Neither study supplies a six-axis validation.",
        )
    elif study and any(c.get("provisional") for c in study["channels"].values()):
        basis, note = (
            "provisional reading",
            "Pulse-40 V1 mean of 32 sensors. The variance heading conflicts with unsquared axes. Read as deviation for diagnosis only.",
        )
    elif study:
        basis, note = "digitized figure", "Figure coverage alone does not qualify the configured profile."
    elif row.noise_evidence == "assumed" or row.noise_evidence == "estimate":
        basis, note = "estimate", "Engineering assumptions have no matched time-dependent validation."
    else:
        basis, note = "specifications", "Scalar specifications do not establish performance over an averaging interval."
    ####
    return HorizonEvidence(
        basis,
        note,
        duration,
        ranges,
        {},
        alternative_intervals_s=intervals,
        conditions=conditions,
        primary_fit_intervals_s=primary,
        coordinate_fit_intervals_s=coordinate,
    )
####


def resolve_for_horizon(
    device: str,
    profile: str = "nominal",
    *,
    averaging_s: float | None = None,
    duration_s: float | None = None,
    sensor: Literal["gyro", "accel", "both"] = "both",
    mode: Literal["warn", "strict", "research"] = "warn",
    seed: int | None = None,
    index: Catalog = catalog,
) -> HorizonResult:
    """Check stationary Allan averaging time and physical run duration independently.

    Strict mode requires an explicitly selected screened curve fit in range for
    every requested sensor, including independent named-axis panels where available.
    Duration cases expose separate sensitivity configurations on their example grids.
    No current curve qualifies accumulated errors over
    a physical run. Research mode returns the same issues without emitting them.
    """
    if mode not in ("warn", "strict", "research") or sensor not in ("gyro", "accel", "both"):
        raise ValueError("Unknown horizon policy or sensor")
    ####
    if averaging_s is None and duration_s is None:
        raise ValueError("Supply averaging_s or duration_s")
    ####
    for value in (averaging_s, duration_s):
        if value is not None and (not math.isfinite(value) or value <= 0):
            raise ValueError("Times must be finite and positive")
        ####
    ####
    selected = index[device]
    device = selected.name
    study = _study(device, index)
    fitted = profile == "long-fit-v1"
    if fitted:
        if seed is not None or not study or not study["document"]:
            raise ValueError("No matching fixed experimental long-fit-v1 configuration for this request")
        ####
        loaded = load_profile_document_stream(
            StringIO(json.dumps(study["document"])), source_path=f"{device}/long-fit-v1"
        )
    else:
        loaded = selected.resolve(profile, seed=seed)
    ####

    independent: list[StudyRange] = []
    source_windows = None
    comparisons: dict[str, dict[str, LocalComparison]] = {}
    issues: list[str] = []
    limitations: list[str] = []
    ranges: dict[str, tuple[float, float]] = {}
    evidence = horizon_evidence(device, profile, index=index)
    limitations.append(evidence.note)
    for item in evidence.conditions:
        if sensor != "both" and item.sensor not in (sensor, "both"):
            continue
        ####
        access = " · indexed text only" if item.source_sha256 is None else ""
        limitations.append(f"{item.text} ({item.title}, p. {item.page}{access})")
        if (
            item.kind == "bias_window"
            and item.seconds is not None
            and duration_s is not None
            and duration_s >= item.seconds
        ):
            issues.append(
                f"The {duration_s:g} s run exceeds the {item.sensor} stability condition "
                f"(<{item.seconds:g} s in {item.title}, p. {item.page})."
            )
        ####
    ####
    if not fitted:
        use = profile_scope(device, profile, seed=seed, index=index)
        limitations.extend([use.purpose, use.restriction])
        if evidence.basis in ("proxy", "assembly fit", "extension", "reference", "provisional reading"):
            issues.append(evidence.note)
        ####
        if use.noise_input not in ("extension", "zero"):
            for key, channel in (("gyro", use.gyro), ("accel", use.accel)):
                if sensor in ("both", key):
                    # Consider the longest requested scale, without conflating the two observables.
                    issues.append(f"{key} {channel.caution(max(duration_s or 0, averaging_s or 0))}")
                    crossings = channel.white_below_minimum_s()
                    if averaging_s is not None and crossings is not None:
                        axes = [a for a, t in zip("XYZ", crossings, strict=True) if averaging_s > t and not math.isclose(averaging_s, t)]
                        if axes:
                            issues.append(
                                f"{key} {''.join(axes)} white-only prediction at {averaging_s:g} s falls below the "
                                "published typical Allan minimum. The model omits bias dynamics."
                            )
                        ####
                    ####
                ####
            ####
        ####
    ####
    duration_cases: tuple[RunScenario, ...] = ()
    if duration_s is not None and duration_s < loaded.sample_period_s:
        raise ValueError("Duration is below the sample period")
    ####
    if duration_s is not None:
        issues.append(f"No physical run or accumulated-error qualification for {duration_s:g} s")
    ####
    if duration_s is not None and not fitted:
        # Compare only scenarios reviewed for this exact profile. Their examples
        # describe integrated uncertainty and cannot qualify any Allan interval.
        options = run_options(device, profile, index=index)
        parent = options.stress_case or options.run_scenario
        skip = None
        if options.walk_case and parent and sensor != "both":
            axis = parent.document.gyroscope if sensor == "gyro" else parent.document.accelerometer
            if walk_axes(axis).all():
                skip = options.walk_case
            ####
        ####
        duration_cases = tuple(
            case for case in options.choices() if case is not skip
            and case.examples[0].seconds - loaded.sample_period_s / 2 <= duration_s
            <= case.examples[-1].seconds + loaded.sample_period_s / 2
        )
        for case in duration_cases:
            limitations.append(f"{case.label} · {case.warning}")
            example = case.comparison_at(duration_s)
            ratios = []
            if example:
                for key, base, other in (
                    ("gyro", example.gyro_rad, example.scenario_gyro_rad),
                    ("accel", example.accel_m_s, example.scenario_accel_m_s),
                ):
                    if sensor not in ("both", key) or not all(base):
                        continue
                    ####
                    values = [b / a for a, b in zip(base, other, strict=True)]
                    labels = [f"{v:,.4g}" for v in values]
                    text = labels[0] if len(set(labels)) == 1 else "/".join(labels)
                    ratios.append(f"{key} XYZ {text}×")
                ####
            ####
            detail = "Integrated σ relative to selected profile: " + ", ".join(ratios) if ratios else "No paired value on this sample grid"
            changed = ", changes white noise" if case.changes_white_input else ""
            issues.append(f"{case.label} (sensitivity only{changed}, no bound). {detail}.")
        ####
    ####
    if averaging_s is not None:
        if averaging_s < loaded.sample_period_s:
            raise ValueError("Averaging time is below the sample period")
        ####
        if duration_s is not None and duration_s < 2 * averaging_s:
            issues.append("The requested record cannot supply two adjacent averaging windows")
        ####
        source_windows = evidence.whole_windows(averaging_s)
        if source_windows is not None:
            limitations.append(
                f"At most {source_windows} whole {averaging_s:g} s windows fit in the reported record. "
                "This count gives no effective degrees of freedom."
            )
            if source_windows < 2:
                issues.append("The reported source record cannot supply two whole windows at this averaging time.")
            ####
        ####
        for repeat in repeated_studies(device, profile, index=index):
            if sensor in ("both", repeat.sensor):
                comparison = repeat.at(averaging_s)
                independent.append(comparison)
                limits = comparison.observed_over_model
                if limits:
                    if comparison.model_low or comparison.model_high:
                        issues.append(
                            f"{comparison.sensor} {comparison.axis} comparison ({comparison.group}) · "
                            f"{comparison.model_low} of {comparison.available} traces above the prediction tolerance, "
                            f"{comparison.model_high} below. A trace can cross both limits."
                        )
                    ####
                    limitations.append(
                        f"{comparison.title}, {comparison.group} ({comparison.axis}) · {comparison.available}/{comparison.total} comparable. "
                        f"Observed / predicted deviation {limits[0]:.3g}–{limits[1]:.3g}×. {repeat.condition}"
                    )
                ####
            ####
        ####
        if not study:
            issues.append("No matched digitized Allan figure")
        else:
            sensors = ("gyro", "accel") if sensor == "both" else (sensor,)
            if not fitted:
                eligible = duration_s is None and all(
                    any(lo <= averaging_s <= hi for lo, hi in evidence.alternative_intervals_s.get(key, []))
                    for key in sensors
                )
                hint = " Consider long-fit-v1 for a separate experimental comparison." if eligible else ""
                issues.append("The selected profile has no screened Allan interval." + hint)
            ####
            for key in sensors:
                source = figure_comparison(device, profile, sensor="gyro" if key == "gyro" else "accel", index=index)
                if source:
                    comparisons[key] = source.at(averaging_s)
                    if source.provisional:
                        issues.append(f"{key} trace interpretation is provisional.")
                    ####
                    if not fitted and set(source.axes) != set("XYZ"):
                        issues.append(f"{key} figure axes: {', '.join(source.axes)}. No verified XYZ coverage.")
                    ####

                    for axis, local in comparisons[key].items():
                        if local.edge_sensitive:
                            issues.append(f"{key} {axis} is within one PDF point of the printed endpoint")
                        ####
                        if local.status == "gap":
                            issues.append(
                                f"{key} {axis} has a gap in readings from {local.times_s[0]:.6g} to {local.times_s[-1]:.6g} s"
                            )
                        elif not fitted and local.status in ("underpredicts", "overpredicts", "mixed"):
                            detail = ", ".join(
                                f"{value:.3g}× at {t:.6g} s"
                                for t, value in zip(local.times_s, local.observed_over_model, strict=True)
                            )
                            issues.append(f"{key} {axis} figure / selected prediction {detail}")
                        ####
                    ####
                ####
                if not source:
                    issues.append(
                        f"No matched {key} figure for this profile"
                        if not any(r.sensor == key for r in independent)
                        else f"{key} has only unassigned traces, with no primary axis-specific figure"
                    )
                    continue
                ####
                f = study["channels"][key]
                lo, hi = f["first_s"], f["last_s"]
                ranges[key] = (lo, hi)
                limitations.append(
                    f"{key} · {f['condition']} · axes {', '.join(f['axes'])} · source SHA-256 {f['source_sha256']}"
                )
                if source.coordinate_check:
                    limitations.append(source.coordinate_check)
                ####
                if f.get("reading_allowance_decades"):
                    limitations.append(
                        f"{key} reading allowance {f['reading_allowance_decades']:.4g} decades. "
                        "This tests figure resolution only."
                    )
                ####
                if len(f["shared_devices"]) > 1:
                    limitations.append(f"{key} figure shared across variants")
                ####
                if not lo <= averaging_s <= hi:
                    issues.append(f"{key} averaging time {averaging_s:g} s outside digitized range {lo:.6g}–{hi:.6g} s")
                elif fitted:
                    raw_match = any(a <= averaging_s <= b for a, b in evidence.primary_fit_intervals_s[key])
                    robust = any(a <= averaging_s <= b for a, b in evidence.coordinate_fit_intervals_s[key])
                    if raw_match and not robust:
                        margin = f["reading_allowance_decades"]
                        issues.append(
                            f"{key} match is sensitive to plot coordinates. "
                            f"Allowing {margin:.4g} decades for reading the axes removes this interval."
                        )
                    elif robust and not any(a <= averaging_s <= b for a, b in evidence.screened_intervals_s[key]):
                        issues.append(
                            f"{key} matches the primary figure only. Independent runs or units lack consistent agreement."
                        )
                    ####
                    ticks = f["tau_s"]
                    if not ticks[0] <= averaging_s <= ticks[-1]:
                        issues.append(
                            f"{key} is inside the extended trace, outside the fit screen {ticks[0]:.6g}–{ticks[-1]:.6g} s"
                        )
                        continue
                    ####
                    upper = bisect_left(ticks, averaging_s)
                    lower = upper if ticks[upper] == averaging_s else upper - 1
                    for axis, ratios in f["fit_over_figure"].items():
                        for j in range(lower, upper + 1):
                            ratio = ratios[j]
                            if not passes(ratio):
                                issues.append(f"{key} {axis} fit is {ratio:.3g} times the figure at {ticks[j]:.6g} s")
                            ####
                        ####
                    ####
                ####
            ####
        ####
    ####
    if fitted:
        limitations.append(
            "Experimental interpolation with assumed flicker time scales. No independent hardware validation."
        )
    ####
    if issues:
        message = f"{device} / {profile} · " + " ".join(issues)
        if mode == "strict":
            raise ValueError(message)
        ####
        if mode == "warn":
            warnings.warn(message, HorizonWarning, stacklevel=2)
        ####
    ####
    return HorizonResult(
        loaded,
        averaging_s,
        duration_s,
        sensor,
        ranges,
        tuple(limitations),
        tuple(issues),
        comparisons,
        tuple(independent),
        source_windows,
        duration_cases,
        evidence.alternative_intervals_s if duration_cases else {},
    )
####
