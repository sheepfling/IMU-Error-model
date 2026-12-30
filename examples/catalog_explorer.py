"""Build an offline catalog with reproducible profile downloads."""

import argparse
import base64
import csv
import gzip
import hashlib
import json
import sys
import warnings
from dataclasses import asdict, replace
from functools import lru_cache
from math import degrees
from pathlib import Path
from typing import NotRequired, TypedDict
from zlib import crc32

import numpy as np

from pydantic import JsonValue, ValidationError

from imu_error_model import LoadedProfile, ProfileSource
from imu_catalog import (
    Measurement, StationaryResult,
    Catalog,
    DeviceKind,
    DeviceIdentity,
    Parameter,
    ProfileOffering,
    PublishedPerformance,
    ScenarioParameter,
    catalog,
)
from imu_error_model.config import AxisConfig, ProfileDocument
from imu_catalog.catalogs import DevicePresentation
from imu_catalog.plugins import validate_catalog
from imu_catalog.quantities import Specification
from imu_catalog.qualification.analytical import prediction as allan_prediction
from imu_catalog.qualification.walk import walk_axes
from imu_catalog.qualification.engineering import run_options
from imu_catalog.qualification import ProfileScope, figure_comparison, horizon_evidence, load_ledger, model_guide, profile_scope, repeated_studies, resolve_for_horizon, run_scenario, short_noise_case, stress_case


# Keep the script entry point and module builds on the same numerical helpers.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
####

from research import archives, ingestion
from research.benchmarks import Sensitivity
from research.bundle import model_pair
from research.run_review import guide_summary
from examples.catalog.allan import predictions
from examples.catalog.recommendations import recommendation
from examples.catalog.replay import reconcile
from examples.catalog.field_studies import cross_checks
from examples.catalog.cases import readings as option_readings, scores
from examples.studies.bias_study import bias_studies
from examples.studies.thermal_study import studies as thermal_studies
from research.intake import Register, read_register
from research.allan.models.reviewed import FitLibrary, FitStudy, library, review_file
from examples.catalog.experiments import experiments
from examples.catalog.projection import accumulation_example, interval_review, projections, review_windows
from examples.catalog.family_studies import (
    FFI_COLUMNS, family_data, ffi_screen, grade_calibration, hg4930_figure, related_coefficients,
)
from research.allan.capture import ffi_records
from examples.qualification.horizon import TIMES as REVIEW_TIMES
from examples.qualification.horizon_native import fingerprint
from examples.catalog.terms import terms
from examples.catalog.classification import parameter_basis, vocabulary
from examples.catalog.data import Channel, ScenarioMetrics, chart_data, scenario_metrics, simulate
from examples.studies.cat_specs import ASSEMBLIES, GS520Sheet
from examples.qualification.qualify_catalog import OUTPUT, Run
from examples.qualification.source_review import Inspection, PublicCheck, claims, registers


class DocumentLabels(Specification):
    titles: dict[str, str]
    edition_notes: dict[str, str]
    parameters: dict[str, dict[str, str]]
####


@lru_cache(maxsize=1)
def document_labels() -> DocumentLabels:
    return DocumentLabels.model_validate(supplemental("document_labels"))
####


class Citation(Specification):
    title: str | None = None
    clarification: str | None = None
    source: ProfileSource
    supports: tuple[str, ...]
    history: str
    capture: str | None
    timestamp: str | None
    inspection: Inspection | None
    public_check: PublicCheck | None
####


def citations(row: ProfileOffering, checks: dict[str, Inspection],
              public: dict[str, PublicCheck], index: Catalog = catalog) -> list[Citation]:
    result = []
    for source, uses in claims(row, index):
        url = str(source.url)
        capture = str(source.snapshot_url) if source.snapshot_url else None
        timestamp = source.snapshot_time
        inspection = checks.get(capture) if capture else None
        labels = document_labels()
        result.append(Citation(
            title=labels.titles.get(url),
            clarification=labels.edition_notes.get(inspection.edition) if inspection and inspection.warning else None,
            source=source, supports=uses, history=source.wayback_history,
            capture=capture, timestamp=timestamp.strftime("%Y-%m-%d %H:%M:%S UTC") if timestamp else None,
            inspection=inspection, public_check=public.get(url),
        ))
    ####
    return result
####


def qualification(path: Path, row: ProfileOffering, profile: LoadedProfile) -> Run | None:
    """Ignore old or unrelated runs, including a different parameter draw."""
    if not path.is_file():
        return None
    ####
    try:
        run = Run.model_validate_json(path.read_bytes())
    except ValidationError:
        return None
    ####
    if (run.device, run.profile, run.period_s, run.config) != (
            row.device, row.profile, profile.sample_period_s, profile.config):
        return None
    ####
    return run
####


class Preview(Specification):
    samples: int
    seed: int
    segment: int
    duration_s: float
####


def compress(content: bytes) -> str:
    return base64.b64encode(gzip.compress(content, compresslevel=2, mtime=0)).decode("ascii")
####


class DrawSummary(Specification):
    count: int
    mean: float
    half_width: float
####


FEATURED_DEVICES = ("ADIS16470", "ADIS16475-1", "ADIS16477-3")


class Entry(Specification):
    horizon: dict
    draws: dict[str, DrawSummary]
    parameters: dict[str, Parameter]
    published: PublishedPerformance | None
    curves: Preview | None
    channels: dict[str, Channel]
    preview_signature: str
    preview_x: list[float]
    preview_y: list[float]
    native_x: list[float]
    native_y: list[float]
    median_x: list[float]
    median_y: list[float]
    chart_index: int
    chart_blob: str
    covariance: dict[str, list[list[float]]]
    identity: DeviceIdentity
    offering: ProfileOffering
    document: ProfileDocument
    seed: int | None
    citations: list[Citation]
    run: Run | None
####


@lru_cache(maxsize=1)
def long_duration_studies() -> dict:
    path = Path("artifacts/long-profiles/report.json")
    if not path.is_file():
        return {}
    ####
    data = json.loads(path.read_bytes())
    research = Path(__file__).resolve().parents[1] / "research/allan"
    for source in (research / "long_profiles.py", research / "reviewed/growth.json", (Path(__file__).parent / "qualification/horizon.py")):
        if data.get("versions", {}).get(source.name) != hashlib.sha256(source.read_bytes()).hexdigest():
            warnings.warn(
                f"Skipping stale experimental fit overlays after a change to {source.name}. "
                "Run python -m research.allan.long_profiles and rebuild the catalog.",
                stacklevel=2,
            )
            return {}
        ####
    ####
    return data["results"]
####


