"""Run the evidence and long-duration simulation checks together without promoting any model."""

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Final
from shutil import copytree
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from zlib import crc32

import numpy as np

from examples.qualification.horizon import RUNS, WINDOWS, simulate_window
from imu_catalog.qualification import RunScenario
from imu_catalog.qualification.comparison import LOG_TOLERANCE
from research import archives, ingestion, run_review
from research.allan.ledger import csv_text
from research.allan.models.reviewed import library, review_file
from research.allan.validation.tail_results import AxisAssessment, ProfileAssessment, TailReport
from research.allan.validation import bmi088, continuation, honeywell, secondary, tails, turns
from research.allan.validation.family_transfer import challenge, family_floors
from research.allan.models.long_window import simulations
from research.bundle import _put
from research.contracts import ModelQualification
from research.records import diagnostic_bytes
from research.run_export import CsvRow, agreement_row, decision_row, replay_row
from research.run_review import Projection, Replay, WindowKey

__all__ = ["HOURS", "OUTPUT", "Settings", "device_index", "figure_status", "isolation_table",
           "publish", "report", "summary_text", "verify_block"]

OUTPUT: Final = Path("artifacts/research/characterization")
HOURS: Final = (2, 4, 8, 12, 24)


@dataclass(frozen=True, slots=True, kw_only=True)
class Settings:
    """Elapsed hours for the report and realizations for the independent board scatter study."""

    hours: tuple[int, ...] = HOURS
    board_runs: int = bmi088.RECORD_RUNS

    def __post_init__(self) -> None:
        """Keep both endpoint comparisons and require a positive ensemble size."""
        if (not isinstance(self.hours, tuple) or not {2, 24}.issubset(self.hours)
                or any(type(h) is not int or h not in HOURS for h in self.hours)
                or self.hours != tuple(sorted(set(self.hours)))):
            raise ValueError("Expected ordered, distinct catalog windows including 2 and 24 hours")
        ####
        if type(self.board_runs) is not int or self.board_runs < 2:
            raise ValueError("At least two board realizations are required")
        ####
    ####
####


def verify_block(record: ModelQualification, rows: Sequence[Projection]) -> tuple[Replay, ...]:
    """Replay one sensor, role and duration. Return the three XYZ checks in input order and SI units."""
    if not rows:
        raise ValueError("Missing XYZ projections")
    ####
    key = rows[0].key
    if (key.device != record.identity.device or key.profile != record.identity.profile
            or [row.axis for row in rows] != list("XYZ") or any(row.key != key for row in rows)):
        raise ValueError(f"Inconsistent XYZ projection for {key}")
    ####
    model = record.model.config
    if key.role != "configured":
        option = record.comparison.opt_in[key.role]
        if not isinstance(option, RunScenario):
            raise ValueError("Only elapsed-time scenarios can be replayed")
        ####
        model = option.config
    ####
    seed = crc32("/".join(map(str, key)).encode())
    dt = record.model.sample_period_s
    channel = model.gyroscope if key.sensor == "gyro" else model.accelerometer
    block = simulate_window(channel, dt, round(key.requested_s / dt), np.random.default_rng(seed))
    result = []
    for i, row in enumerate(rows):
        if row.elapsed_s != block.tau_s or row.native_samples != block.native_samples:
            raise ValueError(f"Wrong native grid for {key}")
        ####
        if not (np.isclose(row.allan_deviation, block.allan_deviation[i], rtol=1e-12, atol=0)
                and np.isclose(row.integral_sigma, block.integral_sigma[i], rtol=1e-12, atol=0)):
            raise ValueError(f"Projection mismatch for {key} on {row.axis}")
        ####
        result.append(Replay(
            projection=row, simulation_seed=seed, runs=RUNS, blocks_per_run=WINDOWS,
            simulated_record_s=block.record_s, allan_ensemble_rms=block.rms[0][i],
            integral_ensemble_rms=block.rms[1][i],
        ))
    ####
    return tuple(result)
####


def figure_status(rows: Sequence[Projection]) -> Counter[str]:
    """Count checks by evidence status for one complete six-axis model window."""
    if len(rows) != 6 or {(r.key.sensor, r.axis) for r in rows} != {
        (s, a) for s in ("gyro", "accel") for a in "XYZ"
    } or len({(r.key.device, r.key.profile, r.key.role, r.key.requested_s) for r in rows}) != 1:
        raise ValueError("Missing, mixed or duplicated channels")
    ####
    return Counter(row.figure_status for row in rows)
