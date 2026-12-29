"""Reconcile each underprediction with one whole, source-bounded device comparison."""

from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from typing import Final
from zlib import crc32

import numpy as np

from examples.catalog.cases import restrict
from examples.catalog.recommendations import recommendation
from examples.catalog.replay import ensemble
from imu_catalog import catalog
from imu_error_model.config import AxisConfig, ProfileDocument
from imu_catalog.qualification import AxisTrace, figure_comparison
from imu_catalog.qualification.analytical import components, prediction
from imu_catalog.qualification.comparison import LOG_TOLERANCE, passes
from imu_catalog.qualification.transitions import density_covariance
from research.allan.ledger import csv_text
from research.allan.models.long_window import BOARDS, FIELDS, RECHECK
from research.allan.models.reviewed import FitLibrary, FitStudy, PathAxis, Span, WindowAxis
from research.allan.validation.tail_results import AxisAssessment, Boundary, FitResult, LateErrors, ProfileAssessment, TailReport
from research.index import Sensor
from research.run_export import CsvRow
from research.allan.models.trend_stress import bins
from research.records import diagnostic_bytes
from research.run_review import RunReview


__all__ = ["assess", "comparison", "isolate", "report", "simulate"]

_SENSORS: Final[tuple[Sensor, Sensor]] = ("gyro", "accel")


def comparison(device: str, fits: FitLibrary) -> tuple[str, FitStudy]:
    """Pair one evidence label with a single review across all axes and times."""
    fit = recommendation(device, fits=fits)
    if fit:
        return "manufacturer figure", fit.review
    ####
    if device in BOARDS + RECHECK:
        trial = fits.windows[device].peak_trial
        if trial and trial.document:
            return ("100 Hz board only" if device in BOARDS else "restricted manufacturer fit"), trial
        ####
    ####
    if device in fits.sparse.pulse:
        return "Pulse figure only", fits.sparse.pulse[device]
    ####
    return "withheld", fits.windows[device]
####


def isolate(original: AxisConfig, fitted: AxisConfig, times: np.ndarray, axis: int) -> tuple[np.ndarray, np.ndarray]:
    """Return the fit's white-only deviation and its bias terms combined with original white noise.

    Compare additive terms at common averaging times. Changing a coefficient in this
    calculation neither transfers a board's output rate nor creates another profile.
    """
    base = components(original, times)
    if set(base) != {"W"}:
        raise ValueError("Revisit the white-only control for a model that already has bias dynamics")
    ####
    trial = components(fitted, times)
    white = trial.pop("W")
    combined = base["W"].copy()
    for term in trial.values():
        combined += term
    ####
    return np.sqrt(white[axis]), np.sqrt(combined[axis])
####


def _early_prediction(channel: AxisConfig, times: np.ndarray) -> np.ndarray:
    """Evaluate one axis's scalar prefix coefficients on the supplied averaging grid."""
    return np.sqrt(np.asarray(sum(components(channel, times).values()))[0])
####