def horizon_report(row: ProfileOffering, profile: LoadedProfile, directory: Path = Path("artifacts/horizon")) -> dict | None:
    path = directory / f"{row.device}-{row.profile}.json"
    if not path.is_file():
        return None
    ####
    doc = json.loads(path.read_bytes())
    seed = crc32((row.device + "/" + row.profile).encode())
    version = hashlib.sha256((Path(__file__).parent / "qualification/horizon.py").read_bytes()).hexdigest()
    if (doc.get("device"), doc.get("profile"), doc.get("version")) != (row.device, row.profile, version):
        return None
    ####
    if doc.get("source_revision") != profile.metadata.revision or doc.get("noise_basis") != row.noise_evidence.value:
        return None
    ####
    if doc["native"]["config_key"] != fingerprint(profile.config, profile.sample_period_s, seed):
        return None
    ####
    if row.profile == "nominal" and row.device in long_duration_studies():
        alternative = long_duration_studies()[row.device]
        if alternative["document"]:
            candidate = ProfileDocument.model_validate(alternative["document"])
            cfg = candidate.config
            key = fingerprint(cfg, candidate.sample_period_s, crc32((row.device + "/long-fit-v1").encode()))
            if alternative["native"]["config_key"] != key:
                warnings.warn(
                    f"Skipping the mismatched {row.device} fit overlay. "
                    "Run python -m research.allan.long_profiles and rebuild the catalog.",
                    stacklevel=2,
                )
                return doc
            ####
            screening = {}
            for sensor in ("gyro", "accel"):
                check = resolve_for_horizon(row.device, "long-fit-v1", sensor=sensor, averaging_s=7200, mode="research")
                if check.profile.config != cfg:
                    raise ValueError("Regenerate the packaged Allan qualification index")
                ####
                screening[sensor] = check.issues
            ####
            alternative = dict(alternative, two_hour_issues=screening)
        ####
        doc["long_fit"] = alternative
    ####
    return doc
####


def panel_review(row:ProfileOffering, index: Catalog=catalog, *, fitted: ProfileDocument | None = None) -> list[dict]:
    """Do not collapse different recordings to a single synthetic XYZ curve."""
    panels=[]
    for source in repeated_studies(row.device,row.profile,index=index):
        if fitted:
            source = replace(source, traces={
                name: replace(trace, predicted_si=allan_prediction(fitted, source.sensor, source.axis, trace.tau_s))
                for name, trace in source.traces.items()
            })
        ####
        readings=[trace.tau_s for trace in source.traces.values()]
        label=source.axis+" axis"
        if source.axis=="unspecified":
            ids=list(source.traces)
            label=ids[0]+"–"+ids[-1] if ids[0].startswith("IMU") else "Unnamed axes"
        ####
        points = None
        if len(source.traces) == 1 and source.axis in source.traces and source.axis != "unspecified":
            # A separate, named trace is still evidence when no primary curve
            # exists. Do not turn many recordings into a synthetic average.
            trace = source.traces[source.axis]
            y = np.asarray(trace.observed_si) * (180 / np.pi if source.sensor == "gyro" else 1.)
            points = dict(tau_s=trace.tau_s, deviation=y.tolist(), variance=np.square(y).tolist(),
                          gap_indices=trace.gap_indices())
        ####
        panels.append(dict(
            label=label,title=source.title,url=source.url,condition=source.condition,source_sha256=source.source_sha256,
            sample_hz=source.sample_hz,record_s=source.record_s,group=source.group,points=points,
            sensor=source.sensor,axis=source.axis,printed_statistic=source.printed_statistic,
            extent_s=(min(t[0] for t in readings),max(t[-1] for t in readings)),
            cases={str(t):asdict(source.at(t)) for t in REVIEW_TIMES}))
    ####
    return panels
####


def figure_review(row: ProfileOffering, index: Catalog = catalog, *, usage: ProfileScope | None = None,
                  fitted: ProfileDocument | None = None) -> dict:
    """Keep source axes and original abscissas separate from simulated windows."""
    result = {}
    options = {} if fitted else {
        "comparison": run_scenario(row.device, row.profile, index=index),
        "stress": stress_case(row.device, row.profile, index=index),
        "short": short_noise_case(row.device, index=index) if row.profile == "nominal" else None,
    }
    for sensor in ("gyro", "accel"):
        source = figure_comparison(row.device, row.profile, sensor="gyro" if sensor == "gyro" else "accel", index=index)
        if not source:
            continue
        ####
        if fitted:
            source = replace(source, axes={
                name: replace(trace, predicted_si=allan_prediction(fitted, sensor, name, trace.tau_s))
                for name, trace in source.axes.items()
            })
        ####
        usage = usage or profile_scope(row.device, row.profile, index=index)
        record_s = horizon_evidence(row.device, row.profile, index=index).source_record_s
        channel = usage.gyro if sensor == "gyro" else usage.accel
        traces = {}
        for axis, trace in source.axes.items():
            limits = trace.additive_limits(channel.white_input_si(axis))
            # Convert the printed ordinate once, avoiding a round trip through SI.
            factor = {"°/h": 1 / 3600, "deg/s": 1., "rad/s": 180 / np.pi,
                      "µg": 9.80665e-6, "µm/s²": 1e-6, "m/s/h": 1 / 3600, "m/s²": 1.,"(°/s)²":1.,"(m/s²)²":1.}[trace.printed_unit]
            printed=np.asarray(trace.printed_values)
            value = (np.sqrt(printed) if trace.printed_statistic=="variance" else printed)*factor
            # Compare deviations in SI before display-unit scaling or the optional variance toggle.
            observed = np.asarray(trace.observed_si)
            prediction = np.asarray(trace.predicted_si)
            agreement = None
            if prediction.size and np.all(prediction > 0):
                agreement = scores(np.asarray(trace.tau_s), prediction / observed)
                agreement["configured_deviation"] = (prediction * (180 / np.pi if sensor == "gyro" else 1.)).tolist()
                # Preserve every coordinate for reproduction. Only summarize
                # points that also pass the model guide's source checks.
                agreement["usable_indices"] = [
                    i for i, t in enumerate(trace.tau_s)
                    if not source.provisional and trace.at(t).usable_for_record(record_s)
                ]
            ####
            traces[axis] = dict(
                agreement=agreement,
                additive_limits={**asdict(limits), "conflict": limits.conflict},
                alternatives={role: option_readings(trace, sensor, axis, case, REVIEW_TIMES)
                              for role, case in options.items() if case is not None},
                tau_s=trace.tau_s, deviation=value.tolist(), variance=(printed if trace.printed_statistic=="variance" else np.square(value)).tolist(),
                printed_statistic=trace.printed_statistic, printed_unit=trace.printed_unit,
                matching_brackets_s=trace.matching_brackets(), gap_indices=trace.gap_indices(), supplemental_s=trace.supplemental_s,
                reading_allowance_decades=trace.reading_allowance_decades,
                edge_position_decades=trace.edge_position_decades, edge_height_decades=trace.edge_height_decades,
                source_limits95=(np.asarray(trace.source_interval_si)*(180 / np.pi if sensor=="gyro" else 1)).tolist(),
            )
        ####
        cases = {
            str(t): {a: asdict(item) for a, item in source.at(t).items()}
            for t in REVIEW_TIMES
        }
        result[sensor] = dict(
            coordinate_check=source.coordinate_check,
            title=source.title, url=source.url, source_sha256=source.source_sha256, condition=source.condition,
            shared_devices=source.shared_devices, provisional=source.provisional, supplemental_s=source.supplemental_s,
            unit="°/s" if sensor == "gyro" else "m/s²", traces=traces, cases=cases,
        )
    ####
    return result