####


def _residual_row(row: bmi088.ResidualCheck) -> CsvRow:
    """Flatten residual metrics and candidate times into the original diagnostic CSV columns."""
    fields = asdict(row)
    fields.update(fields.pop("residuals"))
    fields["comparable_grid_s"] = " | ".join(format(t, ".8g") for t in row.comparable_grid_s)
    return fields
####


def report(checked: ingestion.Review, directory: Path, *, settings: Settings = Settings()) -> None:
    """Write one census, full replay rows, trace links and separate cross-study diagnostics."""
    reviewed = run_review.audit(checked)
    links = archives.inventory(checked)
    fits = library()
    groups: dict[WindowKey, list[Projection]] = defaultdict(list)
    requests = {h * 3600 for h in settings.hours}
    for row in reviewed.projections:
        if row.key.requested_s in requests:
            groups[row.key].append(row)
        ####
    ####
    census: list[CsvRow] = []
    replay: list[Replay] = []
    for decision in reviewed.decisions:
        key = decision.key
        record = decision.record
        family = record.identity.family
        pending = [r for r in links.sources(key) if r["action"]]
        context = fits.context(key[0], family)
        summary = dict(
            decision_row(decision), pending_sources=len(pending), figure_context=context,
            gyro_source=record.evidence.curves["gyro"], accel_source=record.evidence.curves["accel"],
        )
        for h in settings.hours:
            options = []
            for role in ("configured", *sorted(record.comparison.opt_in)):
                if role != "configured" and not isinstance(record.comparison.opt_in[role], RunScenario):
                    continue
                ####
                pair = (WindowKey(*key, role, "gyro", h * 3600), WindowKey(*key, role, "accel", h * 3600))
                if role != "configured" and not any(k in groups for k in pair):
                    continue
                ####
                if not all(k in groups for k in pair):
                    raise ValueError(f"Incomplete projection for {key} {role} at {h} h")
                ####
                axis_rows = [row for k in pair for row in verify_block(record, groups.pop(k))]
                replay.extend(axis_rows)
                counts = figure_status([r.projection for r in axis_rows])
                status = " | ".join(f"{n} {label}" for label, n in sorted(counts.items()))
                if role == "configured":
                    summary[f"configured_allan_{h}h"] = status
                else:
                    options.append(f"{role} · {status}")
                ####
            ####
            summary[f"optional_allan_{h}h"] = " / ".join(options)
        ####
        census.append(summary)
    ####
    if groups:
        raise ValueError("Unreviewed projection")
    ####
    if len(census) != len(checked.profiles) or {(r["device"], r["profile"]) for r in census} != checked.profiles.keys():
        raise ValueError("Incomplete characterization inventory")
    ####
    transfer = challenge({name: list(group.devices) for name, group in checked.families.items()})
    bounds = family_floors(checked.profiles)
    simulated = simulations(fits.windows)
    directory.mkdir(parents=True, exist_ok=True)
    analysis = tails.report(reviewed, fits, directory)
    later = continuation.report(analysis.studies, directory)
    affected = {(r.device, r.profile): r for r in analysis.results}
    for row, decision in zip(census, reviewed.decisions, strict=True):
        result = affected.get(decision.key)
        row.update(
            experimental_figure_fit=result.alternative if result else None,
            retrospective_2h=result.full_summary if result else None,
            earlier_fit_2h=result.earlier_summary if result else None,
            figure_document=result.document if result else None,
        )
    ####
    grades = honeywell.report(checked.profiles, replay, settings.hours, directory)
    studies = secondary.compare(checked.profiles, fits.windows)
    shapes = [asdict(row) | {"processes": " | ".join(row.processes)}
              for record in checked.profiles.values() for row in turns.curves(record)]
    (directory / "curve_shapes.csv").write_text(csv_text(shapes), encoding="utf-8")
    readings = list(bmi088.board_readings())
    (directory / "bmi088.csv").write_text(csv_text([asdict(row) for row in readings]), encoding="utf-8")
    (directory / "bmi088_residuals.csv").write_text(csv_text([_residual_row(r) for r in bmi088.board_residuals()]), encoding="utf-8")
    records = bmi088.record_scatter(readings, runs=settings.board_runs)
    (directory / "bmi088_records.csv").write_text(csv_text([asdict(row) for row in records]), encoding="utf-8")
    (directory / "secondary.csv").write_text(csv_text([asdict(r) for r in studies]), encoding="utf-8")
    for name, data in (
        ("offerings", census),
        ("replay", [replay_row(row) for row in replay]),
        ("figures", [agreement_row(row) for row in reviewed.agreement]),
    ):
        (directory / f"{name}.csv").write_text(csv_text(data), encoding="utf-8")
    ####
    (directory / "family_floors.csv").write_text(csv_text(bounds), encoding="utf-8")
    (directory / "long_window.json").write_bytes(diagnostic_bytes(review_file("long_window.json")))
    (directory / "fit_simulations.json").write_bytes(diagnostic_bytes(simulated))
    (directory / "cross_study.json").write_bytes(diagnostic_bytes(transfer))
    (directory / "archive_register.csv").write_bytes(links.csv())
    (directory / "archive_needed.csv").write_bytes(links.csv(pending=True))
    print(f"{len(census)} profiles · {len(replay)} axis checks · {len(transfer)} family transfers")
    (directory / "README.md").write_text(summary_text(analysis, grades, later, settings=settings), encoding="utf-8")
