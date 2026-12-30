"""Collect the offline scale review. No source binaries or unrelated prior runs are copied."""

from collections.abc import Iterator
import csv
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import posixpath
import re
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from examples.catalog_explorer import horizon_report
from examples.qualification.horizon import TIMES
from imu_catalog import catalog
from imu_catalog.qualification import EvidenceLedger, load_ledger
from research.allan.capture import bmi085_guides
from research.allan import ledger
from research.allan.validation import paired
from research.index import model_file
from research.records import MANIFEST, manifest
from research.tables import csv_export
from research.allan.capture.cells import FILE, checks, minimum_checks
from research.allan.horizons import OUT, timing_rows, write
from research.allan.capture.related import archive_rows, calibration_readings, cell_rows, family_data, pulse_readings, related_coefficients, simulation_rows

GUIDE = Path("examples/imu_profiles/scale-review.md")
# Additional local references in the supplied reading guides, plus the
# bibliography, TeX style and configuration files needed by those examples.
# A new Markdown link must never silently pull an arbitrary file into a bundle.
COMPANIONS = (
    "docs/imu_error_model.tex",
    "docs/imu_error_model_references.bib",
    "docs/imu_style.tex",
    "docs/measurement-v1.md",
    "docs/factory-providers.md",
    "examples/catalog_explorer.py",
    "examples/catalog/cases.py",
    "examples/catalog/allan.py",
    "examples/catalog/classification.py",
    "examples/catalog/data.py",
    "examples/catalog/experiments.py",
    "examples/catalog/field_studies.py",
    "examples/catalog/projection.py",
    "examples/catalog/recommendations.py",
    "examples/catalog/terms.py",
    "examples/catalog_plugin/pyproject.toml",
    "examples/catalog_plugin/lab_imu/__init__.py",
    "examples/model_plugin/lab_family.py",
    "examples/model_plugin/lab_model.py",
    "examples/model_plugin/pyproject.toml",
    "examples/independent_plugin/bench_model.py",
    "examples/independent_plugin/bench_provider.py",
    "examples/independent_plugin/pyproject.toml",
    "docs/plugins.md",
    "packages/imu-catalog/tests/test_registry_characterization.py",
    "packages/imu-error-model/README.md",
    "packages/imu-catalog/README.md",
    "examples/catalog_plugin/lab_imu/catalog.yaml",
    "examples/catalog_plugin/lab_imu/diffusion.yaml",
    "examples/catalog_plugin/lab_imu/white.yaml",
    "examples/imu_profiles/analog-devices.md",
    "examples/imu_profiles/caterpillar.md",
    "examples/imu_profiles/public_checks.json",
    "examples/imu_profiles/pulse.md",
    "examples/imu_profiles/research_links.json",
    "examples/imu_profiles/trimble.md",
    "examples/noiseless_model.py",
    "examples/qualification/qualify_catalog.py",
    "examples/qualification/source_review.py",
    "examples/studies/calibration.py",
    "examples/studies/cat_specs.py",
    "examples/studies/thermal_study.py",
    "examples/studies/bias_study.py",
    "research/__init__.py",
    "research/__main__.py",
    "research/captures.py",
    "research/benchmarks.py",
    "research/ingestion.py",
    "research/intake.py",
    "research/stages.py",
    "research/acceptance.py",
    "research/archives.py",
    "research/intake.lock",
    "research/contracts.py",
    "research/bundle.py",
    "research/run_export.py",
    "research/run_review.py",
    "research/characterization.py",
    "research/allan/models/long_window.py",
    "research/allan/models/peak.py",
    "research/allan/validation/family_transfer.py",
    "research/allan/validation/tails.py",
    "research/allan/validation/turns.py",
    "research/allan/validation/bmi088.py",
    "research/allan/validation/continuation.py",
    "research/allan/validation/honeywell.py",
    "research/allan/validation/secondary.py",
    "research/allan/models/sparse_figures.py",
    "research/allan/models/adis_paths.py",
    "examples/catalog/replay.py",
    "tests/test_catalog_characterization.py",
    "tests/test_catalog_projection.py",
    "tests/test_reviewed_fits.py",
    "research/long_runs.py",
    "research/lidar/xsens_sensitivity.py",
    "research/units.py",
    "research/reports.py",
    "research/recovery.py",
    "research/software.py",
    "research/index.py",
    "research/records.py",
    "research/tables.py",
    "research/allan/package_review.py",
    "research/allan/validation/paired.py",
    "research/allan/validation/remaining.py",
    "research/evidence/docs/bias.md",
    "research/evidence/docs/thermal.md",
    "research/allan/docs/agreement.md",
    "research/allan/docs/independent.md",
    "research/allan/docs/prediction.md",
    "packages/imu-catalog/src/imu_catalog/data/example_profiles/catalog.json",
    "packages/imu-catalog/src/imu_catalog/data/example_profiles/presentation.json",
    "packages/imu-error-model/src/imu_error_model/interfaces.py",
    "packages/imu-catalog/src/imu_catalog/qualification/analytical.py",
    "packages/imu-catalog/src/imu_catalog/qualification/classes.py",
    "packages/imu-catalog/src/imu_catalog/qualification/comparison.py",
    "packages/imu-catalog/src/imu_catalog/qualification/engineering.py",
    "packages/imu-catalog/src/imu_catalog/qualification/growth.py",
    "packages/imu-catalog/src/imu_catalog/qualification/guide.py",
    "packages/imu-catalog/src/imu_catalog/qualification/transitions.py",
    "packages/imu-catalog/src/imu_catalog/qualification/walk.py",
    "packages/imu-error-model/src/imu_error_model/measurement_v1.json",
    "tests/test_ingestion.py",
    "tests/test_archive_register.py",
    "tests/test_numerical_qualification.py",
    "tests/test_time_support.py",
)
CSV_FILES = (
    "quicklook",
    "profiles",
    "conditions",
    "scales",
    "agreement",
    "readings",
    "summary",
    "independent_checks",
    "independent_readings",
    "source_checks",
    "gyro_minima",
    "family_readings",
    "family_coefficients",
    "printed_cells",
    "thermal_markers",
    "pulse_short",
    "bias_timing",
    "bmi085_intercepts",
    "bmi085_replay",
    "case_checks",
    "case_traces",
    "case_sources",
    "simulation_inputs",
    "forecast",
    "forecast_both",
    "forecast_shared",
    "forecast_shared_both",
    "sensitivity/simulation",
    "sensitivity/window_and_band",
    "transfer",
    "transfer_summary",
    "adis16470_published",
    "adis16470_finite",
)
README = """# Catalog evidence and time scales

Open [mechanism coverage](artifacts/catalog-scales/coverage.csv),
[calibration](artifacts/catalog-scales/calibration.csv) or the
[time register](artifacts/catalog-scales/profiles.csv) in a spreadsheet.
The [research manifest](research/manifest.json) identifies the source files and readers.

Start with [families](artifacts/research/evidence/family_coverage.csv) to count hardware once.
Use [profile coverage](artifacts/research/evidence/scale_coverage.csv) to choose a short-term
input and a separate long-run test. The [decision ledger](artifacts/research/evidence/ledger.csv)
and [review guide](research/README.md) explain what each choice can support.
The [source links](artifacts/research/evidence/sources.csv)
distinguish pinned captures from unverified leads and archive calendars.
The [archive register](artifacts/research/evidence/archive_register.csv) includes
supporting citations and separate editions of reused URLs. Use the
[open requests](artifacts/research/evidence/archive_needed.csv) to find missing
copies and see which file or source still needs verification.
The [machine-readable ledger](packages/imu-catalog/src/imu_catalog/qualification/ledger.json)
records candidate changes alongside the original fit grids.

1. Open [quicklook.csv](artifacts/catalog-scales/quicklook.csv) in a spreadsheet.
   Each row describes one offering. Read the intended use and limitation before
   comparing the time columns. [Input checks](artifacts/catalog-scales/source_checks.csv)
   separate selected model inputs, donor values and reported stability.
   The [gyro minimum check](artifacts/catalog-scales/gyro_minima.csv) applies
   only to a source that explicitly defines the Allan statistic.
2. See [the review](examples/imu_profiles/scale-review.md) for what the columns mean,
   how the readings were screened, source links, family guidance and limitations.
3. Inspect [the scale summary](artifacts/catalog-scales/summary.csv), then
   [local comparisons](artifacts/catalog-scales/agreement.csv) and
   [individual readings](artifacts/catalog-scales/readings.csv). The
   [separate studies](artifacts/catalog-scales/independent_readings.csv) describe
   repeated traces and different test configurations. Shared sources do not
   establish an independent measurement per catalog suffix. Unassigned Honeywell
   [readings](artifacts/catalog-scales/family_readings.csv) and
   [coefficients](artifacts/catalog-scales/family_coefficients.csv) inform a
   separate sensitivity test. The [printed tables](research/allan/data/coefficients.json)
   preserve 146 numeric cells with units and coordinates. Both HG1700
   studies leave the instrument grade unidentified. Use [printed cells](artifacts/catalog-scales/printed_cells.csv)
   for quoted units and blank entries. The [thermal marker list](artifacts/catalog-scales/thermal_markers.csv)
   separates HG5700AA01 from a different HG1700 grade and preserves excluded positions.
   See [external models](artifacts/catalog-scales/simulation_inputs.csv) for the separate
   assumptions used in two published simulations.
   [Short-time comparisons](artifacts/research/evidence/short_windows.csv) keep the observed
   span and gaps of each trace. See [extra Pulse checks](artifacts/catalog-scales/pulse_short.csv)
   for the individual coordinates. These points share the original figures.
   The [Oxford BMI085 guide markers](artifacts/catalog-scales/bmi085_intercepts.csv)
   give a separate [100 Hz response check](artifacts/catalog-scales/bmi085_replay.csv).
   Use [the study notes](research/allan/docs/stress.md#reading-the-oxford-guides) for scope.
4. The [short runs](artifacts/qualification/results.csv) and [time projections](artifacts/horizon/summary.csv)
   test the configured model. The numerical records include the seeds, settings
   and native checks. For SI data, rate is rad/s, acceleration is m/s², angle is
   rad and velocity is m/s. Squared readings retain the printed units in the
   original-value columns. Time is in seconds unless explicitly labeled.
   The [correlation-time tests](artifacts/catalog-scales/bias_timing.csv)
   hold stationary variance fixed. Each ratio compares a test to the same
   model named in the basis column. The 1 h and 12 h assumptions are illustrative.
   Compare the [same measurements](artifacts/catalog-scales/case_checks.csv) under each
   option. [Trace details](artifacts/catalog-scales/case_traces.csv) retain observed
   changes and both model directions. [Source reuse](artifacts/catalog-scales/case_sources.csv)
   groups comparable cases by the two source files. Read [the limits](research/allan/docs/stress.md#checking-the-same-readings)
   before interpreting a match. Check the forecasts that withheld both
   neighbors with [shared](artifacts/catalog-scales/forecast_shared_both.csv) and
   [axis-specific](artifacts/catalog-scales/forecast_both.csv) coefficients.
   See [walk transitions](artifacts/research/evidence/walk_times.csv) for the four phone and
   LiDAR study profiles with no stationary process to retime.

Averaging time is the width of one Allan window. An elapsed run has a separate
error budget. None of the hardware entries has a verified elapsed run duration.
A match at a pair of plotted times does not qualify a duration or a new profile.

The [Analog Devices paths](research/allan/data/adis_paths.json) preserve curve coordinates.
Run `python -m research.allan.capture.figure_paths` with Python 3.11+, NumPy and Pydantic 2
to verify the original and endpoint tables offline. The [window readings](artifacts/catalog-scales/adis_window.csv)
identify each fit and check point. Join document hashes to the [source links](artifacts/research/evidence/sources.csv).

This is an evidence snapshot. Rebuilding the catalog requires the IMU Error Model repository.
Original publications remain external. To verify file integrity after extraction,
run `shasum -a 256 -c SHA256SUMS` from this directory or use `sha256sum -c SHA256SUMS`.
"""


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream)