####


class _FitCurve(TypedDict):
    """Paired source coordinates in seconds and modeled ordinates in display units."""

    tau: tuple[float, ...]
    deviation: list[float]
    variance: list[float]
####


def _fit_curves(row: ProfileOffering, study: FitStudy, *, board: bool) -> dict[str, _FitCurve]:
    """Map channel and axis labels to predictions at actual readings inside each fit interval."""
    doc = study.document
    if doc is None or not study.passed:
        raise ValueError("Missing screened comparison")
    ####
    if board and ("board_study" not in doc.metadata.tags or doc.sample_period_s != .01):
        raise ValueError("Expected an inactive 100 Hz study")
    ####
    curves: dict[str, _FitCurve] = {}
    for sensor, panel in study.panels.items():
        source = figure_comparison(row.device, row.profile, sensor="gyro" if sensor == "gyro" else "accel")
        if (not source or panel.sha256 != source.source_sha256
                or source.provisional or source.axes.keys() != panel.axes.keys()):
            raise ValueError("Figure evidence changed")
        ####
        for axis, result in panel.axes.items():
            _, hi = study.interval(sensor, axis)
            times = study.reading_times(sensor, axis, source.axes[axis].tau_s)
            if board and (not panel.record_s or hi > panel.record_s / 10 or result.failures):
                raise ValueError("Incomplete board comparison")
            ####
            values = np.asarray(allan_prediction(doc, sensor, axis, times)) * (180/np.pi if sensor == "gyro" else 1)
            curves[sensor.title()+" "+axis] = _FitCurve(
                tau=times, deviation=values.tolist(), variance=np.square(values).tolist()
            )
        ####
    ####
    return curves
####


class _Trial(TypedDict, total=False):
    long_diagnostic: JsonValue
    board_trial: dict[str, JsonValue]
    board_curves: dict[str, _FitCurve]
    sparse_fit: dict[str, JsonValue]
    sparse_curves: dict[str, _FitCurve]
    family_checks: dict[str, dict[str, "_FamilyCheck"]]
####


class _FamilyCheck(TypedDict):
    url: str
    scores: dict[str, dict[str, dict[str, JsonValue]]]
    last: dict[str, float]
####


def _board_trial(row: ProfileOffering, fits: FitLibrary) -> _Trial:
    """Publish the longer-window diagnostics and an eligible board-only comparison."""
    review = fits.windows[row.device]
    evidence = _Trial(long_diagnostic=fits.export(row.device, review)["panels"])
    trial = review.peak_trial
    if trial and trial.passed and trial.document:
        evidence["board_trial"] = fits.export(row.device, trial)
        evidence["board_curves"] = _fit_curves(row, trial, board=True)
    ####
    return evidence
####


def _sparse_review(row: ProfileOffering, fits: FitLibrary) -> _Trial:
    """Keep unidentified family grades separate from a figure fitted to an exact model."""
    evidence = _Trial()
    pulse = fits.sparse.pulse.get(row.device)
    if pulse and pulse.passed:
        evidence["sparse_fit"] = fits.export(row.device, pulse)
        evidence["sparse_curves"] = _fit_curves(row, pulse, board=False)
    ####
    for label, study in fits.sparse.honeywell.items():
        if row.device in study.panels["gyro"].grade_comparison:
            evidence.setdefault("family_checks", {})[label] = {
                sensor: _FamilyCheck(
                    url=panel.url,
                    scores={
                        name: {axis: score.model_dump(mode="json") for axis, score in group.items()}
                        for name, group in panel.grade_comparison[row.device].items()
                    },
                    last={axis: trace.interval_s[-1] for axis, trace in panel.axes.items()},
                )
                for sensor, panel in study.panels.items()
            }
        ####
    ####
    return evidence
####


class _RepeatedTrace(TypedDict):
    tau: tuple[float, ...]
    values: list[list[float]]
    title: str
    url: str
    sha256: str
    condition: str
####


class _StressCurve(TypedDict):
    tau: list[float]
    values: list[dict[str, list[float]]]
    minima_s: dict[str, list[float]]
    estimates: dict[str, list[list[float]]]
    times: list[float]
    runs: int
    windows: int
    readings: NotRequired[dict[str, _RepeatedTrace]]
####


class _StressFigure(TypedDict, total=False):
    stress_case: dict[str, JsonValue]
    stress_curve: _StressCurve
####


def _stress_figure(row: ProfileOffering, index: Catalog, review: Sensitivity) -> _StressFigure:
    """Provide one scenario and chart series keyed by sensor and axis, independent of earlier fit screens."""
    case = stress_case(row.device, row.profile, index=index)
    if not case:
        return {}
    ####
    doc = case.document
    alt = doc.config
    dev, var = predictions(alt, doc.sample_period_s, window_s=(doc.sample_period_s, 86400.))
    data = review.simulation[f"{row.device}/{row.profile}"]
    if data.period_s != doc.sample_period_s:
        raise ValueError("Stress simulation period differs from the selected document")
    ####
    sim = {}
    for estimates, label, factor in ((data.gyro, "Gyro", 180/np.pi), (data.accel, "Accel", 1.)):
        samples = np.array([w.simulated_allan_si for w in estimates]).T * factor
        for axis, values in zip("XYZ", samples, strict=True):
            sim[label+" "+axis] = [values.tolist(), np.square(values).tolist()]
        ####
    ####
    curve = _StressCurve(tau=dev.tau, values=[dev.values, var.values], minima_s=dev.minima(),
                 estimates=sim, times=[w.seconds for w in data.gyro],
                 runs=review.methods.runs, windows=review.methods.windows)
    if row.device in ("iphone_4", "bmi085"):
        readings = {}
        for source in repeated_studies(row.device, row.profile, index=index):
            for axis, trace in source.traces.items():
                gyro = source.sensor == "gyro"
                values = np.asarray(trace.observed_si) * (180/np.pi if gyro else 1.)
                readings[("Gyro " if gyro else "Accel ")+axis] = _RepeatedTrace(
                    tau=trace.tau_s, values=[values.tolist(), np.square(values).tolist()],
                    title=source.title, url=source.url, sha256=source.source_sha256, condition=source.condition,
                )
            ####
        ####
        curve["readings"] = readings
    ####
    return _StressFigure(stress_case=case.model_dump(mode="json"), stress_curve=curve)
####


def entries(output: Path = OUTPUT, *, index: Catalog = catalog, samples: int = 0, dataset_dir: Path | None = None) -> list[Entry]:
    return _entries(output, index, samples, dataset_dir, ingestion.review())
####


