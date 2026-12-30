"""Recheck Pulse options and unidentified Honeywell studies at their actual source samples."""

import csv
from dataclasses import dataclass, replace
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from zlib import crc32
from typing import Final, TypedDict

import numpy as np
from pydantic import JsonValue

from examples.catalog.family_studies import family_data, ffi_readings, hg4930_figure, study_traces
from examples.catalog.replay import ensemble
from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_error_model.config import ProfileDocument
from imu_catalog.qualification import figure_comparison, growth_case, run_scenario, stress_case
from imu_catalog.qualification.analytical import components, ou_variance
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research.allan.capture.pulse_visibility import figures, readings
from research.allan.models.adis_paths import FIELDS, SENSORS, Candidate, PathData, candidate, configure
from research.allan.models.growth import flicker
from research.allan.models.hg1700 import SCALES
from research.allan.models.trend_stress import bins
from research.allan.models.reviewed import Score, SparseReview
from research.records import Record

__all__ = ["FIELDS", "PULSE", "SparseData", "build", "deviation", "export", "family_paths",
           "fit", "grade_models", "pulse", "rms", "score"]

PULSE: Final = ("sbg_pulse_20", "sbg_pulse_40_v2", "sbg_pulse_80", "sbg_pulse_80_oem")
OUT = Path("artifacts/research/proposed")


@dataclass(frozen=True, slots=True, eq=False)
class SparseData(PathData):
    """Supplemental figure samples stay in the screen but never enter either fit."""

    check_only: tuple[float, ...] = ()
####


def deviation(axis: AxisConfig, label: str, times: np.ndarray) -> np.ndarray:
    return np.sqrt(sum(components(axis, times).values()))["XYZ".index(label)]
####


def rms(error: np.ndarray) -> float:
    return float(np.mean(error**2) ** 0.5)
####


def score(path: PathData, y: np.ndarray) -> Score:
    """Score every retained sample, including the endpoints and change since the first point after 300 s."""
    t = path.tau
    e = np.log10(y / path.observed)
    peak = abs(e).argmax()
    late = t >= 300
    if late.sum() < 2:
        raise ValueError("Need two late readings")
    ####
    start = np.flatnonzero(late)[0]
    change = np.log10(path.observed[-1] / path.observed[start])
    failures = []
    if abs(e[peak]) > LOG_TOLERANCE:
        failures.append("residual")
    ####
    if abs(change) > 2 * path.allowance and (y[-1] - y[start]) * change <= 0:
        failures.append("late direction")
    ####
    return Score(
        max_error=float(abs(e[peak])),
        worst_s=float(t[peak]),
        rms=rms(e),
        late_rms=rms(e[late]),
        endpoint_ratio=float(y[-1] / path.observed[-1]),
        failures=tuple(failures),
        sensitive=bool(abs(e[peak]) + path.allowance > LOG_TOLERANCE),
    )
####


def fit(paths: dict[str, SparseData], end: float, *, free_white: bool) -> tuple[AxisConfig, dict[str, Candidate]]:
    """Fit all three axes with one possible GM time. Never inspect later ordinates during selection."""
    trials = []
    for name, path in paths.items():
        train = (path.tau <= end) & (path.tau >= 1) & ~np.isin(path.tau, path.check_only)
        mask = bins(path.tau, train)
        if not mask.any():
            raise ValueError("No calibration points")
        ####
        # Retain the last actual sample instead of a neighboring center in its bin.
        last = np.flatnonzero(train)[-1]
        mask[np.flatnonzero(mask)[-1]] = False
        mask[last] = True
        t, v = path.tau[mask], path.observed[mask]
        if len(t) < 6 or (free_white and path.white):
            raise ValueError("Check white input and sample count")
        ####
        kernels = {"N": 1 / t} if free_white else {}
        kernels["F"] = flicker(t)
        base = candidate(path, mask, kernels)
        late = v[t >= min(300, t[-1] / 10)]
        rising = len(late) >= 3 and np.log10(min(late[-2:]) / min(late)) > 2 * path.allowance
        walk = candidate(path, mask, kernels | {"R": t / 3}) if rising else None
        trials.append((name, path, mask, t, kernels, base, walk))
    ####

    def options(time: float | None) -> tuple[float, float | None, dict[str, Candidate]]:
        chosen = {}
        for name, path, mask, t, kernels, base, walk in trials:
            fits = [base]
            if walk:
                fits.append(walk)
            ####
            if time:
                fits.append(candidate(path, mask, kernels | {"G": ou_variance(t, time, 1.0)}))
            ####
            best = min(fits, key=lambda x: x.train_l4)
            pick = best if best.train_l4 < 0.8 * base.train_l4 else base
            if time and walk and len(t) >= 10 and best is not base:
                combo = candidate(path, mask, kernels | {"G": ou_variance(t, time, 1.0), "R": t / 3})
                if combo.train_l4 < 0.8 * best.train_l4:
                    pick = combo
                ####
            ####
            chosen[name] = pick
        ####
        return sum(x.train_l4 ** 4 for x in chosen.values()), time, chosen
    ####

    _, time, selected = min((options(t) for t in [None, *np.geomspace(1, end / 2, 33)]), key=lambda r: r[0])
    data = {}
    for name, path, mask, *_ in trials:
        pick = selected[name]
        selected[name] = pick.model_copy(update={"train_s": tuple(path.tau[mask].tolist())})
        n = pick.amplitudes_si.get("N", path.white)
        data[name] = replace(path, white=n, limit=end)
    ####
    return configure(AxisConfig(), data, time, {a: fit.amplitudes_si for a, fit in selected.items()}), selected