def check_rows(path, expected, *columns):
    """Check identity and multiplicity, including replacement of one row by a duplicate."""
    pending = set(expected)
    for row in read_csv(path):
        key = tuple(row[k] for k in columns)
        if key not in pending:
            raise ValueError(f"{path} has unexpected or repeated row {key}")
        pending.remove(key)
    if pending:
        raise ValueError(f"{path} is missing {len(pending)} rows including {min(pending)}")


def reviewed_models() -> set[Path]:
    """Allow only the YAML inputs for actual reviewed offerings in the archive."""
    return {model_file(r).relative_to(ledger.ROOT) for r in load_ledger().reviews}


def files() -> Iterator[Path]:
    """Yield the checked generated results and the inputs needed to review them."""
    reviewed = ledger.check()
    offerings = catalog.offerings()
    pairs = [(r.device, r.profile) for r in offerings]
    channels = [(*pair, c) for pair in pairs for c in ("gyro", "accel")]
    check_rows(OUT / "quicklook.csv", pairs, "Device", "Profile")
    check_rows(Path("artifacts/qualification/results.csv"), pairs, "Device", "Profile")
    check_rows(OUT / "profiles.csv", channels, "device", "profile", "sensor")
    with TemporaryDirectory() as work:
        for name, rows in [
            ("source_checks", checks(json.loads(FILE.read_bytes()))),
            ("gyro_minima", minimum_checks()),
            ("family_readings", archive_rows(family_data())),
            ("family_coefficients", related_coefficients()),
            ("printed_cells", cell_rows()),
            ("thermal_markers", calibration_readings()),
            ("simulation_inputs", simulation_rows()),
            ("pulse_short", pulse_readings()),
            ("bias_timing", timing_rows()),
            ("bmi085_intercepts", bmi085_guides.coefficients()),
            ("bmi085_replay", bmi085_guides.comparison()),
            *paired.tables().items(),
        ]:
            path = Path(work) / (name + ".csv")
            write(list(rows), path)
            if path.read_bytes() != (OUT / path.name).read_bytes():
                raise ValueError(f"Regenerate the source review for {name}")
    check_rows(OUT / "summary.csv", [(str(t),) for t in TIMES], "averaging_s")
    check_rows(OUT / "agreement.csv", ((*k, str(t)) for k in pairs for t in TIMES), "device", "profile", "averaging_s")
    check_rows(
        OUT / "scales.csv",
        ((*k, axis, str(t)) for k in channels for axis in "XYZ" for t in TIMES),
        "device",
        "profile",
        "sensor",
        "axis",
        "requested_s",
    )
    if (OUT / "profiles.csv").read_bytes() != csv_export("horizons"):
        raise ValueError("Regenerate the per-profile register")

    for r in offerings:
        p = catalog[r.device].resolve(r.profile, seed=117 if r.requires_seed else None)
        file = f"{r.device}-{r.profile}.json"
        short = Path("artifacts/qualification") / file
        run = json.loads(short.read_bytes())
        if (
            (run["device"], run["profile"]) != (r.device, r.profile)
            or run["config"] != p.config.model_dump(mode="json")
            or run["period_s"] != p.sample_period_s
        ):
            raise ValueError(f"Stale numerical qualification for {file}")
        report = horizon_report(r, p)
        if not report:
            raise ValueError(f"Stale horizon simulation for {file}")
        # The figure model is continuous. Native block statistics have a separate field.
        row = reviewed.review(r.device, r.profile)
        if row.decision == "experimental" and not report.get("long_fit"):
            raise ValueError(f"Rebuild research.allan.long_profiles before packaging {file}")
        for sensor in ("gyro", "accel"):
            curve = getattr(row, sensor).projection
            windows = report["windows"][sensor]
            ledger.compare(list(curve.tau_s), [w["tau_s"] for w in windows], file)
            for j, axis in enumerate("XYZ"):
                ledger.compare(list(curve.deviation(axis)), [w["continuous_deviation"][j] for w in windows], file)
        yield short
        yield Path("artifacts/horizon") / file

    for name in CSV_FILES:
        yield OUT / f"{name}.csv"
    forecast_key = ("device", "profile", "averaging_s", "model")
    forecast_pairs = list(read_csv(OUT / "forecast_both.csv"))
    check_rows(OUT / "forecast_shared_both.csv", [
        tuple(r[k] for k in forecast_key) for r in forecast_pairs if float(r["averaging_s"]) >= 7200
    ], *forecast_key)
    for row in forecast_pairs:
        if row["model"] == "FR" and row["central_close"] == "True" and row["averaging_s"] in ("7200", "14400"):
            yield OUT / "sensitivity" / "{device}-{profile}-{averaging_s}.native.json".format(**row)
    yield Path("artifacts/qualification/results.csv")
    yield Path("artifacts/horizon/summary.csv")
    yield from source_files(reviewed)