def _entries(output: Path, index: Catalog, samples: int, dataset_dir: Path | None, reviewed: ingestion.Review,
             figure_runs: int = 0, *, recommendations: bool = False) -> list[Entry]:
    validate_catalog(index, website=True)
    checks, public = registers()
    axis_reviews = review_file("axis_fits.json")
    reviews = library()
    sources = reviews.manufacturer | {k: v for k, v in reviews.windows.items() if v.document}
    stress_review = Sensitivity.model_validate(review_file("verification.json")["sensitivity"])
    if dataset_dir:
        dataset_dir.mkdir(parents=True, exist_ok=True)
    ####
    result = []
    selections = []
    for original in index.configured_offerings():
        fit = recommendation(original.device, index=index, fits=reviews) if (
            recommendations and original.profile == "nominal" and original.device in sources
        ) else None
        selections.append((original, None))
        if fit:
            selections.append((original, fit))
        ####
    ####
    for original, chosen in selections:
        row = chosen.offering if chosen else original
        device = index[row.device]
        builtin = row.device in catalog and device == catalog[row.device]
        seed = reviewed.profiles[row.device, original.profile].draw_seed if builtin else (117 if row.requires_seed else None)
        profile = chosen.profile if chosen else device.resolve(row.profile, seed=seed)
        config = profile.config
        document = ProfileDocument(
            model_name=profile.model_name, sample_period_s=profile.sample_period_s, metadata=profile.metadata,
            accelerometer=config.accelerometer, gyroscope=config.gyroscope,
        )
        estimate = device.estimates.get(row.profile, device.estimates["nominal"])
        published = estimate.published or device.published
        curves = simulate(profile, crc32(row.device.encode()), samples) if samples else None
        envelope = None
        if not chosen and estimate.controls and {"optimistic", "pessimistic"} <= set(device.profiles):
            envelope = (device.resolve("optimistic").config, device.resolve("pessimistic").config)
        ####
        dataset = chart_data(profile, curves, published, device=row.device, name=row.profile, device_seed=seed,
                             evidence=row.noise_evidence.value, proxy=estimate.range_evidence.value=="proxy", envelope=envelope)
        preview = Preview(samples=samples, seed=curves.seed, segment=curves.segment,
                          duration_s=samples*profile.sample_period_s) if curves else None
        allan = dataset.figures[0]
        prediction = allan.prediction
        # Compare every active analytical contribution, including the flicker bank.
        # The browser also checks the complete tau grid and total before grouping.
        components = prediction.components.get("Gyro X", {}) if prediction else {}
        signature = hashlib.sha256(json.dumps(components, sort_keys=True, allow_nan=False).encode()).hexdigest()
        runs = dataset.multiscale
        parameters = device.describe(original.profile)
        if chosen:
            parameters = chosen.parameters(parameters)
        ####
        draws: dict[str, DrawSummary] = {}
        if row.requires_seed and estimate.controls:
            # describe() exposes distribution modes. Show the actual exported draw.
            controls = estimate.controls
            if samples:
                population = np.array([controls.display_values(estimate.characterization.sample(i)) for i in range(256)])
                for name, column in zip(controls.sliders(), population.T, strict=True):
                    draws[name] = DrawSummary(count=len(column), mean=float(column.mean()),
                                              half_width=float(1.96 * column.std(ddof=1) / np.sqrt(len(column))))
                ####
            ####
            values = dict(zip(controls.sliders(), controls.display_values(config), strict=True))
            values["arw"] = degrees(60 * config.gyroscope.white_noise_density)
            values["vrw"] = 60 * config.accelerometer.white_noise_density
            for name, value in values.items():
                parameters[name] = replace(parameters[name], default=value)
            ####
        ####
        covariance = {sensor: np.asarray(axis.noise_covariance if axis.noise_covariance is not None
                                         else np.eye(3)*axis.white_noise_density**2).tolist()
                      for sensor, axis in (("accelerometer", config.accelerometer), ("gyroscope", config.gyroscope))}
        report = horizon_report(row, profile)
        scope = horizon_evidence(row.device, original.profile, index=index)
        if chosen:
            scope = replace(scope, basis="figure fit", note=chosen.scope.restriction, physical_run_limit_s=None,
                            screened_intervals_s={}, alternative_intervals_s={}, primary_fit_intervals_s={},
                            coordinate_fit_intervals_s={})
        ####
        evidence = asdict(scope)
        evidence["source_whole_windows"] = {str(t): scope.whole_windows(t) for t in REVIEW_TIMES}
        usage = chosen.scope if chosen else profile_scope(row.device, row.profile, seed=seed, index=index)
        evidence["usage"] = asdict(usage)
        if chosen:
            evidence["recommendation"] = reviews.export(row.device, chosen.review)
        elif builtin:
            evidence["ingestion"] = reviewed.describe(row.device, row.profile)
        ####
        if row.profile == "nominal" and row.device in axis_reviews and device == catalog[row.device]:
            review = axis_reviews[row.device]
            evidence["axis_review"] = review
            for sensor, panel in review["panels"].items():
                if "simulation" in panel:
                    simulation = panel["simulation"]
                    factor = 180 / np.pi if sensor == "gyro" else 1.
                    rms = np.array([w["rms_si"] for w in simulation["estimates"]]).T * factor
                    simulation["values"] = [rms.tolist(), np.square(rms).tolist()]
                ####
            ####
        ####
        short = short_noise_case(row.device, index=index) if row.profile == "nominal" else None
        if short:
            evidence["short_case"] = short.model_dump(mode="json")
            curves_by_axis = {}
            for sensor, axis_cfg, factor in (("Gyro", short.document.gyroscope, 180 / np.pi),
                                             ("Accel", short.document.accelerometer, 1.)):
                for j, axis in enumerate("XYZ"):
                    times = short.readings_s[sensor.lower() + " " + axis]
                    variance_y = np.asarray(axis_cfg.noise_covariance)[j, j] * factor**2 / np.asarray(times)
                    curves_by_axis[sensor + " " + axis] = dict(tau=times, deviation=np.sqrt(variance_y).tolist(),
                                                              variance=variance_y.tolist())
                ####
            ####
            evidence["short_curves"] = curves_by_axis
        ####
        # The original sensitivity studies remain separate opt-in comparisons.
        # Never add their coefficients to the selected configuration.
        evidence.update(_stress_figure(original, index, stress_review))
        choices = run_options(original.device, original.profile, index=index)
        scenario = None if chosen else choices.run_scenario
        if scenario:
            evidence["scenario"] = scenario.model_dump(mode="json")
            if scenario.kind == "reported" and scenario.basis_profile:
                study = profile_scope(row.device, scenario.basis_profile, index=index)
                evidence["study_walk"] = {
                    sensor: [asdict(c) for c in ch.walk_crossings]
                    for sensor, ch in (("gyro", study.gyro), ("accel", study.accel))
                }
            ####
            if scenario.kind in ("grade", "family", "component", "reported", "axis_fit", "stress", "replay", "window_fit"):
                doc = scenario.document
                alt = doc.config
                deviation, variance = predictions(alt, doc.sample_period_s, window_s=scenario.allan_window_s)
                evidence["proxy_curve"] = dict(tau=deviation.tau, values=[deviation.values, variance.values],
                                                minima_s=deviation.minima())
            ####
        ####
        growth = choices.growth_case
        if growth:
            evidence["growth_case"] = growth.model_dump(mode="json")
            dt = growth.document.sample_period_s
            dev, var = predictions(growth.config, dt, window_s=(dt, 86400.))
            evidence["growth_curve"] = dict(tau=dev.tau, values=[dev.values, var.values], minima_s=dev.minima())
        ####
        walk = choices.walk_case
        if walk:
            parent = choices.stress_case or choices.run_scenario
            assert parent is not None
            evidence["walk_axes"] = {
                sensor: [a for a, active in zip("XYZ", walk_axes(axis), strict=True) if not active]
                for sensor, axis in (("gyro", parent.document.gyroscope), ("accel", parent.document.accelerometer))
            }
            evidence["walk_case"] = walk.model_dump(mode="json")
            dt = walk.document.sample_period_s
            dev, var = predictions(walk.config, dt, window_s=(dt, 86400.))
            evidence["walk_curve"] = dict(tau=dev.tau, values=[dev.values, var.values], minima_s=dev.minima())
        ####
        alternatives = {role: case for role, case in (
            ("walk_case", walk),
            ("growth_case", growth),
            ("scenario", scenario), ("stress_case", choices.stress_case)
        ) if case is not None}
        channels = {"gyro": config.gyroscope, "accel": config.accelerometer}
        windows = {
            key: review_windows(axis, document.sample_period_s)
            for key, axis in channels.items()
        }
        evidence["accumulation"] = projections(document, alternatives, windows)
        if windows["gyro"]:
            evidence["interval_review"] = {
                key: interval_review(axis, document.sample_period_s, windows[key],
                                     hardware=device.identity.kind == DeviceKind.HARDWARE)
                for key, axis in channels.items()
            }
        ####
        evidence["process_evidence"] = {
            key: terms(axis, key, parameters, row.noise_evidence.value)
            for key, axis in channels.items()
        }
        if chosen:
            for labels in evidence["process_evidence"].values():
                for key in ("gauss_markov", "rate_random_walk", "flicker", "correlation_s"):
                    if not labels[key].startswith("disabled"):
                        labels[key] = "fitted"
                    ####
                ####
            ####
        ####
        evidence["parameter_basis"] = {
            sensor: {k: parameter_basis(k, value, evidence["usage"]["noise_input"]) for k, value in labels.items()}
            for sensor, labels in evidence["process_evidence"].items()
        }
        evidence["white_below_minimum_s"] = {
            "gyro": usage.gyro.white_below_minimum_s(),
            "accel": usage.accel.white_below_minimum_s(),
        }
        fitted_doc = document if chosen else None
        evidence["comparison"] = figure_review(original, index, usage=usage, fitted=fitted_doc)
        if builtin and row.profile in ("nominal", "band_density"):
            evidence.update(_sparse_review(row, reviews))
        ####
        if builtin and row.profile in ("nominal", "band_density") and row.device in sources:
            source = sources[row.device]
            trial = reviews.windows[row.device].peak_trial if row.device in reviews.windows else None
            if not source.passed and trial and trial.passed:
                evidence["earlier_path_failure"] = reviews.export(row.device, source)["panels"]
                source = trial
            ####
            for sensor, panel in source.panels.items():
                figure = figure_comparison(
                    original.device, original.profile, sensor="gyro" if sensor == "gyro" else "accel", index=index
                )
                if figure is None or panel.sha256 != figure.source_sha256:
                    raise ValueError(f"Path comparison source changed for {row.device}")
                ####
            ####
            evidence["path_fit"] = reviews.export(row.device, source)
            if source.passed and source.document:
                fitted = source.document
                alt = fitted.config
                curves = {}
                for sensor, limits in source.common_intervals().items():
                    dev, var = predictions(alt, fitted.sample_period_s, window_s=limits)
                    prefix = "Gyro" if sensor == "gyro" else "Accel"
                    curves[sensor] = dict(tau=dev.tau, values=[
                        {k: v for k, v in series.items() if k.startswith(prefix)} for series in (dev.values, var.values)
                    ])
                ####
                evidence["path_curve"] = curves
            ####
        ####
        if builtin and row.profile == "nominal" and row.device in ("icm_20948", "bmi088"):
            evidence.update(_board_trial(row, reviews))
        ####
        board = None
        if builtin and row.device == "icm_20948" and row.profile == "nominal":
            board = evidence["board_fit"] = review_file("board_fit.json")
        ####
        if evidence["comparison"] and (board or figure_runs):
            replay_runs = figure_runs or (256 if samples else 0)
            evidence["replay"] = reconcile(evidence["comparison"], config, document.sample_period_s,
                                           row.device + "/" + row.profile, replay_runs, board)
        ####
        evidence["repeats"] = panel_review(original, index, fitted=fitted_doc)
        # Show discrete checks only. Neither an interpolated interval nor a run guarantee follows.
        evidence["close_xyz_s"] = []
        if device.identity.kind == DeviceKind.HARDWARE and builtin and not chosen:
            guide = model_guide(row.device, row.profile, index=index)
            evidence["guide"] = asdict(guide_summary(reviewed.profiles[row.device, row.profile], guide))
            coverage = guide.coverage
            evidence["coverage"] = asdict(coverage)
            evidence["close_xyz_s"] = list(coverage.close_xyz_s)
        ####
        evidence["native_s"] = report["native"]["duration_s"] if report else (preview.duration_s if preview else None)
        evidence["numerical_tau_s"] = [w["tau_s"] for w in report["windows"]["gyro"]] if report else []
        if report:
            dataset = dataset.model_copy(update={"horizon_report": report})
        ####
        blob = compress(dataset.model_dump_json().encode())
        if dataset_dir:
            # Classic local scripts work on file:// without cross-origin fetch permissions.
            chunk = dataset_dir / f"{len(result)}.js"
            chunk.write_text(f'document.currentScript.dataset.payload="{blob}";', encoding="ascii")
            blob = ""
        ####
        result.append(Entry(horizon=evidence, covariance=covariance, draws=draws, parameters=parameters, published=published, curves=preview,
                            channels=dataset.channels, preview_signature=signature,
                            preview_x=prediction.tau if prediction else [],
                            native_x=allan.x if curves else [],
                            native_y=allan.traces[0].values["Gyro X"] if curves else [],
                            median_x=runs.tau if runs else [],
                            median_y=runs.deviation["Gyro X"][1] if runs and "Gyro X" in runs.deviation else [],
                            preview_y=prediction.values.get("Gyro X", []) if prediction else [],
                            chart_index=len(result), chart_blob=blob,
                            identity=device.identity, offering=row, document=document, seed=seed,
                            citations=citations(original, checks, public, index),
                            run=qualification(output / f"{row.device}-{row.profile}.json", row, profile)))
    ####
    return result
