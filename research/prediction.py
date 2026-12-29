"""Source-blocked and forward tests. Run python -m research.prediction with SciPy."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
from pathlib import Path
from typing import Final
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np

from imu_catalog.qualification.analytical import prediction
from imu_catalog.qualification import ModelGuide, RunScenario, model_guide
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from imu_catalog.qualification.transitions import density_covariance
from research.acceptance import LOCK
from research.archives import inventory
from research.allan.ledger import csv_text
from research.allan.validation.forecast import Experiment, Forecast, Retrospective, Sensor, Transfer, export_experiment
from research.allan.validation.forecast_scores import Pair, Score, Summary, pair_checks, scores, summaries
from research.allan.validation.holdout import generate, source_group
from research.allan.validation.panels import checks
from research.allan.validation.drift import audit as drift_audit
from research.allan.validation.events import export as export_event
from research.allan.validation.field import study as field_study
from research.allan.validation.stream_fits import StreamSummary, forecast_streams, summary as stream_summary
from research.allan.validation.stream_limits import sensitivity
from research.bundle import _put
from research.ingestion import Review, review

from research.run_export import CsvRow

__all__ = ["ChannelReport", "build", "overview", "retrospective", "review_targets", "transfer_review"]

OUTPUT: Final = Path("artifacts/catalog-review/prediction")


def retrospective(data: Experiment, checked: Review) -> Experiment:
    """Return a separate comparison while preserving every blind forecast and exclusion."""
    comparisons = []
    for fold in data.traces:
        trace = fold.trace
        f = trace.inputs
        profile = checked.profiles[f.device, "nominal"]
        configs = {"configured": profile.model.config}
        for role in profile.comparison.growth_roles():
            case = profile.comparison.opt_in[role]
            if not isinstance(case, RunScenario):
                raise ValueError("Expected a duration comparison")
            ####
            configs[role] = case.config
        ####
        methods = dict(fold.methods)
        incomparable = list(fold.incomparable)
        times = tuple(p.t for p in trace.points)
        for role, config in configs.items():
            pred = prediction(config, f.sensor, f.axis, times)
            if not pred:
                incomparable.append(role)
                continue
            ####
            method = "review_configured" if role == "configured" else "review_extended"
            if method in methods:
                raise ValueError("Ambiguous retrospective comparison")
            ####
            methods[method] = Forecast(
                times_s=times, prediction_si=pred, basis=Retrospective(
                    role=role, base_sha256=profile.model.config_sha256,
                    config_sha256=sha256(config.model_dump_json().encode()).hexdigest(),
                ),
            )
        ####
        comparisons.append(replace(fold, methods=methods, incomparable=tuple(incomparable)))
    ####
    return replace(data, traces=tuple(comparisons))
####


def _aggregate(samples: tuple[Score, ...], label: str) -> CsvRow:
    """Return prefixed counts and agreement columns. Leave unobserved comparisons empty."""
    metrics = [r.metrics for r in samples]
    return {
        label + "_axes": "".join(sorted(r.inputs.axis for r in samples)) or None,
        label + "_worst_factor": max((m.max_factor for m in metrics), default=None),
        label + "_close_traces": sum(m.robust_close for m in metrics) if metrics else None,
        label + "_count": sum(m.count for m in metrics) if metrics else None,
        label + "_under_1_5x": sum(m.under_1_5x for m in metrics) if metrics else None,
        label + "_over_1_5x": sum(m.over_1_5x for m in metrics) if metrics else None,
        label + "_under_2x": sum(m.under_2x for m in metrics) if metrics else None,
        label + "_over_2x": sum(m.over_2x for m in metrics) if metrics else None,
    }
####


@dataclass(frozen=True, slots=True, kw_only=True)
class ChannelReport:
    """Retrospective evidence for one hardware channel, including channels with no late readings."""

    device: str
    sensor: Sensor
    manufacturer: str
    guide: ModelGuide
    selected: tuple[Score, ...]
    extended: tuple[Score, ...]
    joint: tuple[Pair, ...]

    @property
    def primary_group(self) -> str | None:
        """Return the shared document grouping only for eligible primary evidence."""
        figure = (self.guide.gyro if self.sensor == "gyro" else self.guide.accel).figure
        return source_group(self.device) if figure and not figure.provisional else None
    ####

    def row(self) -> CsvRow:
        """Flatten the primary evidence, paired comparisons and assumptions into review.csv columns."""
        guide = self.guide
        sensor, name = self.sensor, self.device
        growth = guide.extended
        if growth is None:
            raise ValueError(f"Missing drift sensitivity for {name}")
        ####
        channel = guide.gyro if sensor == "gyro" else guide.accel
        terms = guide.coverage.gyro_terms if sensor == "gyro" else guide.coverage.accel_terms
        selected, extended, joint = self.selected, self.extended, self.joint
        base = guide.selected.config
        white_changed = not np.array_equal(
            density_covariance(growth.config.gyroscope if sensor == "gyro" else growth.config.accelerometer),
            density_covariance(base.gyroscope if sensor == "gyro" else base.accelerometer),
        )
        figure = channel.figure
        axes = {row.inputs.axis for row in selected}
        if selected:
            status = "late readings" if axes == set("XYZ") else "partial late readings"
        elif not figure:
            status = "no primary figure"
        elif figure.provisional:
            status = "provisional"
        else:
            status = "no eligible late readings"
        ####
        return dict(
            device=name,
            manufacturer=self.manufacturer,
            family=guide.instrument.family,
            sensor=sensor,
            technology=guide.instrument.gyro if sensor == "gyro" else guide.instrument.accel,
            grade=guide.instrument.grade,
            packaging=guide.instrument.packaging,
            basis=guide.coverage.short_basis,
            source_device=guide.coverage.source_device,
            configuration_sha256=channel.review.config_sha256,
            selected_terms=" | ".join(terms),
            primary_status=status,
            primary_group=self.primary_group,
            source_url=figure.url if figure else None,
            source_sha256=figure.source_sha256 if figure else None,
            source_record_s=channel.horizon.source_record_s if figure else None,
            separate_panels=len(channel.repeats),
            primary_first_s=min(t.tau_s[0] for t in figure.axes.values()) if figure else None,
            primary_last_s=max(t.tau_s[-1] for t in figure.axes.values()) if figure else None,
            last_used_late_s=max((r.metrics.last_s for r in selected), default=None),
            **_aggregate(selected, "selected"),
            **_aggregate(extended, "extended"),
            paired_count=len(joint) or None,
            paired_both_low=sum(p.direction == "both low" for p in joint) if joint else None,
            paired_both_high=sum(p.direction == "both high" for p in joint) if joint else None,
            paired_outside_tolerance=sum(p.outside_tolerance for p in joint) if joint else None,
            extended_kind=growth.kind,
            extended_sha256=sha256(growth.config.model_dump_json().encode()).hexdigest(),
            extended_changes_white=white_changed,
            extended_source=growth.source,
            extended_limitation=growth.warning,
            physical_run_limit_s=guide.coverage.physical_run_limit_s,
        )
    ####
####


def review_targets(checked: Review, rows: list[Score], pairs: list[Pair]) -> list[ChannelReport]:
    """Keep one report per physical device and channel, including the ones without scoreable data."""
    late: dict[tuple[str, str, str], list[Score]] = defaultdict(list)
    for row in rows:
        if row.band == "7200_to_86400" and row.retrospective:
            late[row.inputs.device, row.inputs.sensor, row.method].append(row)
        ####
    ####
    compared: dict[tuple[str, str], list[Pair]] = defaultdict(list)
    for reading in pairs:
        if reading.pair == "catalog":
            compared[reading.device, reading.sensor].append(reading)
        ####
    ####
    reports = []
    for (name, profile), record in sorted(checked.profiles.items()):
        if profile != "nominal" or record.comparison.decision == "reference":
            continue
        ####
        guide = model_guide(name)
        for sensor in ("gyro", "accel"):
            reports.append(ChannelReport(
                device=name, sensor=sensor, manufacturer=record.identity.manufacturer, guide=guide,
                selected=tuple(late[name, sensor, "review_configured"]),
                extended=tuple(late[name, sensor, "review_extended"]),
                joint=tuple(compared[name, sensor]),
            ))
        ####
    ####
    return reports
####


def transfer_review(rows: list[Score]) -> list[CsvRow]:
    """Return CSV rows stratified by method, family when applicable, and documented instrument class."""
    strata: dict[tuple[str, str | None, str, str | None, str | None, str], list[Score]] = defaultdict(list)
    for row in rows:
        basis, f = row.forecast.basis, row.inputs
        if row.band != "7200_to_86400" or not isinstance(basis, Transfer):
            continue
        ####
        key = (
            row.method, f.instrument.family if basis.pool == "family" else None,
            f.sensor, f.technology, f.instrument.grade, f.instrument.packaging,
        )
        strata[key].append(row)
    ####
    result = []
    for key, samples in sorted(strata.items(), key=lambda item: str(item[0])):
        method, family, sensor, technology, grade, packaging = key
        report = next(s for s in summaries(samples) if s.sensor == sensor)
        donors: set[str] = set()
        beyond = 0
        for row in samples:
            if not isinstance(row.forecast.basis, Transfer) or row.beyond_all_donors is None:
                raise ValueError("Missing donor time coverage")
            ####
            donors.update(row.forecast.basis.donors)
            beyond += row.beyond_all_donors
        ####
        result.append(
            dict(
                family=family, technology=technology, grade=grade, packaging=packaging,
                target_blocks=" | ".join(sorted({row.inputs.group for row in samples})),
                donor_blocks=" | ".join(sorted(donors)), beyond_all_donors=beyond, **asdict(report),
            )
        )
    ####
    return result
####


def overview(channels: list[ChannelReport], table: list[Summary], field_results: list[StreamSummary]) -> str:
    """Build a reading guide from the same observations and units as the CSV exports."""
    available = [r for r in channels if r.selected]
    late = {r.method: r for r in table if r.sensor == "both" and r.band == "7200_to_86400"}
    lines = [
        "# Does the model predict later Allan readings?",
        "",
        f"{len(available)} of {len(channels)} nominal device channels have eligible primary readings at averaging times "
        f"of at least two hours. These cover {len({r.device for r in available})} devices in "
        f"{len({r.primary_group for r in available})} source groups. A shared drawing can describe several variants.",
        "",
        "Use review.csv to look up a device and sensor. Blank error counts mean the comparison is unavailable. "
        "Separate studies are in panels.csv. Only physical run evidence can establish accuracy over elapsed time.",
        "Use archive_register.csv for original and recovery links by edition. "
        "archive_needed.csv lists pending work across the catalog, including supporting references.",
        "",
        "The selected model and growth test are two assumptions. In the late comparison, both are below "
        f"{sum(p.direction == 'both low' for r in channels for p in r.joint)} readings and both are above "
        f"{sum(p.direction == 'both high' for r in channels for p in r.joint)}. For "
        f"{sum(p.outside_tolerance for r in channels for p in r.joint)} readings the gap also exceeds ±0.15 log₁₀ decades. "
        "See pair-checks.csv for the actual values. Neither pair is a confidence interval.",
        "",
        "## Which predictions miss by more than a factor of two?",
        "",
        "Low and high count individual readings after allowing the most favorable source values. "
        "RMS weights source groups equally. A good retrospective fit can reuse the measurements it explains.",
        "",
        "| Test at τ ≥ 2 h | Readings | Low | High | Log₁₀ RMS |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for key, label in (
        ("review_configured", "Selected nominal · retrospective"),
        ("review_extended", "Growth test · retrospective"),
        ("prefix_100_FR", "Fit flicker and walk through 100 s"),
        ("prefix_1000_FR", "Fit flicker and walk through 1,000 s"),
        ("prefix_1000_F", "Fit flicker alone through 1,000 s"),
        ("family_stability_4", "Other source in the same family · scaled by stability"),
        ("class_stability_4", "Other family in the same class · scaled by stability"),
    ):
        if key in late:
            r = late[key]
            lines.append(
                f"| {label} | {r.observations} | {r.under_2x_count} | {r.over_2x_count} | {r.rms_decades:.3f} |"
            )
        ####
    ####
    lines.extend(
        [
            "",
            "The forward and transfer tests fix the selected short-term coefficient. Transfers allow a fourfold "
            "difference in that coefficient and can have different target populations. A published stability scale "
            "can summarize the same curve. Compare methods only on common targets.",
            "",
            "## Where are the late readings?",
            "",
            "Counts show devices with at least one eligible reading from two hours of averaging onward. "
            "A zero leaves the hardware question open. Catalog grade is a grouping aid.",
            "",
            "| Manufacturer | Family | Grade | Devices | Gyro | Acceleration |",
            "| --- | --- | --- | ---: | ---: | ---: |",
        ]
    )
    groups: dict[tuple[str, str, str], list[ChannelReport]] = defaultdict(list)
    for r in channels:
        groups[r.manufacturer, r.guide.instrument.family, r.guide.instrument.grade or "Unspecified"].append(r)
    ####
    for (make, family, grade), rows in sorted(groups.items()):
        devices = len({r.device for r in rows})
        gyro, accel = (sum(bool(r.selected) for r in rows if r.sensor == s) for s in ("gyro", "accel"))
        lines.append(f"| {make} | {family} | {grade} | {devices} | {gyro} | {accel} |")
    ####
    lines.extend(
        [
            "",
            "See methods.md for units, exclusions, the walk test and conditions for model changes. "
            "The extended configurations are sensitivity examples. They supply no expected error bound.",
            "",
            "## What do the other instruments tell us?",
            "",
            "Read field-notes.md alongside field-checks.csv. These comparisons retain different sampling rates, "
            "unknown Honeywell suffixes and unresolved recording conditions. They are excluded from the primary totals. "
            "The ADIS step test in event-test.json examines a possible recording artifact. "
            "ring-laser.csv tests projected angle and velocity over 2 to 24 hours using generated data.",
            "",
            "For the effect of model choice, join field-limits.csv to field-projections.csv by stream, sensor, "
            "axis, training cutoff and comparison factor. The walk limits use every source averaging time. "
            "These sensitivity tests reuse the observations and cannot supply a physical run limit.",
            "",
            "### Can early readings predict later averaging times?",
            "",
            "Count each Boxi axis once, excluding the ADIS recording with a possible level change. "
            "Low and high count axes with at least one miss by a factor greater than two at whole-second "
            "averaging times from 100 through 999 s. Axes and averaging bins share a recording. "
            "The deposited maxima already use later readings and serve only as a retrospective comparison.",
            "",
            "| Model | Fit below (s) | Axes | Low | High | Median log₁₀ RMS |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    labels = {"configured":"Catalog nominal", "growth":"Growth comparison", "reported_maxima":"Deposited maxima"}
    for row in field_results:
        name = labels.get(row.method, row.terms)
        cutoff = f"{row.train_before_s:g}" if row.train_before_s else "—"
        lines.append(f"| {name} | {cutoff} | {row.axes} | {row.under_2x_axes} | "
                     f"{row.over_2x_axes} | {row.median_rms_decades:.3f} |")
    ####
    lines.extend(["", "N denotes white noise, F finite-band flicker, G stationary drift and R bias diffusion. "
                  "See field-forecasts.csv for the per-axis coefficients, conditions and errors. "
                  "These tests do not establish a safe elapsed duration or choose a preferred hardware profile."])
    return "\n".join(lines) + "\n"
####




def build(destination: Path = OUTPUT) -> Path:
    """Recheck accepted inputs and write forecasts, their scores and channel dispositions."""
    checked = review()
    data = retrospective(generate(), checked)
    protocol = dict(
        version=1,
        intake_sha256=sha256(LOCK.read_bytes()).hexdigest(),
        time_basis="All times in seconds. Test points use original Allan averaging times, up to 24 h and at most half the reported record.",
        comparison_tolerance_decades=LOG_TOLERANCE,
        intervals="Use all source and reading margins for robust agreement and the most favorable limits for clear misses.",
        aggregation="Counts include all observations, including reused drawings. Fractions average per-trace rates within each source block and then average blocks equally.",
        sign="log10(prediction / observed deviation). Negative means underprediction.",
        basis="Fixed catalog white coefficient unless N is fitted. F uses a 16-mode 1–10,000 s bank. "
        "R is bias diffusion. G is stationary Gauss–Markov bias. Amplitudes are SI.",
        units=dict(
            t="s",
            gyro="rad/s",
            accel="m/s²",
            n="channel unit per √Hz",
            f="channel unit",
            r="channel unit per √s",
            g="channel unit",
            correlation_s="s",
        ),
        applicability="Allan averaging time only. Conditional on the catalog input. Shared panels are grouped. "
        "Tabulated stability may summarize the target figure. Review cases may use all target readings.",
        physical_run_limit_s=None,
    )
    rows = scores(data)
    pairs = pair_checks(data)
    channels = review_targets(checked, rows, pairs)
    table = summaries(rows)
    field = field_study()
    forecasts = forecast_streams(field.sources)
    field_results = stream_summary(forecasts)
    screening = sensitivity(forecasts)
    # The evidence export keeps the primary ADIS test at its root.
    reports = {case.stream: export_event(case) for case in field.events}
    event_report = {**reports.pop("adis"), "other_streams": reports}
    links = inventory(checked)
    files = {
        "archive_register.csv": links.csv().decode(),
        "archive_needed.csv": links.csv(pending=True).decode(),
        "README.md": overview(channels, table, field_results),
        "methods.md": Path(__file__).with_name("allan").joinpath("docs/prediction.md").read_text(encoding="utf-8"),
        "predictions.json": json.dumps({**export_experiment(data), "protocol": protocol}, allow_nan=False, indent=2) + "\n",
        "trace-errors.csv": csv_text([r.row() for r in rows]),
        "pair-checks.csv": csv_text([asdict(p) for p in pairs]),
        "summary.csv": csv_text([asdict(s) for s in table]),
        "panels.csv": csv_text(checks()),
        "field-notes.md": Path(__file__).with_name("allan").joinpath("docs/independent.md").read_text(encoding="utf-8"),
        "field-sources.json": json.dumps(
            field.sources.model_dump(mode="json", exclude_unset=True), allow_nan=False, indent=2
        ) + "\n",
        "event-test.json": json.dumps(event_report, allow_nan=False, indent=2) + "\n",
        "field-checks.csv": csv_text([r.row() for r in field.comparison.scores]),
        "field-forecasts.csv": csv_text([r.row() for r in forecasts]),
        "field-summary.csv": csv_text([asdict(r) for r in field_results]),
        "field-limits.csv": csv_text(screening.limits),
        "field-projections.csv": csv_text(screening.projections),
        "field-points.csv": csv_text([r.row() for r in field.comparison.paired]),
        "ring-laser.csv": csv_text([r.row() for r in field.projections]),
        "walk-ranges.csv": csv_text(drift_audit(data, checked)),
        "review.csv": csv_text([r.row() for r in channels]),
        "transfer.csv": csv_text(transfer_review(rows)),
    }
    destination.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination) as temp:
        pending = Path(temp) / "prediction.zip"
        with ZipFile(pending, "w") as archive:
            for name, content in files.items():
                payload = content.encode()
                _put(archive, name, payload)
                (Path(temp) / name).write_bytes(payload)
            ####
        ####
        for name in files:
            (Path(temp) / name).replace(destination / name)
        ####
        pending.replace(destination / "prediction.zip")
    ####
    return destination
####




if __name__ == "__main__":
    print(build())
####
