"""Challenge fixed figure models on later observations before trying a longer fit."""

from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from imu_error_model.config import AxisConfig, ProfileDocument
from imu_catalog.qualification import figure_comparison
from imu_catalog.qualification.analytical import prediction
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from imu_catalog.qualification.transitions import density_covariance
from research.allan.capture.figure_paths import FigurePath, verify_paths
from research.allan.ledger import csv_text
from research.allan.models.fit import UNITS
from research.allan.models.long_window import FIELDS, with_slow_terms
from research.allan.models.reviewed import FitStudy
from research.allan.models.peak import select
from research.allan.models.sparse_figures import SparseData, deviation, score
from research.allan.validation.tails import simulate
from research.records import diagnostic_bytes

TARGET = 14400.


def later_readings(device: str, study: FitStudy, doc: ProfileDocument) -> list[dict]:
    """Check the frozen document on source brackets, flagging unsupported extrapolation separately."""
    rows = []
    for sensor in ("gyro", "accel"):
        ref = figure_comparison(device, sensor=sensor)
        if not ref or ref.provisional or ref.source_sha256 != study.panels[sensor].sha256:
            raise ValueError(f"Changed source for {device}/{sensor}")
        ####
        for a, trace in sorted(ref.axes.items()):
            lo, end = study.interval(sensor, a)
            fitted = replace(trace, predicted_si=prediction(doc, sensor, a, trace.tau_s))
            for h in (4, 8, 12, 24):
                seconds = h * 3600.
                local = fitted.at(seconds)
                inside = all(lo <= t <= end for t in (seconds, *local.times_s))
                ratios = local.observed_over_model
                rows.append(dict(
                    device=device, sensor=sensor, axis=a, sha256=ref.source_sha256, averaging_s=seconds,
                    fit_end_s=end, last_reading_s=trace.tau_s[-1], source_check=local.status,
                    allowance_decades=trace.reading_allowance_decades,
                    observed_interval_over_model=json.dumps(local.source_bounds_over_model) if local.source_bounds_over_model else None,
                    edge_sensitive=local.edge_sensitive, neighbors_s=json.dumps(local.times_s) if local.times_s else None,
                    in_fit_ratio=json.dumps(ratios) if ratios and inside else None,
                    extrapolation_ratio=json.dumps(ratios) if ratios and not inside else None,
                    physical_run_limit_s=None,
                ))
            ####
        ####
    ####
    return rows
####


def traces(panel: FigurePath, base: AxisConfig, study: FitStudy, device: str) -> dict[str, SparseData]:
    """Map axes to the retained PDF coordinates from the earlier lower limit to the visible end."""
    ref = figure_comparison(device, sensor=panel.sensor)
    if (not ref or ref.source_sha256 != panel.sha256 or ref.provisional or panel.condition != ref.condition
            or "25 °C" not in panel.condition or panel.sha256 != study.panels[panel.sensor].sha256):
        raise ValueError("Require the same manufacturer figure, edition and conditions")
    ####
    white = np.sqrt(density_covariance(base).diagonal())
    paths = {}
    for i, a in enumerate(("X", "Y", "Z")):
        trace = ref.axes[a]
        if trace.printed_unit != panel.unit or trace.printed_statistic != "deviation":
            raise ValueError("Unexpected Allan path convention")
        ####
        x, y, _ = panel.coordinates(a)
        t = 10.**x
        use = t >= study.interval(panel.sensor, a)[0]
        paths[a] = SparseData(t[use], 10.**y[use] * UNITS[panel.unit], float(white[i]),
                              trace.reading_allowance_decades, float(t[-1]))
    ####
    return paths
####


def trial(base: AxisConfig, paths: dict[str, SparseData], end: float) -> tuple[AxisConfig, dict]:
    """Replace only slow terms. Return the revised channel and training details by axis."""
    slow, checks = select(paths, end, continuous_path=True)
    return with_slow_terms(base, slow), checks
####