####


class ResearchLinks(Specification):
    """Bindings to reviewed local assets. Never infer applicability from a model prefix."""

    assembly_part: str | None = None
    protocol: str | None = None
    resolution_sheet: bool = False
    trace_keys: tuple[str, ...] = ()
    power_cycles: bool = False
    photo_edition: str | None = None
    coefficient_study: str | None = None
    converted_fields: tuple[str, ...] = ()
####


@lru_cache(maxsize=1)
def research_links() -> dict[str, ResearchLinks]:
    """Only reviewed identities can display a built-in study, assembly or photograph."""
    links = {name: ResearchLinks.model_validate(binding) for name, binding in supplemental("research_links").items()}
    parts = {a.part for a in ASSEMBLIES}
    for name, binding in links.items():
        device = catalog[name]
        part = binding.assembly_part
        if part and (part not in parts or not any(p.issuer == "Caterpillar" and p.number == part
                                                 for p in device.identity.part_numbers)):
            raise ValueError(f"{name}: assembly does not match the catalog identity")
        ####
    ####
    return links
####


class DeviceRecord(Specification):
    research_links: ResearchLinks
    presentation: DevicePresentation
    external: bool = False
    identity: DeviceIdentity
    profiles: tuple[Entry, ...]
    controls: dict[str, ScenarioParameter]
    seeds_si: tuple[tuple[float, ...], ...]
    seed_metrics: tuple[ScenarioMetrics, ...]