def _compare_axis(
    *, device: str, profile: str, sensor: Sensor, axis: str, role: str, study: FitStudy,
    original: AxisConfig, doc: ProfileDocument, trace: AxisTrace, samples: list[CsvRow],
) -> FitResult:
    """Evaluate a paired comparison, appending source-coordinate diagnostics for export."""
    panel = study.panels[sensor]
    check = panel.axes[axis]
    lo, hi = study.interval(sensor, axis)
    times = np.asarray(trace.tau_s)
    i = "XYZ".index(axis)
    channel = doc.gyroscope if sensor == "gyro" else doc.accelerometer
    white = float(np.sqrt(density_covariance(channel).diagonal()[i]))
    if not np.isclose(white, check.white_si, rtol=1e-10, atol=0):
        raise ValueError("Earlier and full fits must use the same white coefficient")
    ####
    fitted = replace(trace, predicted_si=prediction(doc, sensor, axis, trace.tau_s))
    white_only, same_white = isolate(original, channel, times, i)
    local = restrict(fitted, 7200., (lo, hi))
    earlier = panel.prefix_channel(axis)
    early = _early_prediction(earlier, times)
    cutoff = panel.cutoff(axis)
    forecast = restrict(replace(trace, predicted_si=tuple(early.tolist())), 7200., (lo, hi))
    changed = isinstance(check, WindowAxis) and forecast.status != check.prefix_two_hour
    if any(t <= cutoff for t in forecast.times_s) or changed:
        raise ValueError("Earlier calibration and reserved readings disagree")
    ####

    for j, t in enumerate(trace.tau_s):
        inside = lo <= t <= hi
        samples.append(dict(
            device=device, profile=profile, sensor=sensor, axis=axis, sha256=panel.sha256,
            averaging_s=t, unit="rad/s" if sensor == "gyro" else "m/s²",
            observed_deviation_si=trace.observed_si[j],
            observed_interval_si=json.dumps(trace.source_interval_si[j]) if trace.source_interval_si else None,
            allowance_decades=trace.reading_allowance_decades, supplemental=t in trace.supplemental_s,
            configured_deviation_si=trace.predicted_si[j], alternative=role,
            fit_deviation_si=fitted.predicted_si[j] if inside else None,
            fit_white_only_si=white_only[j] if inside else None,
            original_white_fit_bias_si=same_white[j] if inside else None,
            forecast_deviation_si=early[j] if inside and t > cutoff else None,
        ))
    ####

    available = (times >= lo) & (times <= hi)
    use = bins(times, available & (times >= 300.))
    if not use.any():
        raise ValueError("No common late readings")
    ####
    observed = np.asarray(trace.observed_si)

    def score(values: tuple[float, ...] | np.ndarray) -> float:
        """Compare all four controls on precisely the same original late readings."""
        logs = np.log10(np.asarray(values)[use] / observed[use])
        return float(np.sqrt(np.mean(logs**2)))
    ####

    error = np.abs(np.log10(same_white[available] / observed[available]))
    errors = LateErrors(
        original=score(trace.predicted_si), fitted=score(fitted.predicted_si),
        white_only=score(white_only), original_white_fit_bias=score(same_white),
        peak=float(error.max()), worst_s=float(times[available][error.argmax()]),
    )

    # The PDF path may intersect the boundary between grid readings.
    boundary = None
    if hi == 7200. and isinstance(check, PathAxis):
        ratio = check.endpoint_si / prediction(doc, sensor, axis, (hi,))[0]
        if not np.isclose(ratio * check.endpoint_ratio, 1.):
            raise ValueError("Reviewed boundary no longer matches the configuration")
        ####
        prior = float(check.endpoint_si / _early_prediction(earlier, np.array([hi]))[0])
        if passes(prior, trace.reading_allowance_decades):
            status = "close"
        elif abs(np.log10(prior)) <= LOG_TOLERANCE + trace.reading_allowance_decades:
            status = "borderline"
        else:
            status = "underpredicts" if prior > 1 else "overpredicts"
        ####
        boundary = Boundary(
            full_ratio=ratio, full_check="close" if passes(ratio, trace.reading_allowance_decades) else "borderline",
            earlier_ratio=prior, earlier_check=status,
        )
    ####
    return FitResult(white_si=white, full=local, earlier=forecast, cutoff_s=cutoff,
                     boundary=boundary, late_count=int(use.sum()), errors=errors)
####


def assess(
    device: str, profile: str, role: str, study: FitStudy, *, samples: list[CsvRow],
) -> tuple[AxisAssessment, ...]:
    """Return both XYZ triads and add individual time points to the export buffer."""
    rows = []
    selected = catalog[device].resolve(profile)
    for sensor in _SENSORS:
        source = figure_comparison(device, profile, sensor=sensor)
        panel = study.panels[sensor]
        if not source or source.provisional or source.source_sha256 != panel.sha256 or set(source.axes) != set("XYZ"):
            raise ValueError(f"Recheck figure identity for {device}/{profile}/{sensor}")
        ####
        original = selected.config.gyroscope if sensor == "gyro" else selected.config.accelerometer
        nominal = np.sqrt(density_covariance(original).diagonal())
        for axis, trace in sorted(source.axes.items()):
            fit = _compare_axis(
                device=device, profile=profile, sensor=sensor, axis=axis, role=role, study=study,
                original=original, doc=study.document, trace=trace, samples=samples,
            ) if study.document else None
            rows.append(AxisAssessment(
                device=device, profile=profile, sensor=sensor, axis=axis, alternative=role, source=source,
                original_white_si=float(nominal["XYZ".index(axis)]), baseline=trace.at(7200.),
                limits=study.interval(sensor, axis), check=panel.axes[axis], fit=fit,
            ))
        ####
    ####
    return tuple(rows)