####


class _AxisResult(Record):
    """Selected and prefix fits on a single source trace, with held-out residuals in decades."""

    interval_s: tuple[float, float]
    count: int
    allowance: float
    fixed_white_si: float | None
    endpoint_si: float
    selected: Candidate
    prefix: Candidate
    withheld_rms: float
    withheld_count: int
    candidate: Score
####


class _Screen(Record):
    axes: dict[str, _AxisResult]
    correlation_s: float | None
    prefix_correlation_s: float | None
    cutoff_s: float
####


def screen(paths: dict[str, SparseData], *, free_white: bool) -> tuple[AxisConfig, _Screen]:
    """Repeat the entire fit on a shorter prefix. The blocked scores are diagnostics only."""
    limit = max(path.tau[-1] for path in paths.values())
    cut = min(path.tau[-1] for path in paths.values()) / 4
    model, selected = fit(paths, limit, free_white=free_white)
    early, prefix = fit(paths, cut, free_white=free_white)
    rows = {}
    for a, path in paths.items():
        t, v = path.tau, path.observed
        hold = t > cut
        err = np.log10(deviation(early, a, t[hold]) / v[hold])
        rows[a] = _AxisResult(
            interval_s=(float(t[0]), float(t[-1])),
            count=len(t),
            allowance=path.allowance,
            fixed_white_si=None if free_white else path.white,
            endpoint_si=float(v[-1]),
            selected=selected[a],
            prefix=prefix[a],
            withheld_rms=rms(err),
            withheld_count=int(hold.sum()),
            candidate=score(path, deviation(model, a, t)),
        )
    ####
    return model, _Screen(
        axes=rows,
        correlation_s=model.bias_correlation_time,
        prefix_correlation_s=early.bias_correlation_time,
        cutoff_s=float(cut),
    )
####