####


def device_index(results: Sequence[ProfileAssessment]) -> str:
    """Show both tests once per shared document. Keep each original profile in the CSV."""
    signatures, counts = {}, Counter()
    for result in results:
        device = result.device
        counts[device] += 1
        full = [r.full_check for r in result.axes]
        early = [r.earlier_check for r in result.axes]
        signature = (result.document, result.document_sha256, result.alternative, full, early)
        if signatures.setdefault(device, signature) != signature:
            raise ValueError("Different figure comparisons must be listed separately")
        ####
    ####
    table = []
    for device, (file, _, role, full, early) in sorted(signatures.items()):
        name = f"[{device}]({file})" if file else device
        table.append(
            f"| {name} | {counts[device]} | {role} | {full.count('close')} | "
            f"{early.count('close')} | {full.count('case_limit')} |"
        )
    ####
    return "\n".join(table)
####


def isolation_table(original: Sequence[AxisAssessment]) -> str:
    """Summarize the four sets of coefficients on the originally low axes only."""
    usable = [r.fit.errors for r in original if r.fit]
    if not usable:
        return "No eligible figure models."
    ####
    lines = [
        "| White input | Slow bias terms | Median late RMS (decades) |",
        "| --- | --- | ---: |",
    ]
    for white, bias, errors in (
        ("Original", "None", [r.original for r in usable]),
        ("Figure fit", "None", [r.white_only for r in usable]),
        ("Original", "Figure fit", [r.original_white_fit_bias for r in usable]),
        ("Figure fit", "Figure fit", [r.fitted for r in usable]),
    ):
        score = np.median(errors)
        lines.append(f"| {white} | {bias} | {score:.4f} |")
    ####
    return "\n".join(lines)
####