####


def simulate(device: str, doc: ProfileDocument, intervals: dict[str, Span]) -> dict:
    """Map each sensor to seeded, native-grid simulation checks inside the common XYZ span."""
    result = {}
    for sensor, field in FIELDS.items():
        lo, hi = intervals[sensor]
        dt = doc.sample_period_s
        times = [t for t in (10., 100., 300., 1000., 3600., 7200., 14400.) if lo <= t <= hi]
        times.append(float(np.floor(hi / dt) * dt))
        seed = crc32(f"{device}/{sensor}/tails-v1".encode())
        block = ensemble(getattr(doc, field), dt, times, 512, seed, 1.)
        analytic = np.array([prediction(doc, sensor, a, tuple(block["tau_s"])) for a in "XYZ"]).T
        exact = np.asarray(block["expected"])
        block["continuous_si"] = analytic.tolist()
        block["max_relative_error"] = float(np.max(abs(block["simulated"] / exact - 1)))
        block["grid_effect"] = float(np.max(abs(exact / analytic - 1)))
        if block["max_relative_error"] > .08 or block["grid_effect"] > .001:
            raise ValueError(f"Review numerical agreement for {device}/{sensor}")
        ####
        result[sensor] = block
    ####
    return result
####


def report(review: RunReview, fits: FitLibrary, directory: Path) -> TailReport:
    """Return profile summaries, axis checks and the fit used for each device."""
    affected = Counter(
        (r.key.device, r.key.profile) for r in review.projections
        if r.key.role == "configured" and r.key.requested_s == 7200 and r.figure_status == "underpredicts"
    )
    summaries: list[ProfileAssessment] = []
    points: list[CsvRow] = []
    studies: dict[str, FitStudy] = {}
    simulations = {}
    configs = directory / "models"
    configs.mkdir(parents=True, exist_ok=True)
    for (device, profile), n in sorted(affected.items()):
        role, study = comparison(device, fits)
        doc = study.document
        file, digest = None, None
        if doc:
            file = f"models/{device}.json"
            raw = diagnostic_bytes(doc.model_dump(mode="json"))
            digest = sha256(raw).hexdigest()
            if device not in simulations:
                studies[device] = study
                simulations[device] = simulate(device, doc, study.common_intervals())
                (directory / file).write_bytes(raw)
            ####
        ####
        axes = assess(device, profile, role, study, samples=points)
        if n != sum(row.initially_low for row in axes):
            raise ValueError("Original screen and replay disagree")
        ####
        summaries.append(ProfileAssessment(
            device=device, profile=profile, alternative=role, axes=axes, document=file, document_sha256=digest,
            sample_period_s=doc.sample_period_s if doc else None,
            original_sample_period_s=catalog[device].resolve(profile).sample_period_s,
        ))
    ####

    outcome = TailReport(results=tuple(summaries), studies=studies)
    for filename, rows in (
        ("underprediction", [s.export() for s in outcome.results]),
        ("tail_axes", [r.export() for r in outcome.axes]),
        ("tail_points", points),
    ):
        if rows:
            (directory / f"{filename}.csv").write_text(csv_text(rows), encoding="utf-8")
        ####
    ####
    archive = {device: fits.export(device, study) for device, study in studies.items()}
    (directory / "tail_fits.json").write_bytes(diagnostic_bytes(archive))
    (directory / "tail_simulations.json").write_bytes(diagnostic_bytes(simulations))
    return outcome
####
