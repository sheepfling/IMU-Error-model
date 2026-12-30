"""Retrospective Allan checks for the unresolved two-hour figure comparisons."""

from dataclasses import asdict, replace
from pathlib import Path
from typing import Final, Literal
from zlib import crc32

import numpy as np

from examples.catalog.cases import restrict
from examples.catalog.replay import ensemble
from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_error_model.config import ProfileDocument
from imu_catalog.qualification import figure_comparison, horizon_evidence, short_noise_case
from imu_catalog.qualification.analytical import components
from research.allan.capture.figure_paths import FigurePath, verify_paths
from research.allan.models.adis_paths import FIELDS
from research.allan.models.fit import UNITS
from research.allan.models.peak import select
from research.allan.models.sparse_figures import SparseData, deviation, fit, rms, score
from research.allan.models.trend_stress import bins
from research.records import diagnostic_bytes
from research.allan.models.reviewed import FitStudy

Sensor = Literal["gyro", "accel"]
ADIS = (
    "ADIS16500", "ADIS16501", "ADIS16507-2", "ADIS16507-3", "ADIS16575-2", "ADIS16576-2", "ADIS16577-3",
    "ADIS16507-1", "ADIS16577-2", "ADIS16505-1", "ADIS16505-2", "ADIS16505-3",
)
# Challenge the previously withheld 0.1–7200 s path on a separate nominal-white window.
# It cannot override the original short-window study.
RECHECK = ("ADIS16477-1",)
BOARDS = ("bmi088", "icm_20948")
SLOW: Final = ("bias_std", "bias_correlation_time", "bias_random_walk_density", "flicker_bias_std",
        "flicker_min_correlation_time", "flicker_max_correlation_time", "flicker_components")
OUT = Path("artifacts/research/proposed")


def with_slow_terms(base: AxisConfig, fitted: AxisConfig) -> AxisConfig:
    """Replace the complete correlated set of validated slow terms, keeping white input and electronics."""
    return base.model_copy(update={key: getattr(fitted, key) for key in SLOW})
####


def samples(device: str, sensor: Sensor, base: AxisConfig, panel: FigurePath | None) -> tuple[dict, dict[str, SparseData]]:
    """Return source metadata and SI deviation paths by printed axis, preserving board sampling conditions."""
    source = figure_comparison(device, sensor=sensor)
    if not source or source.provisional or set(source.axes) != set("XYZ"):
        raise ValueError("Need unambiguous XYZ traces")
    ####
    record = horizon_evidence(device).source_record_s
    meta = dict(sha256=source.source_sha256, url=source.url, condition=source.condition,
                shared_devices=source.shared_devices, record_s=record)
    coords = {}
    if panel:
        if (panel.sha256 != source.source_sha256 or panel.sensor != sensor or device not in panel.devices
                or panel.condition != source.condition or "25 °C" not in panel.condition):
            raise ValueError("Check the 25 °C figure and edition")
        ####
        meta.update(page=panel.page, figure=panel.figure, revision=panel.revision)
        coords = {a: panel.coordinates(a) for a in ("X", "Y", "Z")}
        low = max(1., *(10 ** x[0] for x, _, _ in coords.values()))
        high = min(10000., *(10 ** x[-1] for x, _, _ in coords.values()))
    else:
        short = short_noise_case(device)
        if not short or short.source_sha256 != source.source_sha256 or not record or short.document.sample_period_s != .01:
            raise ValueError("Check study-specific 100 Hz coefficient and recording duration")
        ####
        low, high = 1., record / 10
    ####
    paths = {}
    for i, a in enumerate("XYZ"):
        trace = source.axes[a]
        if panel:
            if trace.printed_statistic != "deviation" or trace.printed_unit != panel.unit:
                raise ValueError("Check the figure statistic and unit")
            ####
            # Read the continuous PDF stroke, including its intersection with the requested limits.
            x, y, _ = coords[a]
            t = 10 ** x
            t = np.r_[low, t[(t > low) & (t < high)], high]
            v = UNITS[panel.unit] * 10 ** np.interp(np.log10(t), x, y)
        else:
            if trace.printed_statistic != ("variance" if device == "bmi088" else "deviation"):
                raise ValueError("Board statistic changed")
            ####
            # AxisTrace already converted the printed variance to deviation once.
            t, v = np.array(trace.tau_s), np.array(trace.observed_si)
            keep = (t >= low) & (t <= high)
            t, v = t[keep], v[keep]
        ####
        n = float(np.sqrt(components(base, np.ones(1))["W"][i, 0]))
        paths[a] = SparseData(t, v, n, trace.reading_allowance_decades, float(t[-1]), trace.supplemental_s)
    ####
    return meta, paths