def pulse(device: str) -> dict[str, JsonValue]:
    """Reuse passing channels. Replace a failing channel only if all three axes pass the same tests."""
    case = run_scenario(device) or stress_case(device)
    if case is None:
        raise ValueError("Missing reference scenario")
    ####
    base = catalog[device].resolve()
    panels, changes = {}, {}
    sources = {(f.figure.sha256, f.figure.sensor): f.figure for f in figures()}
    extra = list(readings())
    for sensor in SENSORS:
        field = FIELDS[sensor]
        source = figure_comparison(device, sensor=sensor)
        if not source or source.provisional or set(source.axes) != set("XYZ"):
            raise ValueError("Require resolved XYZ deviation units")
        ####
        ref = sources[source.source_sha256, sensor]
        if device not in ref.devices or ref.image_url != source.url:
            raise ValueError("Check Pulse edition")
        ####
        prior = getattr(case.document, field)
        paths = {}
        # The shared Pulse-80 gyro has no X samples before 10.7 s and a steep short Y/Z slope.
        low = 10 if sensor == "gyro" and "pulse_80" in device else 0
        for a, trace in source.axes.items():
            if trace.printed_statistic != "deviation" or trace.printed_unit != ref.unit:
                raise ValueError("Check Pulse units")
            ####
            t, v = np.array(trace.tau_s), np.array(trace.observed_si)
            use = t >= low
            n = float(components(prior, np.ones(1))["W"]["XYZ".index(a), 0] ** 0.5)
            paths[a] = SparseData(
                t[use], v[use], n, trace.reading_allowance_decades, float(t[-1]), tuple(trace.supplemental_s)
            )
        ####
        proposal, trial = screen(paths, free_white=False)
        previous = {a: score(path, deviation(prior, a, path.tau)) for a, path in paths.items()}
        prior_passes = all(not check.failures for check in previous.values())
        use_proposal = not prior_passes and all(not row.candidate.failures for row in trial.axes.values())
        chosen = prior
        if use_proposal:
            fields = (
                "bias_std",
                "bias_correlation_time",
                "bias_random_walk_density",
                "flicker_bias_std",
                "flicker_min_correlation_time",
                "flicker_max_correlation_time",
                "flicker_components",
            )
            chosen = changes[field] = prior.model_copy(update={k: getattr(proposal, k) for k in fields})
        ####
        choice = "candidate" if use_proposal else "previous" if prior_passes else "withheld"
        panel = trial.model_dump(mode="json")
        panel.update(sha256=source.source_sha256, url=source.url, unit=ref.unit,
                     selected_correlation_s=chosen.bias_correlation_time)
        for a, path in paths.items():
            row = panel["axes"][a]
            row["baseline"] = score(path, deviation(getattr(base.config, field), a, path.tau)).model_dump(mode="json")
            row["previous"] = previous[a].model_dump(mode="json")
            samples = [r for r in extra if r["sha256"] == source.source_sha256 and r["axis"] == a]
            t = np.array([r["averaging_s"] for r in samples])
            v = np.array([r["deviation_si"] for r in samples])
            row["output_code"] = "".join(
                k
                for k, value in components(chosen, np.ones(1)).items()
                if k != "W" and np.broadcast_to(value, (3, 1))["XYZ".index(a), 0] > 0
            )
            peak = float(max(abs(np.log10(deviation(chosen, a, t) / v)))) if len(t) else None
            comparison = score(path, deviation(chosen, a, path.tau))
            row.update(short_check_count=len(t), short_check_max_error=peak, comparison=comparison.model_dump(mode="json"))
            if choice != "withheld" and comparison.failures:
                raise ValueError("Export no longer agrees with screening")
            ####
            if low == 0 and peak is not None and peak > LOG_TOLERANCE:
                choice = "withheld"
            ####
        ####
        panel["choice"] = choice
        panels[sensor] = panel
    ####
    passed_all = all(p["choice"] != "withheld" for p in panels.values())
    doc = case.document
    if changes:
        raw = doc.model_dump()
        raw.update(changes)
        raw["metadata"].update(
            active=False,
            grade="Experimental Pulse Allan comparison",
            revision=device + " · sparse fit v1",
            tags=[*doc.metadata.tags, "sparse_comparison"],
        )
        raw["model_name"] = device + " · sampled Allan comparison only"
        doc = ProfileDocument.model_validate(raw)
    ####
    return dict(
        previous_kind=case.kind,
        white_source=case.document.metadata.revision,
        panels=panels,
        passed=passed_all,
        document=doc.model_dump(mode="json") if passed_all else None,
        physical_run_limit_s=None,
    )
####


def family_paths(study: dict, panel: dict, sensor: str) -> dict[str, SparseData]:
    """Keep grade-unknown studies separate. Return observed SI deviation samples by printed axis."""
    paths = {}
    if study["tested_suffix"] is not None:
        raise ValueError("Review updated grade attribution")
    ####
    if study["family"] == "hg1930":
        rows = ffi_readings(panel)
        stroke = panel["half_stroke"]
        if stroke["units"] != "decades":
            raise ValueError("Expected log stroke widths")
        ####
        for a in "XYZ":
            t, v = np.array([(t, v) for _, label, _, t, v in rows if label == a]).T
            paths[a] = SparseData(t, v, 0.0, stroke["y"] + stroke["x"] / 2, float(t[-1]))
        ####
    else:
        records = study_traces()
        for a, points in panel["series"].items():
            (row,) = [r for r in records if r.sha256 == panel["sha256"] and r.sensor == sensor and r.axis == a]
            if row.unit != panel["unit"]:
                raise ValueError("Printed study unit differs from the digitized panel")
            ####
            margin = row.allowance()
            t, v = np.array([(t, v) for t, v in points if 5 <= t <= study["record_hours"] * 360]).T
            paths[a] = SparseData(t, v * SCALES[panel["unit"]], 0.0, margin, float(t[-1]))
        ####
    ####
    return paths
####


def grade_models(device: str, sensor: str) -> dict[str, AxisConfig]:
    """Map each applicable trial to its configured triad without transferring the source fit."""
    if sensor not in ("gyro", "accel"):
        raise ValueError("Unknown channel")
    ####
    field = FIELDS[sensor]
    models = {"nominal": getattr(catalog[device].resolve().config, field)}
    for case in (run_scenario(device), stress_case(device), growth_case(device)):
        if case and (case.kind != "family_stress" or sensor == "accel"):
            models[case.label] = getattr(case.document, field)
        ####
    ####
    return models