def summary_text(analysis: TailReport, grades: list[honeywell.Grade], later: list[dict],
                 *, settings: Settings = Settings()) -> str:
    """Build a portable reading guide. Count profile-axis checks separately from unique hardware."""
    results = analysis.results
    original = [r for r in analysis.axes if r.initially_low]
    boundaries = sum(bool(r.fit and r.fit.boundary and r.fit.full.status == "case_limit") for r in original)
    current = Counter(r.full_check for r in original)
    early = Counter(r.earlier_check for r in original)
    devices = {r.device for r in results}
    unchanged = sum(r.changes_white is False for r in results)
    changed = sum(r.changes_white is True for r in results)
    improved = sum(r.improved_axes == 6 for r in results)
    scored = [r.fit.errors for r in analysis.axes if r.fit]
    bias_improves = sum(r.original_white_fit_bias < r.original for r in scored)
    misses = sum(r.peak > LOG_TOLERANCE for r in scored)
    labels = {"close": "Close", "borderline": "Borderline", "underpredicts": "Low", "overpredicts": "High",
              "case_limit": "Outside screened interval"}
    order = [*labels, *sorted((current.keys() | early.keys()) - labels.keys())]
    counts = "\n".join(f"| {labels.get(s, s)} | {current[s]} | {early[s]} |" for s in order)
    families = Counter(r.family for r in grades)
    cases = Counter(r.family for r in grades if r.document)
    groups = "\n".join(
        f"| {name.upper()} | {n} | {cases[name]} | {n - cases[name]} |" for name, n in sorted(families.items())
    )
    return f"""# Long-duration IMU comparisons

## Does averaging reach a minimum?

[Curve shapes](curve_shapes.csv) separates each configured axis from any optional growth scenario.
The calculation runs from one sample to 24 h of averaging. White noise continues to average
down. A stationary bias can turn down too. An interior minimum requires the combined
curve to start rising again. A low endpoint alone tells us nothing about the best averaging
time for the hardware. Minima use the analytical crossover for white noise plus bias walk
and local log interpolation for other sampled turns.

[BMI088 readings](bmi088.csv) compares Figure 9 from Huang et al. with the 200 Hz chip
profile and the 100 Hz board coefficients in Table III. Ratios above one indicate an
underprediction in deviation. The last points admit only two whole averaging windows
in the 12 h recording. This count describes the record length and gives no independent
degrees of freedom. The separate retrospective fit below uses a shorter interval.

[Board residuals](bmi088_residuals.csv) tests what the published model misses.
Both Table III coefficients stay fixed. Each fit adds either a stationary drift
(G), a 16-pole flicker approximation from 1 to 10,000 s (F), or both. The search
minimizes the largest absolute log₁₀ deviation error across XYZ using a common
drift time per triad. Each axis retains its own Figure 9 times. Comparable grid
times are within the digitization allowance of the best peak error.

The calibration stops where ten whole windows still fit. A second pass stops at
100 windows and tests the remaining points. Only the additional terms are held
out of those later readings. Table III already used the recording. The two-hour
check uses the actual points on either side of 7,200 s. Summary factors and RMS
include the full trace, with late peak errors reported separately. These are
diagnostics, with no change to the selected model or its duration qualification.

[Simulated records](bmi088_records.csv) asks how much the result can vary over
12 h under Table III alone. Each of {settings.board_runs:,} paths per sensor retains the
bias state across exact averages of {bmi088.BLOCK_SIZE} consecutive 100 Hz samples.
For readings from 300 s onward, compare the observed/model ratio at the original
time with simulated/model ratios at the nearest block interval. Both times are
listed. The simulation advances by a whole window or one block. The paper does
not give its stride. The 2.5th and 97.5th percentiles describe pointwise spread
conditional on the model. They exclude parameter uncertainty. Differences share
samples and the two estimators use the same paths.

## What changed near two hours of averaging?

[Underprediction review](underprediction.csv) covers {len(results)} original profiles on {len(devices)} devices.
Each missed at least one reliable source bracket at 7,200 s. The table counts only the
{len(original)} original low profile-axis comparisons. Several profiles share a figure.

| Two-hour check | Full fit | Earlier calibration |
| --- | ---: | ---: |
{counts}

The full fit uses late observations. For {boundaries} checks the upper boundary is
the intersection of the published PDF stroke with 7,200 s. It is interpolated along
the stroke in plot coordinates. No later neighbor enters these checks.
The earlier calibration holds the white coefficient fixed and selects slow processes
again using data through one quarter of the final averaging time. A close match is local
to the figure. Shared panels and samples from one record are correlated.

[Axis checks](tail_axes.csv) distinguish exact PDF stroke boundaries from neighboring samples.
The centerline tolerance is a factor of about 1.41 (0.15 decades). A reading whose uncertainty can change the
decision is borderline. Late RMS uses log₁₀ deviation ratios on the same readings from
300 s within the screened interval, one per occupied quarter decade. [Original readings](tail_points.csv)
retain SI deviation, the selected profile, the figure model and its earlier forecast.
Missing predictions outside a fit interval stay blank. See [selected fits](tail_fits.json)
for the parameters and calibration details, [alternate trials](long_window.json) for
earlier rejections and [native-grid replays](tail_simulations.json) for numerical checks.

- ADIS fits apply to the 25 °C figures. ADIS16477-1 retains the earlier rejected study and
  a restricted comparison from 1 s. Check the gyro X and Y margins.
- Pulse-80 and its OEM version share a figure. Gyro comparisons exclude the unresolved
  short interval below 10 s.
- BMI088 and ICM-20948 compare separate 100 Hz board studies. The 200 Hz component
  profiles are unchanged. Neither study supplies an assembly calibration.

## What explains the improvement?

The original curves here contain only white noise in their within-run Allan variance.
The table separates the effect of changing its coefficient from the effect of adding
time-varying bias. It uses the originally low checks and the same late readings for
all four calculations. The middle rows are diagnostic calculations only.

{isolation_table(original)}

Across all {len(scored)} reviewed axes, adding the fitted bias terms while preserving
each original white coefficient reduces late RMS on {bias_improves}. This combination
still misses the 0.15-decade limit on {misses} axes somewhere in the full sampled
interval. Late agreement alone can hide an error at shorter averaging times.

## Which configuration reproduces each figure?

The figure model lowers late RMS on all six axes for {improved} profiles.
It retains the original white coefficient on every axis for {unchanged} profiles
and changes at least one coefficient for {changed}. Read the original and fitted
values in [the axis table](tail_axes.csv) before attributing a change to drift.

Each link opens one experimental model. A nominal and a density profile can
share that model. Counts below are out of six axes per device, including axes
with no two-hour coverage. The last column counts axes outside the fit interval.

| Device | Profiles | Comparison | Close with late data | Close from earlier data | Outside interval |
| --- | ---: | --- | ---: | ---: | ---: |
{device_index(results)}

{continuation.reading_guide(later)}## What does a longer Honeywell simulation assume?

| Family | Profiles | Optional extension | Noise isolation |
| --- | ---: | ---: | ---: |
{groups}

[Compare Honeywell models by grade](honeywell.md) for the 2 h and 24 h predictions
and runnable alternatives. [Profile sources](honeywell.csv) include each condition’s
source and configuration hash. [All axes](honeywell_axes.csv) compares 2, 4, 8, 12 and 24 h.
The Allan columns use averaging time. The integral columns give uncorrected angle or
velocity standard deviation after elapsed time. Ratios divide the extension by the original.
Setting independent startup error to zero retains the initial slow bias draw.

The `other_` columns test HG1700 without mean reversion and HG4930 factory
grades with stationary bias in place of another unit’s walk. For HG9900 they
use the NAVLAB processing times of 600 s for gyro bias and 1,200 s for
accelerometer bias. These sensitivity tests supply no bounds.
The grade-specific source records provide no independently
validated elapsed run length.
[Secondary studies](secondary.csv) test other units or unidentified grades. A mismatch
counts only if the reading falls outside the range for every possible sensor direction
after allowing for source resolution and tolerance. Agreement alone cannot identify a grade.

## Reproduce a case

Use the document paths and SHA-256 values in the profile and four-hour tables. With the package
installed, run this example from the extracted folder.

```python
from imu_error_model import load_profile_document

figure = load_profile_document("models/ADIS16505-1.json")
scenario = load_profile_document("extensions/hg1930ca50-standard.json")
print(figure.sample_period_s, scenario.config.gyroscope)
```

All documents are inactive. Keep the corresponding scope and assumptions with each file.
[All offerings](offerings.csv), [source links](archive_register.csv) and [recovery gaps](archive_needed.csv)
track the original profiles. [Simulation checks](replay.csv) use {RUNS} independent paths of
{WINDOWS} adjacent native-grid blocks per scale before clipping and rounding.
Numerical agreement checks the equations. Physical elapsed-time limits remain unknown.

Rebuild from the catalog checkout with `python -m research.characterization`.
"""
####


def publish(directory: Path = OUTPUT, *, settings: Settings = Settings()) -> Path:
    """Package only files from this run, excluding prior artifacts and local source caches."""
    directory.parent.mkdir(parents=True, exist_ok=True)
    destination = directory.with_suffix(".zip")
    with TemporaryDirectory(dir=directory.parent) as tmp:
        folder = Path(tmp) / "review"
        report(ingestion.review(), folder, settings=settings)
        pending = Path(tmp) / "review.zip"
        with ZipFile(pending, "w") as archive:
            for path in sorted(folder.rglob("*")):
                if path.is_file():
                    _put(archive, path.relative_to(folder).as_posix(), path.read_bytes())
                ####
            ####
        ####
        copytree(folder, directory, dirs_exist_ok=True)
        pending.replace(destination)
    ####
    return destination
####


if __name__ == "__main__":
    print(publish())
####