####


def identify(device: str, sensor: Sensor, base: AxisConfig, panel: FigurePath | None, *,
             peak: bool = False) -> tuple[AxisConfig, dict]:
    """Fit only slow terms. Re-select the entire model from an earlier prefix for a separate forecast test."""
    meta, data = samples(device, sensor, base, panel)
    source = figure_comparison(device, sensor=sensor)
    assert source
    low, end = max(p.tau[0] for p in data.values()), min(p.limit for p in data.values())
    cutoff = end / 4
    if peak:
        proposal, full = select(data, end, continuous_path=panel is not None)
        early, prefix = select(data, cutoff, continuous_path=panel is not None)
    else:
        proposal, selected = fit(data, end, free_white=False)
        early, earlier = fit(data, cutoff, free_white=False)
        full = {axis: fit_result.export() for axis, fit_result in selected.items()}
        prefix = {axis: fit_result.export() for axis, fit_result in earlier.items()}
    ####
    axis = with_slow_terms(base, proposal)
    nominal = getattr(catalog[device].resolve().config, FIELDS[sensor])
    axes = {}
    for a, path in data.items():
        t, v = path.tau, path.observed
        pred = deviation(axis, a, t)
        check = score(path, pred)
        # Use one sample per quarter decade for RMS, regardless of PDF vertex density.
        later = bins(t, t >= 300)
        future = bins(t, t > cutoff)
        held = deviation(early, a, t[future])
        trace = source.axes[a]
        fitted = replace(trace, predicted_si=tuple(deviation(axis, a, np.asarray(trace.tau_s))))
        local = restrict(fitted, 7200., (low, end))
        prefix_trace = replace(trace, predicted_si=tuple(deviation(early, a, np.asarray(trace.tau_s))))
        forecast = restrict(prefix_trace, 7200., (low, end))
        if any(t <= cutoff for t in forecast.times_s):
            raise ValueError("Two-hour check overlaps prefix training")
        ####
        axes[a] = dict(
            prefix_two_hour=forecast.status, observed_over_prefix=list(forecast.observed_over_model),
            outside_screen={str(h): asdict(fitted.at(h * 3600.)) for h in (2, 4, 8, 12, 24)
                            if h * 3600 > end and fitted.at(h * 3600.).observed_over_model},
            **full[a], prefix=prefix[a], white_si=path.white, allowance=path.allowance,
            max_error=check.max_error, worst_s=check.worst_s, failures=list(check.failures),
            sensitive=check.sensitive, late_rms=rms(np.log10(pred[later] / v[later])),
            nominal_late_rms=rms(np.log10(deviation(nominal, a, t[later]) / v[later])),
            withheld_rms=rms(np.log10(held / v[future])), withheld_s=t[future].tolist(),
            two_hour=local.status, neighbor_s=list(local.times_s), observed_over_fit=list(local.observed_over_model),
        )
        if peak:
            training = full[a]["train_s"]
            if not isinstance(training, list):
                raise ValueError("Missing training times for peak-error check")
            ####
            interleaved = ~np.isin(t, np.asarray(training, dtype=float))
            if not interleaved.any():
                raise ValueError("No unused coordinates retained for rechecking")
            ####
            errors = np.log10(pred[interleaved] / v[interleaved])
            axes[a].update(checked_points=len(t), interleaved_points=int(interleaved.sum()),
                           interleaved_rms=rms(errors), interleaved_max=float(np.abs(errors).max()))
        ####
    ####
    return axis, dict(**meta, interval_s=[float(low), float(end)], axes=axes, correlation_s=axis.bias_correlation_time,
                      cutoff_s=float(cutoff), prefix_correlation_s=early.bias_correlation_time)