def challenge(device: str, panel: FigurePath, base: AxisConfig, study: FitStudy) -> tuple[AxisConfig, dict] | None:
    """Use all three axes or none. Keep the last tenth of a decade out of a separate training run."""
    paths = traces(panel, base, study, device)
    common = min(p.limit for p in paths.values())
    if common < TARGET:
        return None
    ####
    cutoff = common / 10**.1
    if cutoff >= TARGET:
        raise ValueError("Review the withheld interval before evaluating four hours")
    ####
    # No interpolation at the cutoff. Even a segment crossing it would use a future ordinate.
    early, prefix = trial(base, paths, cutoff)
    full, checks = trial(base, paths, max(p.limit for p in paths.values()))
    rows = {}
    for a, path in paths.items():
        t, y = path.tau, path.observed
        end = study.interval(panel.sensor, a)[1]
        later, held = t > end, t > cutoff
        if not (later.any() and held.any() and max(prefix[a]["train_s"]) <= cutoff < min(t[held])):
            raise ValueError("No separated final interval")
        ####
        old, fitted, forecast = (deviation(cfg, a, t) for cfg in (base, full, early))
        past = np.log10(y[later] / old[later])
        withheld = np.log10(y[held] / forecast[held])
        check = score(path, fitted)
        rows[a] = dict(
            first_s=float(t[0]), last_s=float(t[-1]), previous_end_s=end,
            previous_peak=float(abs(past).max()), previous_worst_s=float(t[later][abs(past).argmax()]),
            previous_endpoint_ratio=float(y[-1]/old[-1]), fit_endpoint_ratio=float(y[-1]/fitted[-1]),
            unit="rad/s" if panel.sensor == "gyro" else "m/s²",
            allowance=path.allowance, peak=check.max_error, sensitive=check.sensitive,
            full_failures=list(check.failures), reserved_points=int(held.sum()), cutoff_s=cutoff,
            withheld_peak=float(abs(withheld).max()), withheld_worst_s=float(t[held][abs(withheld).argmax()]),
            withheld_endpoint_ratio=float(y[-1]/forecast[-1]), full=checks[a], prefix=prefix[a],
            withheld_s=t[held].tolist(), observed_si=y[held].tolist(),
            frozen_deviation_si=old[held].tolist(), fit_deviation_si=fitted[held].tolist(),
            earlier_deviation_si=forecast[held].tolist(),
        )
    ####
    return full, dict(sha256=panel.sha256, page=panel.page, figure=panel.figure, revision=panel.revision,
                      condition=panel.condition, interval_s=[max(float(p.tau[0]) for p in paths.values()), TARGET],
                      axes=rows, correlation_s=full.bias_correlation_time, prefix_correlation_s=early.bias_correlation_time)
####