def source_files(reviewed: EvidenceLedger) -> Iterator[Path]:
    """Yield the declared source paths, independently of any generated simulation files."""
    registry = manifest()
    yield GUIDE
    yield from map(Path, COMPANIONS)
    yield from sorted(reviewed_models())
    yield Path("examples/imu_profiles/honeywell.md")
    yield Path("examples/imu_profiles/qualification.md")
    yield Path("examples/catalog/family_studies.py")
    yield Path("examples/qualification/horizon.py")
    yield Path("examples/qualification/horizon_native.py")
    yield ledger.LEDGER.relative_to(ledger.ROOT)
    yield MANIFEST.relative_to(ledger.ROOT)
    for dataset in registry.datasets.values():
        yield dataset.file.relative_to(ledger.ROOT)
    for name in reviewed.inputs:
        if not name.startswith("research/"):
            yield Path(name) if "/" in name else Path("packages/imu-catalog/src/imu_catalog/qualification") / name
    yield Path("packages/imu-catalog/src/imu_catalog/qualification/ledger.py")
    yield Path("packages/imu-catalog/src/imu_catalog/qualification/scenarios.py")
    yield Path("packages/imu-catalog/src/imu_catalog/qualification/coverage.py")
    yield Path("research/allan/models/run_scenarios.py")
    yield Path("research/README.md")
    yield Path("research/evidence/README.md")
    yield Path("packages/imu-catalog/src/imu_catalog/qualification/usage.py")
    yield Path("research/evidence/ipnt.py")
    yield Path("research/evidence/luong.py")
    yield Path("research/evidence/trace.py")
    yield Path("research/evidence/bias_trace.py")
    yield Path("research/evidence/ingest.py")
    yield Path("research/evidence/source_coverage.py")
    yield Path("research/lidar/verify.py")
    yield Path("research/lidar/xsens.py")
    yield Path("research/lidar/xsens_curves.py")
    yield Path("docs/catalog.md")
    yield Path("research/lidar/README.md")
    yield Path("LICENSE")
    for name in (
        "docs/horizon.md",
        "docs/sparse.md",
        "docs/stress.md",
        "README.md",
        "audit.py",
        "models/axis_sensitivity.py",
        "models/agreement.py",
        "models/board_fit.py",
        "models/reviewed.py",
        "models/scenario_channels.py",
        "models/solver.py",
        "validation/events.py",
        "validation/field.py",
        "validation/tail_results.py",
        "validation/review.py",
        "ledger.py",
        "models/fit.py",
        "long_profiles.py",
        "models/growth.py",
        "capture/__main__.py",
        "capture/clip.py",
        "capture/digitize.py",
        "capture/figure_paths.py",
        "models/window_fit.py",
        "capture/pulse.py",
        "capture/ffi_records.py",
        "capture/field_records.py",
        "capture/field_units.py",
        "capture/independent.py",
        "capture/pulse_records.py",
        "capture/pulse_visibility.py",
        "models/endpoint.py",
        "capture/tabulated.py",
        "models/hg1700.py",
        "capture/simulation_sources.py",
        "docs/review.md",
        "capture/related.py",
        "capture/cells.py",
        "validation/inputs.py",
        "validation/qualification.py",
        "capture/component_studies.py",
        "capture/additional_figures.py",
        "capture/bmi085.py",
        "capture/bmi085_guides.py",
        "models/component_transfer.py",
        "models/stress_cases.py",
        "models/trend_stress.py",
        "validation/closeout.py",
        "validation/replay.py",
        "models/axis_transfer.py",
        "validation/export_scenarios.py",
        "capture/supplement.py",
        "capture/replication.py",
        "validation/check_conditions.py",
        "horizons.py",
        "models/forecast.py",
        "models/forecast_checks.py",
        "models/transfer.py",
        "models/adis16470_transfer.py",
    ):
        yield Path("research/allan") / name