####


def device_records(rows: list[Entry], index: Catalog = catalog) -> list[DeviceRecord]:
    grouped: dict[str, list[Entry]] = {}
    for row in rows:
        grouped.setdefault(row.identity.name, []).append(row)
    ####
    records = []
    for name, profiles in grouped.items():
        device = index[name]
        base = device.estimates["nominal"]
        controls = base.controls
        seeds = ()
        metrics = []
        if controls and any(p.offering.requires_seed for p in profiles):
            bindings = [s.field.value.split(".") for s in controls.sliders().values()]

            def sample_si(seed: int) -> tuple[float, ...]:
                config = base.characterization.sample(seed)
                metrics.append(scenario_metrics(config, profiles[0].document.sample_period_s))
                return tuple(getattr(config.gyroscope if axis == "gyroscope" else config.accelerometer, field)
                             for axis, field in bindings)
            ####
            seeds = tuple(sample_si(seed) for seed in range(64))
        ####
        records.append(DeviceRecord(presentation=device.presentation, research_links=research_links().get(name, ResearchLinks()),
                                    external=name not in catalog, identity=device.identity, profiles=tuple(profiles), seed_metrics=tuple(metrics),
                                    controls=controls.sliders() if controls else {}, seeds_si=seeds))
    ####
    return records
####


def pack_device(device: DeviceRecord) -> dict[str, JsonValue]:
    """Store shared identity and common axis settings once per device."""
    data = device.model_dump(mode="json", exclude={"profiles": {"__all__": {"identity", "chart_blob"}}})
    profiles = data["profiles"]
    base = next(p for p in profiles if p["offering"]["profile"] == "nominal")
    for profile in profiles:
        if profile is base:
            continue
        ####
        for axis in ("accelerometer", "gyroscope"):
            fields = profile["document"][axis]
            shared = base["document"][axis]
            # Optional defaults are omitted by AxisConfig. Explicitly reset inherited fields.
            for key in shared.keys() - fields.keys():
                fields[key] = AxisConfig.model_fields[key].default
            ####
            profile["document"][axis] = {k: v for k, v in fields.items() if k not in shared or v != shared[k]}
        ####
    ####
    for profile in profiles:
        if profile["horizon"].get("recommendation"):
            profiles.remove(profile)
            data["recommended"] = profile
            break
        ####
    ####
    return data
####


def supplemental(name: str) -> dict:
    return json.loads(Path(__file__).with_name("imu_profiles").joinpath(name + ".json").read_text(encoding="utf-8"))
####


def simulation_downloads(rows: list[Entry], reviewed: ingestion.Review) -> dict:
    """Store each source once. External plugins do not inherit the review of a built-in model."""
    links = archives.inventory(reviewed)
    sources = {item.key: item.record() for item in links.ordered()}
    models = {}
    for row in rows:
        if not row.horizon.get("ingestion"):
            continue
        ####
        record = reviewed.profiles[row.offering.device, row.offering.profile]
        pair = model_pair(record, links)
        pair["sources"] = [
            {k: source[k] for k in ("source_key", "roles", "references")} for source in pair["sources"]
        ]
        models[row.chart_index] = pair
    ####
    return dict(
        sources=sources,
        models=models,
        register=links.csv().decode(),
        needed=links.csv(pending=True).decode(),
    )
####


def research_notes(register: Register | None = None) -> dict:
    """Only exact hardware matches enter the supplemental reading list."""
    data = (register or read_register("evidence.register")).presentation(catalog_ids=True)
    return dict(date=data["as_of"], devices=data["devices"], sources=data["sources"], labels=document_labels().parameters)
####


def family_photos(directory: Path) -> dict[str, str]:
    """Map reviewed brochure editions to base64 JPEGs from the optional local cache."""
    edition = "N61-2474-000-001 Jun 2021"
    digest = next(record["sha256"] for record in supplemental("pdf_editions").values() if record["edition"] == edition)
    path = directory / f"{digest}.pdf"
    if not path.is_file():
        return {}
    ####
    pdf = path.read_bytes()
    if hashlib.sha256(pdf).hexdigest() != digest:
        return {}
    ####
    # Honeywell HG5700, p. 1, object 347. The original DCT stream is already a
    # JPEG. Offsets apply only to this byte-identical edition of the brochure.
    image = pdf[96832:180951]
    if hashlib.sha256(image).hexdigest() != "180be2bc4a5d80f480d16a1970b0c61651de3e1026cd642834b54efccd9cc6eb":
        raise ValueError("Unexpected HG5700 photograph in verified brochure")
    ####
    return {edition: base64.b64encode(image).decode("ascii")}
####


def local_pdfs(directory: Path) -> list[str]:
    checks, _ = registers()
    verified = []
    digests = {inspection.sha256 for inspection in checks.values() if inspection.format == "pdf"}
    digests.update(entry["sha256"] for entry in supplemental("pdf_editions").values())
    runs_path = Path(__file__).resolve().parents[1] / "research/evidence/data/hg1930_runs.json"
    digests.add(json.loads(runs_path.read_text(encoding="utf-8"))["sha256"])
    for digest in sorted(digests):
        path = directory / f"{digest}.pdf"
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            verified.append(digest)
        ####
    ####
    return verified
####