def report(studies: dict[str, FitStudy], directory: Path) -> list[dict]:
    """Retain failures and loadable whole-device alternatives separately. Return panel-axis diagnostics."""
    figures = verify_paths()
    later, metrics, trials = [], [], {}
    for device, study in sorted(studies.items()):
        doc = study.document
        if not doc:
            raise ValueError("Cannot extend a withheld fit")
        ####
        later.extend(later_readings(device, study, doc))
        panels, fields = {}, {}
        for sensor, field in FIELDS.items():
            sources = [p for p in figures if device in p.devices and p.sensor == sensor]
            if not sources:
                continue
            ####
            panel, = sources
            result = challenge(device, panel, getattr(doc, field), study)
            if result:
                fields[field], panels[sensor] = result
            ####
        ####
        if not panels:
            continue
        ####
        checks = [r for p in panels.values() for r in p["axes"].values()]
        if len(checks) != 6:
            outcome = "incomplete coverage"
        elif any(r["full_failures"] for r in checks):
            outcome = "failed full path"
        elif any(r["withheld_peak"] > LOG_TOLERANCE for r in checks):
            outcome = "failed final interval"
        elif all(r["previous_peak"] <= LOG_TOLERANCE for r in checks):
            outcome = "no replacement needed"
        else:
            outcome = "experimental comparison"
        ####
        item: dict = dict(outcome=outcome, panels=panels, document=None, document_sha256=None, physical_run_limit_s=None)
        if outcome == "experimental comparison":
            title = device + " · 25 °C figure through 14,400 s · experimental"
            metadata = doc.metadata.model_copy(update=dict(active=False, revision=title, tags=("path_fit", "unqualified_run")))
            revised = doc.model_copy(update=dict(model_name=title, metadata=metadata, **fields))
            intervals = {sensor: (panel["interval_s"][0], TARGET) for sensor, panel in panels.items()}
            raw = diagnostic_bytes(revised.model_dump(mode="json"))
            item.update(document=f"four_hour/{device}.json", document_sha256=sha256(raw).hexdigest(),
                        simulation=simulate(device, revised, intervals))
            (directory / "four_hour").mkdir(exist_ok=True)
            (directory / item["document"]).write_bytes(raw)
        ####
        trials[device] = item
        for sensor, data in panels.items():
            for a, row in data["axes"].items():
                metrics.append(dict(
                    device=device, sensor=sensor, axis=a, sha256=data["sha256"], page=data["page"], figure=data["figure"],
                    outcome=outcome, document=item["document"], document_sha256=item["document_sha256"],
                    physical_run_limit_s=None, **{k: v for k, v in row.items() if not isinstance(v, (list, dict))},
                    full_failures=" | ".join(row["full_failures"]),
                ))
            ####
        ####
    ####
    for name, rows in (("later_readings", later), ("four_hour", metrics)):
        if rows:
            (directory / f"{name}.csv").write_text(csv_text(rows), encoding="utf-8")
        ####
    ####
    (directory / "four_hour.json").write_bytes(diagnostic_bytes(trials))
    return metrics
####


def reading_guide(rows: list[dict]) -> str:
    """Describe one reported outcome per hardware identity, counting shared figures explicitly."""
    if not rows:
        return ""
    ####
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(r["device"], []).append(r)
    ####
    lines = []
    for device, checks in groups.items():
        file = checks[0]["document"]
        name = f"[{device}]({file})" if file else device
        errors = [max(r[k] for r in checks) for k in ("previous_peak", "peak", "withheld_peak")]
        cells = " | ".join(f"{v:.3f}" for v in errors)
        lines.append(f"| {name} | {len(checks)} | {cells} | {checks[0]['outcome']} |")
    ####
    table = "\n".join(lines)
    failed = sum(r["withheld_peak"] > LOG_TOLERANCE for r in rows)
    misses = sum(r["previous_peak"] > LOG_TOLERANCE for r in rows)
    accepted = sum(not r["full_failures"] for r in rows)
    return f"""## Which predictions hold up past the fit interval?

[Later readings](later_readings.csv) checks each model above once, at 4, 8, 12
and 24 hours of averaging. Each ratio divides the reading by the prediction.
Extrapolation has its own column. A blank ratio means the source or the fit
does not cover that check. A reading near the edge of a plotted line can
move outside the requested time within the digitization uncertainty.

For ADIS, {len(rows)} device-axis traces have a PDF path reaching four hours on
the complete sensor triad. Some variants share the same printed path. The
original figure models miss the tolerance on {misses} of those traces after
their fitted intervals. A new fit using the complete path passes on {accepted}.
When the final 0.1 decade is withheld, {failed} forecasts miss that interval.

Maximum absolute log₁₀ errors below refer to the previous model on the
later portion, the refit over the full path and a separate forecast on the
withheld portion. The central-line limit is 0.15. A link requires six
covered axes, a miss by the previous model and passing full and withheld
screens. All linked models are experimental. The two ADIS16475 variants
share their accelerometer figure. One gyro axis on ADIS16475-1 is
sensitive to reading resolution.

| Device | Axes | Previous | Refit | Forecast | Decision |
| --- | ---: | ---: | ---: | ---: | --- |
{table}

[Per-axis checks](four_hour.csv) and [parameters and simulation](four_hour.json)
retain failures too. These tests concern a printed curve at 25 °C. No elapsed
run length follows from them.

"""
####