####


def honeywell() -> dict[str, dict[str, JsonValue]]:
    """Study-only fits and transfer errors. No named hardware inherits a study coefficient."""
    if not hg4930_figure()["scope"]:
        raise ValueError("Recheck Luong time units")
    ####
    result, studies = {}, {}
    for study in family_data():
        label, family = study["label"], study["family"]
        panels = {}
        for fig in study["figures"]:
            sensor = {"Gyroscope": "gyro", "Accelerometer": "accel"}[fig["channel"]]
            paths = family_paths(study, fig, sensor)
            cfg, trial = screen(paths, free_white=True)
            panel = trial.model_dump(mode="json")
            studies[label, sensor] = family, cfg, paths, trial
            panel.update(
                sha256=fig["sha256"],
                url=fig["url"],
                figure=fig["figure"],
                unit=fig["unit"],
                source_axes=fig.get("axes"),
                grade_comparison={},
            )
            for d in catalog:
                if catalog[d].identity.family != family:
                    continue
                ####
                # No source-to-device axis registration is known.
                for kind, axis in grade_models(d, sensor).items():
                    scores = {}
                    for a, path in paths.items():
                        y = np.sqrt(sum(components(axis, path.tau).values()))
                        if not np.all(y == y[0]):
                            raise ValueError("Review axis mapping")
                        ####
                        scores[a] = score(path, y[0]).model_dump(mode="json")
                    ####
                    panel["grade_comparison"].setdefault(d, {})[kind] = scores
                ####
            ####
            panels[sensor] = panel
        ####
        result[label] = dict(
            family=family,
            tested_suffix=None,
            condition=study["description"],
            record_hours=study["record_hours"],
            panels=panels,
            physical_run_limit_s=None,
        )
    ####
    for (label, sensor), (family, cfg, _, screen_result) in studies.items():
        for (other, channel), (other_family, _, targets, _) in studies.items():
            if channel != sensor or label == other or family != other_family:
                continue
            ####
            # An unidentified grade and mounting make axis correspondence unsafe.
            # Score every source/target combination on the common time span.
            panel = result[label]["panels"][sensor]
            transfer = {}
            for a, axis_result in screen_result.axes.items():
                lo, hi = axis_result.interval_s
                for b, target in targets.items():
                    mask = (target.tau >= lo) & (target.tau <= hi)
                    error = np.log10(deviation(cfg, a, target.tau[mask]) / target.observed[mask])
                    transfer[a + b] = dict(n=int(mask.sum()), rms=rms(error))
                ####
            ####
            panel["transfer"] = dict(target=other, pairs=transfer)
        ####
    ####
    return result
####


class _Report(TypedDict):
    pulse: dict[str, dict[str, JsonValue]]
    honeywell: dict[str, dict[str, JsonValue]]
    withheld: dict[str, str]
####


def build() -> _Report:
    """Export the two study groups and the explicit reasons for withholding other fits."""
    legacy = [figure_comparison("sbg_pulse_40", sensor=k) for k in SENSORS]
    if not all(s and s.provisional for s in legacy):
        raise ValueError("Review updated Pulse-40 V1 labels")
    ####
    report = _Report(
        pulse={d: pulse(d) for d in PULSE},
        honeywell=honeywell(),
        withheld={
            "sbg_pulse_40": "Variance heading conflicts with deviation units. Axis unspecified.",
            "hg4930": "The Luong figure lacks time units and a grade.",
            "hg5700": "Calibration sequences lack timestamps. No grade-matched Allan curve.",
            "hg9900": "No grade-matched Allan curve.",
            "hg1120": "No grade-matched Allan curve.",
            "hg1125": "No grade-matched Allan curve.",
        },
    )
    SparseReview.model_validate(report)
    return report
####