def figure_studies() -> dict:
    """Convert independent research overlays to chart units without changing the profile."""
    path = Path(__file__).resolve().parents[1] / "research/allan/reviewed/fits.json"
    source = path.read_text(encoding="utf-8").encode()
    studies = json.loads(source)
    growth = json.loads(path.with_name("growth.json").read_bytes())
    if growth["fits_sha256"] != hashlib.sha256(source).hexdigest():
        raise ValueError("Regenerate the long-term study with python -m research.allan.models.growth")
    ####
    for name, study in studies.items():
        profile = catalog[name].resolve()
        if study.pop("baseline") != profile.config.model_dump(mode="json") or study["sample_period_s"] != profile.sample_period_s:
            raise ValueError(f"Regenerate figure fits for {name} before publishing")
        ####
        if study["document"]:
            ProfileDocument.model_validate(study["document"])
        ####
        experiment = growth["studies"][name]
        study["growth"] = experiment
        for sensor, fit in study["fits"].items():
            figure = fit["figure"]
            factor = {"°/h": 1 / 3600, "µg": 9.80665e-6, "µm/s²": 1e-6}[figure["unit"]]
            fit["overlays"] = {}
            for label, values in (("Digitized figure", figure["values"]), ("Experimental fit", fit["analytical"]), ("Fit simulation median", fit["median"])):
                fit["overlays"][label] = {
                    axis: [(np.asarray(series) * factor).tolist(), np.square(np.asarray(series) * factor).tolist()]
                    for axis, series in values.items()
                }
            ####
            trial = experiment["fits"][sensor]
            if trial["tau_s"] != figure["tau_s"] or trial["source_sha256"] != figure["sha256"]:
                raise ValueError(f"Long-term figure mismatch for {name} {sensor}")
            ####
            fit["growth_curves"] = {}
            for label, values in (
                ("Flicker + walk", trial["candidate"]),
                ("Walk fit median", [q[1] for q in trial["simulation_quantiles"]]),
                ("Flicker + GM drift", trial["stationary_alternative"]),
                ("Fit · white", trial["candidate_terms"]["W"]),
                ("Fit · flicker", trial["candidate_terms"]["F"]),
                ("Fit · bias walk", trial["candidate_terms"]["R"]),
            ):
                converted = np.asarray(values) * factor
                fit["growth_curves"][label] = [converted.tolist(), np.square(converted).tolist()]
            ####
        ####
    ####
    return studies
####


def coverage_matrix(rows: list[Entry]) -> dict:
    """Use live profile terms even for extensions with no figure review."""
    from io import StringIO
    from research.allan.validation.review import spreadsheet

    checks = {(row["device"], row["channel"]): row for row in csv.DictReader(StringIO(spreadsheet()))}
    result = {}
    for entry in rows:
        if entry.identity.kind != DeviceKind.HARDWARE or entry.offering.profile != "nominal":
            continue
        ####
        name = entry.identity.name
        result[name] = {}
        for sensor, axis in (("gyro", entry.document.gyroscope), ("accel", entry.document.accelerometer)):
            active = terms(axis, sensor, entry.parameters, entry.offering.noise_evidence.value)
            review = checks.get((name, sensor))
            if review and any(review[k] != v for k, v in active.items()):
                raise ValueError(f"Rebuild the baseline review for {name} with python -m research.allan.validation.review")
            ####
            result[name][sensor] = {"terms": active, "review": review}
        ####
    ####
    return result
####


def lidar_evidence(inputs: Register | None = None) -> dict:
    """Load the reviewed assembly identities and digitized data without source binaries."""
    folder = Path(__file__).resolve().parents[1] / "research/lidar"
    register = (inputs or read_register("lidar.register")).presentation()
    with (folder / "data/xsens_measured_figure_digitized.csv").open(encoding="utf-8") as stream:
        register["points"] = list(csv.DictReader(stream))
    ####
    config = catalog["xsens_mti_630"].resolve().config
    register["study"] = {}
    for channel, unit, density in (
        ("gyroscope", "deg/s", degrees(config.gyroscope.white_noise_density)),
        ("accelerometer", "m/s²", config.accelerometer.white_noise_density),
    ):
        points = [p for p in register["points"] if p["channel"] == channel]
        source = "iilabs_" + channel
        if any(p["unit"] != unit or p["source_id"] != source or p["kind"] != "digitized_author_plot" for p in points):
            raise ValueError("Unexpected study units or source")
        ####
        times = sorted({float(p["tau_s"]) for p in points})
        axes = {}
        for axis in "XYZ":
            pairs = sorted((float(p["tau_s"]), float(p["adev"])) for p in points if p["axis"] == axis)
            t, y = np.array(pairs).T
            if not np.isfinite(t).all() or not np.isfinite(y).all() or min(t) <= 0 or min(y) <= 0 or np.any(np.diff(t) <= 0):
                raise ValueError("Invalid Xsens figure samples")
            ####
            ratio = y * np.sqrt(t) / density
            axes[axis] = {
                "first_s": float(t[0]), "last_s": float(t[-1]),
                "median_ratios": [float(np.median(ratio[(t >= start) & (t < 10 * start)])) for start in (1, 100)],
            }
        ####
        register["study"][channel] = {
            "source": source, "axes": axes, "unit": unit,
            "first_s": max(a["first_s"] for a in axes.values()),
            "last_s": min(a["last_s"] for a in axes.values()),
            "white": [[t, density / t**0.5] for t in times],
        }
    ####
    return register
####


class MeasurementRecord(Specification):
    """Catalog identity and optional reduced SI simulation, with no profile document."""

    identity: DeviceIdentity
    measurement: Measurement
    caveats: tuple[str, ...]
    result: StationaryResult | None
####


def measurement_records(index: Catalog, samples: int) -> list[MeasurementRecord]:
    """Run only explicitly opted-in independent models when building with simulations enabled."""
    records = []
    for device in index.values():
        if device.measurement is None:
            continue
        ####
        run = device.operations().empirical
        study = device.measurement.study
        result = run(samples=samples, seed=study.seed) if samples and study and run else None
        records.append(MeasurementRecord(identity=device.identity, measurement=device.measurement,
                                         caveats=device.caveats, result=result))
    ####
    return records
####