####


def study(device: str, *, peak: bool = False) -> dict:
    """Return one bounded comparison, retaining failures even when no model can be exported."""
    if device not in ADIS + RECHECK + BOARDS:
        raise ValueError("No reviewed long-window study")
    ####
    short = short_noise_case(device) if device in BOARDS else None
    profile = catalog[device].resolve()
    fields, panels = {}, {}
    for sensor in ("gyro", "accel"):
        field = FIELDS[sensor]
        panel = None
        if device in ADIS + RECHECK:
            panel, = (p for p in verify_paths() if device in p.devices and p.sensor == sensor)
        ####
        original = getattr(short.document if short else profile.config, field)
        fields[field], panels[sensor] = identify(device, sensor, original, panel, peak=peak)
    ####
    passed = all(not v["failures"] for p in panels.values() for v in p["axes"].values())
    doc = None
    if passed and (device in ADIS or peak):
        spans = " · ".join(f"{s} {p['interval_s'][0]:.4g}–{p['interval_s'][1]:.5g} s" for s, p in panels.items())
        base = short.document if short else profile
        metadata = base.metadata.model_copy(update=dict(
            active=False, grade="Experimental 100 Hz board fit" if short else "Experimental 25 °C Allan fit",
            revision=device + (" · peak residual study v1" if peak else " · long-window v1"),
            tags=("board_study" if short else "path_fit", "unqualified_run"),
        ))
        doc = ProfileDocument(
            model_name=f"{device} · figure only · {spans}", sample_period_s=base.sample_period_s,
            metadata=metadata, accelerometer=fields["accelerometer"], gyroscope=fields["gyroscope"],
        ).model_dump(mode="json")
    ####
    return dict(panels=panels, path_passes=passed, document=doc, independent={}, physical_run_limit_s=None)
####


def simulations(review: dict[str, FitStudy]) -> dict:
    """Map exportable device IDs and channels to empirical and exact native-grid XYZ checks in SI."""
    results = {}
    for device, item in review.items():
        if device in BOARDS + RECHECK:
            item = item.peak_trial or item
        ####
        if not item.document:
            continue
        ####
        doc = item.document
        results[device] = {}
        for sensor, (lo, hi) in item.common_intervals().items():
            if sensor not in ("gyro", "accel"):
                raise ValueError("Unknown channel")
            ####
            seed = crc32(f"{device}/{sensor}/long_window".encode())
            times = [t for t in (10., 100., 300., 1000., 3600., 7200., 10000., 14400., hi) if lo <= t <= hi]
            results[device][sensor] = ensemble(getattr(doc, FIELDS[sensor]), doc.sample_period_s, times, 512, seed, 1.)
        ####
    ####
    return results
####


def build() -> dict:
    """Keep both trials on a failed whole-device screen. Never substitute a board for a component."""
    results = {}
    for device in ADIS + BOARDS + RECHECK:
        original = study(device)
        if not original["path_passes"]:
            trial = study(device, peak=True)
            trial["method"] = "peak"
            if device in ADIS and trial["document"]:
                trial["original_panels"] = original["panels"]
                results[device] = trial
                continue
            ####
            original["peak_trial"] = trial
        ####
        results[device] = original
    ####
    return results
####


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "long_window.json").write_bytes(diagnostic_bytes(build()))
####