def family_csv(review: SparseReview, directory: Path) -> Path:
    """Save SI comparisons by study. Grade columns test transfer without identifying the instrument."""
    target = directory / "honeywell-studies.csv"
    with target.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "study",
                "family",
                "tested_suffix",
                "sensor",
                "axis",
                "tau_s",
                "unit",
                "reading",
                "study_fit",
                "comparison_device",
                "scenario",
                "prediction",
                "source",
                "page",
                "figure",
                "sha256",
            ]
        )
        for study in family_data():
            label = study["label"]
            for fig in study["figures"]:
                sensor = "gyro" if fig["channel"] == "Gyroscope" else "accel"
                panel = review.honeywell[label].panels[sensor]
                if panel.sha256 != fig["sha256"]:
                    raise ValueError("Changed study source")
                ####
                paths = family_paths(study, fig, sensor)
                selected: dict[str, dict[str, float]] = {a: {str(k): v for k, v in x.selected.amplitudes_si.items()} for a, x in panel.axes.items()}
                fitted = {a: replace(path, white=selected[a]["N"]) for a, path in paths.items()}
                model = configure(AxisConfig(), fitted, panel.correlation_s, selected)
                for d in panel.grade_comparison:
                    for label_model, axis in grade_models(d, sensor).items():
                        for a, path in paths.items():
                            coords = fig.get("axes", {}).get(a, fig)
                            pred = deviation(model, a, path.tau)
                            scenario = deviation(axis, a, path.tau)
                            unit = "rad/s" if sensor == "gyro" else "m/s²"
                            for t, v, y, z in zip(path.tau, path.observed, pred, scenario, strict=True):
                                writer.writerow(
                                    [
                                        label,
                                        study["family"],
                                        None,
                                        sensor,
                                        a,
                                        t,
                                        unit,
                                        v,
                                        y,
                                        d,
                                        label_model,
                                        z,
                                        fig["url"].split("#")[0],
                                        coords["pdf_page"],
                                        coords["figure"],
                                        fig["sha256"],
                                    ]
                                )
                            ####
                        ####
                    ####
                ####
            ####
        ####
    ####
    return target
####


def export(review: object, directory: Path) -> None:
    """Package the reviewed models, exact reading comparisons and independent code checks."""
    checked = SparseReview.model_validate(review)
    directory.mkdir(parents=True, exist_ok=True)
    with ZipFile(directory / "pulse-honeywell.zip", "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("review.json", json.dumps(review, indent=2, allow_nan=False))
        archive.writestr("README.md", (Path(__file__).parents[1] / "docs/sparse.md").read_bytes())
        family_table = family_csv(checked, directory)
        archive.write(family_table, family_table.name)
        for device, result in checked.pulse.items():
            if not result.passed:
                continue
            ####
            doc = result.document
            if doc is None:
                raise ValueError("Missing passed Pulse document")
            ####
            archive.writestr(device + ".json", doc.model_dump_json(indent=2))
            reference = run_scenario(device) or stress_case(device)
            if reference is None:
                raise ValueError("Missing reference scenario")
            ####
            previous = reference.document
            checks = {}
            csv_path = directory / (device + ".csv")
            with csv_path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow(
                    [
                        "sensor",
                        "axis",
                        "tau_s",
                        "unit",
                        "reading",
                        "nominal",
                        "previous",
                        "comparison",
                        "comparison_over_reading",
                        "region",
                        "source",
                        "sha256",
                    ]
                )
                for s in SENSORS:
                    field = FIELDS[s]
                    source = figure_comparison(device, sensor=s)
                    panel = result.panels[s]
                    if not source or source.source_sha256 != panel.sha256:
                        raise ValueError("Changed figure")
                    ####
                    times = set()
                    for a, trace in source.axes.items():
                        t = np.asarray(trace.tau_s)
                        lo, hi = result.interval(s, a)
                        times.update(t[(t >= lo) & (t <= hi)])
                        unit = np.asarray(trace.observed_si) / trace.printed_values
                        original = trace.predicted_si / unit
                        prior = deviation(getattr(previous, field), a, t) / unit
                        model = deviation(getattr(doc, field), a, t) / unit
                        for i, tau in enumerate(t):
                            y = trace.printed_values[i]
                            writer.writerow(
                                [
                                    s,
                                    a,
                                    tau,
                                    trace.printed_unit,
                                    y,
                                    original[i],
                                    prior[i],
                                    model[i],
                                    model[i] / y,
                                    "figure sample" if lo <= tau <= hi else "outside comparison",
                                    source.url,
                                    source.source_sha256,
                                ]
                            )
                        ####
                    ####
                    sample = ensemble(
                        getattr(doc, field),
                        doc.sample_period_s,
                        sorted(times),
                        512,
                        crc32(f"{device}/{s}/sparse-v1".encode()),
                        1.0,
                    )
                    sample["max_relative_error"] = float(
                        np.max(abs(np.array(sample["simulated"]) / sample["expected"] - 1))
                    )
                    if sample["max_relative_error"] > 0.08:
                        raise ValueError(f"Simulation mismatch for {device}/{s}")
                    ####
                    checks[s] = sample
                ####
            ####
            archive.write(csv_path, csv_path.name)
            archive.writestr(device + ".checks.json", json.dumps(checks, indent=2, allow_nan=False))
        ####
    ####
####


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    result = build()
    (OUT / "sparse_figures.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    export(result, OUT)
####