def build_page(*, index: Catalog = catalog, samples: int = 0, dataset_dir: Path | None = None,
               figure_runs: int = 0) -> str:
    """Compress repeated evidence and configurations once for offline use."""
    reviewed = ingestion.review()
    rows = _entries(OUTPUT, index, samples, dataset_dir, reviewed, figure_runs, recommendations=True)
    parts = {part.number for row in rows for part in row.identity.part_numbers if part.issuer == "Caterpillar"}
    if any(spec.part not in parts for spec in ASSEMBLIES):
        raise ValueError("Assembly facts must match catalog part numbers")
    ####
    groups: dict[str, list[Entry]] = {}
    for row in rows:
        if row.identity.kind == DeviceKind.HARDWARE and row.offering.profile == "nominal":
            groups.setdefault(row.identity.family, []).append(row)
        ####
    ####
    family_walk = {}
    for family, members in groups.items():
        family_walk[family] = {}
        for axis in ("Gyro X", "Accel X"):
            values = [member.channels[axis].walk for member in members]
            family_walk[family][axis] = (min(values), max(values))
        ####
    ####
    evidence_dir = Path(__file__).resolve().parents[1] / "research/evidence"
    traces = json.loads((evidence_dir / "data/traces.json").read_text(encoding="utf-8"))
    runs = json.loads((evidence_dir / "data/hg1930_runs.json").read_text(encoding="utf-8"))
    family_studies = family_data(traces)
    for study in family_studies:
        if study["family"] == "hg1930":
            panels = ffi_records.channels(study["figures"])
            selected = {name: panel.selected() for name, panel in panels.items()}
            study["selected_columns"] = FFI_COLUMNS
            study["selected_si"] = selected
            study["comparisons"] = {}
            for entry in rows:
                device, key = entry.offering.device, entry.offering.profile
                if entry.identity.family != "hg1930" or device not in catalog or index[device] != catalog[device]:
                    continue
                ####
                proxy = run_scenario(device, key, index=index)
                if proxy and proxy.kind == "family":
                    study["comparisons"][f"{device}/{key}"] = ffi_screen(selected, entry.document, proxy.document)
                ####
            ####
            # The FFI paths are already in traces for the power-cycle view.
            study["trace_digest"] = study.pop("figures")[0]["sha256"]
        ####
    ####
    editions = supplemental("pdf_editions")
    checks, _ = registers()
    for edition in editions.values():
        if url := edition.get("historical_capture"):
            historical = checks[url]
            edition["historical_edition"] = historical.edition
            edition["historical_warning"] = historical.warning
        ####
    ####
    payload = json.dumps({
        "biasStudies": [study.export() for study in bias_studies()],
        "thermalStudies": thermal_studies(traces),
        "traces": traces,
        "ffiRuns": runs,
        "gradeCalibration": grade_calibration(),
        "fieldStudies": cross_checks(index),
        "familyStudies": family_studies,
        "familyCoefficients": list(related_coefficients()),
        "hg4930Figure": hg4930_figure(),
        "familyWalk": family_walk,
        "featured": FEATURED_DEVICES,
        "vocabulary": vocabulary(),
        "coverage": coverage_matrix(rows),
        "editions": editions,
        "sourceCaptures": {c.sha256: c.url.split("#")[0] for c in load_ledger().captures},
        "simulationDownloads": simulation_downloads(rows, reviewed),
        "alternatePages": supplemental("alternate_pages"),
        "supportingArchives": supplemental("supporting_archives"),
        "studies": figure_studies(),
        "research": research_notes(reviewed.registers["evidence.register"]),
        "lidar": lidar_evidence(reviewed.registers["lidar.register"]),
        "phones": reviewed.registers["evidence.iphone"].presentation(),
        "datasetDir": dataset_dir.name if dataset_dir else None,
        "local": local_pdfs(dataset_dir.parent / "source-pdfs") if dataset_dir else [],
        "independent": [row.model_dump(mode="json") for row in measurement_records(index, samples)],
        "devices": [pack_device(device) for device in device_records(rows, index)],
        "assemblies": [spec.model_dump() for spec in ASSEMBLIES],
        "gs520": GS520Sheet().model_dump(),
    }, ensure_ascii=False, separators=(",", ":")).encode()
    packed = base64.b64encode(gzip.compress(payload, mtime=0)).decode("ascii")
    web = Path(__file__).resolve().parents[1] / "website"
    template = (web / "explorer.html").read_text(encoding="utf-8")
    charts = (web / "charts.js").read_text(encoding="utf-8")
    charts += "\n" + (web / "coverage.js").read_text(encoding="utf-8")
    charts += "\n" + (web / "characterization.js").read_text(encoding="utf-8")
    inspector = (web / "inspector.js").read_text(encoding="utf-8")
    inspector = (web / "article.js").read_text(encoding="utf-8") + "\n" + inspector
    companion = (web / "guide.js").read_text(encoding="utf-8")
    photo = json.dumps(family_photos(Path("artifacts/source-pdfs")))
    demos = {key: [item.model_dump() for item in items] for key, items in experiments().items()}
    demos["accumulation"] = [accumulation_example().model_dump()]
    packed_demos = compress(json.dumps(demos, allow_nan=False, separators=(",", ":")).encode())
    inspector = companion.replace("/*EXAMPLES*/", packed_demos) + "\n" + inspector.replace("/*PHOTO*/", photo)
    vendor = web / "vendor"
    library = (vendor / "echarts.min.js").read_text(encoding="utf-8")
    attribution = "\n".join((vendor / f).read_text(encoding="utf-8") for f in ("NOTICE", "LICENSE"))
    blocks = "\n".join(f'<script type="application/octet-stream" id="dataset-{r.chart_index}">{r.chart_blob}</script>'
                       for r in rows if r.chart_blob)
    guide = (web / "paper.html").read_text(encoding="utf-8")
    docs = Path(__file__).resolve().parents[1] / "docs"
    pdf = docs / "artifacts/imu_error_model.pdf"
    sources = [docs / name for name in ("imu_error_model.tex", "imu_style.tex", "imu_error_model_references.bib")]
    current = pdf.is_file() and all(source.stat().st_mtime <= pdf.stat().st_mtime for source in sources)
    paper = base64.b64encode(pdf.read_bytes()).decode("ascii") if current else ""
    template = template.replace("<!--PAPER-->", guide).replace("<!--PDF-->", paper)
    page = template.replace("/*CHARTS*/", charts).replace("/*INSPECTOR*/", inspector).replace("/*DATA*/", packed)
    return page.replace("/*ECHARTS*/", library).replace("/*ATTRIBUTION*/", attribution).replace("<!--DATASETS-->", blocks)
####


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--light", dest="samples", action="store_const", const=0)
    modes.add_argument("--plots", dest="samples", action="store_const", const=2048)
    modes.add_argument("--full", dest="samples", action="store_const", const=16384)
    parser.set_defaults(samples=2048)
    path = Path("artifacts/catalog.html")
    parser.add_argument("--standalone", action="store_true", help="Embed compressed records in a single HTML file")
    parser.add_argument("--figure-runs", type=int, default=0, metavar="N",
                        help="Simulate N independent additive paths per source scale for every primary figure (N >= 128)")
    parser.add_argument("--include", type=Path, action="append", default=[], help="Catalog package or manifest")
    parser.add_argument("--plugin", action="append", default=[], help="Trusted installed v1 provider name")
    parser.add_argument("--validate", action="store_true", help="Check the combined catalog without writing assets")
    args = parser.parse_args()
    if args.figure_runs and (args.figure_runs < 128 or not args.samples):
        parser.error("--figure-runs requires at least 128 paths and a plotted build")
    ####
    selected = catalog
    try:
        for package in args.include:
            selected = selected.with_package(package)
        ####
        selected = selected.with_plugins(*args.plugin)
        if args.validate:
            validate_catalog(selected, website=True)
            ingestion.review()
            print(f"Validated {len(selected)} devices and references, {len(selected.offerings())} profiles")
            raise SystemExit(0)
        ####
    except (TypeError, ValueError, ImportError) as error:
        parser.error(str(error))
    ####
    directory = path.with_name("catalog-data") if args.samples and not args.standalone else None
    page = build_page(index=selected, samples=args.samples, dataset_dir=directory, figure_runs=args.figure_runs)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding="utf-8")
    print(path.resolve())
####