def check_references(z: ZipFile) -> None:
    """Check local Markdown file links against the snapshot itself, never the checkout."""
    names = set(z.namelist())
    for name in sorted(names):
        if not name.endswith(".md"):
            continue
        for raw in re.findall(r"\[[^]]*]\(([^)]+)\)", z.read(name).decode()):
            url = urlsplit(raw.strip().strip("<>").split(" ", 1)[0])
            if url.scheme or url.netloc or not url.path:
                continue
            target = posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(url.path)))
            if target not in names:
                raise ValueError(f"Missing review link from {name} to {target}")


def archive(path, paths, *, readme=README):
    """Stable ordering, timestamps and content hashes. Never emit partial output."""

    models = reviewed_models() if readme == README else set()

    def store(name, data):
        if name in stored:
            raise ValueError(f"Repeated review file {name}")
        stored.add(name)
        z.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
        checks.append(f"{sha256(data).hexdigest()}  {name}\n")

    checks = []
    stored = set()
    tmp = path.with_suffix(".tmp")
    try:
        with ZipFile(tmp, "w") as z:
            store("README.md", readme.encode())
            if readme == README:
                from research.archives import inventory
                from research.allan.validation.remaining import report
                from research.ingestion import review
                from research.lidar.xsens_sensitivity import diagnostic
                from research.reports import registers, csv_report

                store("artifacts/catalog-scales/remaining.json", (report() + "\n").encode())

                store("artifacts/catalog-scales/adis_window.csv", csv_report("adis_window"))
                study, trial = diagnostic()
                store("sensitivity/xsens-accel-x.json", json.dumps(asdict(study), allow_nan=False, indent=2).encode())
                store("sensitivity/xsens-accel-x-profile.json", trial.model_dump_json(indent=2).encode())
                for target, content in registers(ledger.load_ledger()).items():
                    store(target.as_posix(), content.encode())
                links = inventory(review())
                for table, pending in (("archive_register", False), ("archive_needed", True)):
                    store(f"artifacts/research/evidence/{table}.csv", links.csv(pending=pending))
                for name in ("coverage", "calibration"):
                    store(f"artifacts/catalog-scales/{name}.csv", csv_export(name))
            for item in sorted(paths):
                if (
                    item.is_absolute()
                    or ".." in item.parts
                    or item.is_symlink()
                    or not item.resolve().is_relative_to(Path.cwd().resolve())
                    or (item.suffix not in (".json", ".jsonl", ".md", ".csv", ".py")
                        and item.as_posix() not in COMPANIONS and item not in models and item.name != "LICENSE")
                ):
                    raise ValueError(f"Unexpected report input {item}")
                store(item.as_posix(), item.read_bytes())
            store("SHA256SUMS", "".join(checks).encode())
        with ZipFile(tmp) as snapshot:
            check_references(snapshot)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    target = OUT / "review.zip"
    archive(target, files())
    print(target, target.stat().st_size, "bytes")
