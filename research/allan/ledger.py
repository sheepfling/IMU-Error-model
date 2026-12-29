"""Check the desk-review ledger. No PDF cache, measurements or website build required."""

import argparse
from collections import Counter
from collections.abc import Iterator, Sequence
import csv
from hashlib import sha256
from io import StringIO
from pathlib import Path
from typing import NamedTuple
import json

import numpy as np
from pydantic import JsonValue, TypeAdapter

from research.contracts import ArchiveEdition, Edition

from research.allan.capture import figure_paths
from research import captures, software
from examples.qualification.horizon import TIMES
from examples.qualification.source_review import registers
from imu_catalog import catalog
from imu_catalog.qualification import (
    AllanCurve,
    ArchiveCapture,
    ChannelReview,
    EvidenceLedger,
    FitReview,
    ParameterChange,
    ProfileReview,
    figure_comparison,
    horizon_evidence,
    load_ledger,
    profile_scope,
    repeated_studies,
)
from research.allan.capture import cells, simulation_sources
from research.allan.validation import qualification
from research.allan.models.fit import HERE, Fit, frozen_figures
from research import benchmarks
from research.records import Stage, decode, manifest
from research.allan.models.growth import MODELS, assess, components
from .long_profiles import FIELDS, screen
from research.allan.validation.replay import compare, compare_scenarios

ROOT = HERE.parents[1]
RESOURCES = cells.FILE.parent
LEDGER = RESOURCES / "ledger.json"
TABLE = manifest().exports["evidence.ledger"].file
RECOVERY = HERE.parent / "evidence/data/retrieval.json"
PROPOSAL = ROOT / "artifacts/catalog-scales/proposed-ledger"
LINKS = ROOT / "examples/imu_profiles"


def read(path):
    return json.loads(path.read_bytes())


def reviewed_paths() -> Iterator[tuple[Stage, str, Path]]:
    """Yield owning stage, stable ledger key and local path without opening downstream files."""
    for entry in manifest().datasets.values():
        if entry.ledger:
            yield entry.stage, entry.file.relative_to(ROOT).as_posix(), entry.file
    for name in ("archive_checks.json", "pdf_editions.json", "alternate_pages.json", "supporting_archives.json"):
        yield "research", (LINKS / name).relative_to(ROOT).as_posix(), LINKS / name
    for name in ("source_cells.json", "conditions.json"):
        yield "capture", name, RESOURCES / name
    for name in ("figures.json", "run_scenarios.json", "stress_cases.json"):
        yield "qualification", name, RESOURCES / name


def reviewed_inputs(stage: Stage | None = None) -> Iterator[tuple[str, bytes]]:
    """Yield each ledger key and its LF-normalized source bytes in manifest order."""
    for owner, key, path in reviewed_paths():
        if stage is None or owner == stage:
            yield key, path.read_bytes().replace(b"\r\n", b"\n")


def digests() -> dict[str, str]:
    """Map each reviewed input path to the SHA-256 of its LF-normalized contents."""
    return {key: sha256(data).hexdigest() for key, data in reviewed_inputs()}


def archive_captures():
    checked, _ = registers()
    equivalents = {}
    for version in read(LINKS / "pdf_editions.json").values():
        url = version.get("matching_capture")
        if url and checked[url].sha256 != version["sha256"]:
            if version["match"] != "Identical extracted text and every page rendered at 144 dpi":
                raise ValueError(f"Unrecognized alternative edition {url}")
            equivalents[url] = version["sha256"]
    captures = [
        ArchiveCapture(
            url=url,
            edition=row.edition,
            sha256=row.sha256,
            warning=row.warning,
            rendered_match_for=equivalents.get(url),
        )
        for url, row in sorted(checked.items())
    ]
    for digest, row in read(RECOVERY)["files"].items():
        for page, page_digest in row.get("archived_landing_pages", {}).items():
            if page_digest == digest or page == row.get("archive"):
                raise ValueError(f"Landing page cannot stand in for the source file: {page}")
        for url in filter(None, (row.get("archive"), row.get("second_archive"))):
            captures.append(
                ArchiveCapture(url=url, sha256=digest, edition=row["edition"], warning=row.get("warning", ""))
            )
    return tuple(sorted(captures, key=lambda c: c.url))


def load_fit_inputs():
    """Validate both source schemas. Preserve the original grid before later checks."""
    sources = captures.read(HERE / "data/clips.json")["sources"]
    figures = frozen_figures()
    result = {}
    for f in figures:
        if f.sha256 not in sources or f.sensor not in FIELDS:
            raise ValueError(f"Unregistered original {f.sha256}/{f.sensor}")
        for name in f.devices:
            key = (name, f.sensor)
            if key in result:
                raise ValueError(f"Duplicate fit source for {key}")
            result[key] = f
    return result


def replay(axis, raw, trial):
    """Optional SciPy check of all eight models on both splits, including rejected candidates."""
    _, regenerated, use_walk = assess(axis, raw)
    if use_walk != trial["screen"]:
        raise ValueError("Different bias-walk screen on replay")
    saved = trial["models"]
    for code in MODELS:
        recorded, fresh = saved[code], regenerated[code]
        for key in ("train", "test", "tail", "time", "early_time"):
            if recorded[key] is None:
                if fresh[key] is not None:
                    raise ValueError(f"Unexpected {code} {key}")
            else:
                np.testing.assert_allclose(fresh[key], recorded[key], rtol=1e-6, atol=1e-10)
        for group in ("amplitudes", "early_amplitudes"):
            if fresh[group].keys() != recorded[group].keys():
                raise ValueError(f"Different {code} amplitudes")
            for term, value in recorded[group].items():
                np.testing.assert_allclose(fresh[group][term], value, rtol=1e-5, atol=1e-12)


def prediction(axis, times, *, unassigned=False):
    """Use the same additive SI calculation as the figure overlays, before electronics."""
    t = np.asarray(times)
    y = np.sqrt(sum(components(axis, t).values()))
    equal = bool(np.all(y == y[0]))
    if unassigned and not equal:
        raise ValueError("An unlabeled axis cannot constrain an anisotropic prediction")
    axes = ("unspecified",) if unassigned else ("XYZ",) if equal else ("X", "Y", "Z")
    return AllanCurve(tau_s=t.tolist(), axes=axes, adev_si=y[: len(axes)].tolist())


def fit_reviews(*, refit=False):
    """Join the original printed inputs, stationary study, later growth tests and paired decision."""
    original = load_fit_inputs()
    fits, growth = read(HERE / "reviewed/fits.json"), read(HERE / "reviewed/growth.json")
    if growth["fits_sha256"] != sha256((HERE / "reviewed/fits.json").read_text(encoding="utf-8").encode()).hexdigest():
        raise ValueError("Stale growth study")
    if set(fits) != set(growth["studies"]) or {(n, s) for n in fits for s in FIELDS} != set(original):
        raise ValueError("Unassigned source figure or missing study")
    result = {}
    for (name, sensor), figure in original.items():
        study = fits[name]
        old = Fit.model_validate(study["fits"][sensor])
        trial = growth["studies"][name]["fits"][sensor]
        if old.figure != figure or set(trial["models"]) != set(MODELS):
            raise ValueError(f"Changed original points or missing candidate for {name}/{sensor}")
        current = catalog[name].resolve()
        if (
            current.config.model_dump(mode="json") != study["baseline"]
            or current.sample_period_s != study["sample_period_s"]
        ):
            raise ValueError(f"Stale baseline for {name}")
        axis = getattr(current.config, FIELDS[sensor])
        raw = figure.model_dump(mode="json")
        candidate, scores = screen(name, sensor, axis, trial, raw)
        # Later readings (including points beyond the original grid) must not leak into training.
        panel = figure_comparison(name, sensor=sensor)
        if not panel or panel.source_sha256 != figure.sha256 or panel.axes.keys() != figure.values.keys():
            raise ValueError(f"Missing fit figure for {name}/{sensor}")
        for label, values in figure.values.items():
            trace = panel.axes[label]
            printed = dict(zip(trace.tau_s, trace.printed_values, strict=True))
            if (
                trace.printed_unit != figure.unit
                or trace.printed_statistic != "deviation"
                or any(printed.get(t) != v for t, v in zip(figure.tau_s, values, strict=True))
            ):
                raise ValueError(f"Changed reading on {name}/{sensor}/{label}")
        model = scores["code"]
        if refit:
            replay(axis, raw, trial)
        # Compare actual fields, including defaults omitted by the profile serializer.
        changes = tuple(
            ParameterChange(field=key, before=getattr(axis, key), after=getattr(candidate, key))
            for key in type(axis).model_fields
            if not np.array_equal(getattr(axis, key), getattr(candidate, key))
        )
        # These candidates fit one shared amplitude. Do not collapse any later axis-specific fits.
        flicker = candidate.flicker_bias_std
        walk = candidate.bias_random_walk_density if model == "FR" else None
        if isinstance(flicker, tuple) or isinstance(walk, tuple):
            raise ValueError(f"Expected shared fit amplitudes for {name}/{sensor}")
        result[name, sensor] = FitReview(
            changes=changes,
            source_sha256=figure.sha256,
            model=model,
            flicker_target_si=flicker,
            bias_walk_density_si=walk,
            candidate=prediction(candidate, figure.tau_s, unassigned="unspecified" in figure.values),
            training_log_rms=trial["models"][model]["train"],
            baseline_test_log_rms=scores["baseline_test"],
            test_log_rms=scores["validation"],
            prefix_tail_log_rms=scores["tail"],
            failures=scores["failures"],
        )
    return result


def decision(scope, horizon, channels):
    if any(c.fit for c in channels.values()):
        failures = [f"{s} ({', '.join(c.fit.failures)})" for s, c in channels.items() if c.fit and c.fit.failures]
        if failures:
            return "withheld", "Paired screen failed for " + " and ".join(failures) + ". Keep the original profile."
        return (
            "experimental",
            "Both channels passed the paired screen. Keep long-fit-v1 separate from the original profile.",
        )
    if horizon.basis == "reference":
        return "reference", horizon.note
    if scope.noise_input in ("component_proxy", "scenario_proxy"):
        return "proxy", scope.restriction
    if scope.noise_input == "assumption":
        return "assumption", scope.restriction
    if scope.noise_input in ("assembly_fit", "study_fit"):
        return "reported_fit", "Use reported coefficients without a new fit. " + scope.restriction
    if any(c.coverage != "no_curve" for c in channels.values()):
        return "comparison_only", "Keep the configured parameters. " + scope.restriction
    return "inputs_only", horizon.note


def replay_xsens():
    """The independent MTi study used separate axes, three cutoffs and six hypotheses."""
    from research.lidar.xsens import screen as xsens_screen

    path = HERE.parent / "lidar/reviewed/xsens_screen.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        for old, new in zip(csv.DictReader(stream), xsens_screen(), strict=True):
            for field, value in new.items():
                if isinstance(value, (float, np.floating)):
                    np.testing.assert_allclose(value, float(old[field]), rtol=1e-5, atol=1e-12)
                elif old[field] != ("" if value is None else str(value)):
                    raise ValueError(f"Changed MTi screen {field}")


def build(*, refit=False):
    """Derive a proposed ledger. A new device cannot inherit a decision by family name."""
    list(cells.checks(read(cells.FILE)))
    return _derive(refit=refit)


def _derive(*, refit):
    fits = fit_reviews(refit=refit)
    if refit:
        replay_xsens()
    reviews = []
    for row in catalog.offerings():
        name, key = row.device, row.profile
        seed = 117 if row.requires_seed else None
        profile = catalog[name].resolve(key, seed=seed)
        scope = profile_scope(name, key, seed=seed)
        horizon = horizon_evidence(name, key)
        if horizon.physical_run_limit_s is not None:
            raise ValueError("Physical duration claims need a separate review")
        dt = profile.sample_period_s
        times = [round(t / dt) * dt for t in TIMES]
        studies = repeated_studies(name, key)
        channels = {}
        for sensor, field in FIELDS.items():
            panel = figure_comparison(name, key, sensor=sensor)
            if panel:
                coverage = "provisional" if panel.provisional else "figure"
            elif any(r.sensor == sensor for r in studies):
                coverage = "separate_study"
            else:
                coverage = "reference" if horizon.basis == "reference" else "no_curve"
            channels[sensor] = ChannelReview(
                coverage=coverage,
                projection=prediction(getattr(profile.config, field), times),
                fit=fits.pop((name, sensor), None) if key == "nominal" else None,
            )
        status, reason = decision(scope, horizon, channels)
        if (status == "experimental") != bool(horizon.primary_fit_intervals_s):
            raise ValueError(f"Stale experimental profile for {name}/{key}")
        reviews.append(
            ProfileReview(
                device=name,
                profile=key,
                draw_seed=seed,
                config_sha256=qualification.signature(profile),
                sample_period_s=dt,
                noise_input=scope.noise_input,
                source_device=scope.source_inputs.source_device if scope.source_inputs else None,
                gyro=channels["gyro"],
                accel=channels["accel"],
                decision=status,
                reason=reason,
            )
        )
    if fits:
        raise ValueError(f"Orphaned fits {list(fits)}")
    return EvidenceLedger(schema_version=1, inputs=digests(), captures=archive_captures(), reviews=tuple(reviews))


def csv_text(rows):
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def table(ledger: EvidenceLedger):
    rows = []
    for r in ledger.reviews:
        scope = profile_scope(r.device, r.profile, seed=r.draw_seed)
        src = scope.source_inputs
        row = dict(
            device=r.device,
            profile=r.profile,
            decision=r.decision,
            gyro=r.gyro.coverage,
            accel=r.accel.coverage,
            gyro_model=r.gyro.fit.model if r.gyro.fit else None,
            accel_model=r.accel.fit.model if r.accel.fit else None,
            reason=r.reason,
            purpose=scope.purpose,
            input_kind=r.noise_input,
            input_device=r.source_device,
            access=src.access if src else None,
            condition=src.condition if src else None,
            source_decision=src.interpretation if src else None,
            input_url=src.url if src else None,
            draw_seed=r.draw_seed,
        )
        for sensor in FIELDS:
            f = figure_comparison(r.device, r.profile, sensor=sensor)
            row[sensor + "_figure"] = f.title if f else None
            row[sensor + "_url"] = f.url if f else None
        row["separate_studies"] = " | ".join(dict.fromkeys(s.url for s in repeated_studies(r.device, r.profile)))
        rows.append(row)
    return csv_text(rows)


def sources(ledger: EvidenceLedger):
    """Create the archival register export without reading any generated files."""
    return csv_text(source_rows(ledger))


def profile_sources(row: ProfileReview) -> Iterator[tuple[str, str, str]]:
    """Yield the role, live URL and byte digest of each source applicable to this offering."""
    d, k = row.device, row.profile
    src = profile_scope(d, k, seed=row.draw_seed).source_inputs
    if src:
        yield "component input" if src.component_proxy else "input", src.url, src.sha256
    for sensor in FIELDS:
        figure = figure_comparison(d, k, sensor=sensor)
        if figure:
            yield "original fit" if getattr(row, sensor).fit else "comparison", figure.url, figure.source_sha256
    for study in repeated_studies(d, k):
        yield "separate study", study.url, study.source_sha256
    for op in horizon_evidence(d, k).conditions:
        yield "condition", op.url, op.source_sha256


def source_rows(ledger: EvidenceLedger) -> list[dict[str, JsonValue]]:
    """Export one row of archive fields and assigned roles per edition in CSV column order."""
    return [edition.model_dump(mode="json") for edition in assigned_editions(ledger)]


def assigned_editions(ledger: EvidenceLedger) -> tuple[Edition, ...]:
    """One row per source and digest. Conditions and unassigned family studies stay distinct."""
    from examples.catalog.family_studies import calibration_record, family_data, related_coefficients

    uses = {}
    leads = {}

    def add(role, name, url, digest):
        item = uses.setdefault((url.split("#")[0], digest), (set(), set()))
        item[0].add(role)
        item[1].add(name)

    for r in ledger.reviews:
        for role, url, digest in profile_sources(r):
            add(role, r.device, url, digest)
    for identity, url, digest in captures.contextual_sources():
        add("contextual observation", identity, url, digest)
    for entry in simulation_sources.DOCUMENTS.values():
        for identity in entry.identities:
            add("external simulation", identity, entry.url, entry.sha256)
    ipnt = calibration_record()
    add("temperature calibration", "hg5700aa01", ipnt.url, ipnt.sha256)
    for digest, item in captures.read(HERE / "data/bmi085.json")["sources"].items():
        add("wavelet study" if "Bakalli" in item["edition"] else "supporting reference",
            "bmi085", item["url"], digest)
    for study in family_data():
        for panel in study["figures"]:
            add("unassigned family", study["family"], panel["url"], panel["sha256"])
    for record in related_coefficients():
        add("unassigned family", record["family"], record["source"], record["source_sha256"])
    for digest, item in captures.read(HERE / "data/clips.json")["sources"].items():
        add("clip", item["edition"], item["url"], digest)
        if item.get("archive") and not ledger.source(item["url"], digest).captures:
            leads[digest] = item["archive"]
    rows = source_inventory(ledger)
    expected = {(r.url, r.sha256) for r in rows}
    if expected != uses.keys():
        raise ValueError(f"Check source inventory against the published uses: {sorted(expected ^ uses.keys())}")
    assigned = []
    for row in rows:
        roles, names = uses[row.url, row.sha256]
        assigned.append(Edition(
            **row.model_dump(exclude={"uses", "devices_or_editions", "unverified_capture"}),
            uses=" | ".join(sorted(roles)),
            devices_or_editions=" | ".join(sorted(names)),
            unverified_capture=leads.get(row.sha256) or row.unverified_capture,
        ))
    return tuple(assigned)


def source_inventory(ledger: EvidenceLedger) -> list[ArchiveEdition]:
    """Verify accepted editions and recovery exceptions without resolving a profile or reading a curve."""
    from research.intake import EditionKey

    path = manifest().datasets["evidence.editions"].file
    entries = TypeAdapter(list[EditionKey]).validate_python(decode(path.read_bytes()))
    if not entries or len(set(entries)) != len(entries):
        raise ValueError("Missing or duplicate research editions")
    register = read(RECOVERY)
    recovery = register["files"]
    visits = register.get("software_visits", {})
    seen = set()
    if obsolete := recovery.keys() - {entry.sha256 for entry in entries}:
        raise ValueError(f"Unlinked recovery entries {sorted(obsolete)}")
    rows = []
    for entry in sorted(entries, key=lambda item: (item.url, item.sha256)):
        url, digest = entry.url, entry.sha256
        source = ledger.source(url, digest)
        receipt = recovery.get(digest, {})
        exception = receipt.get("exception")
        content = receipt.get("content_archive")
        pinned = software.RAW.fullmatch(url)
        visit = visits.get(pinned[2], {}) if pinned else {}
        if pinned and visit:
            seen.add(pinned[2])
        prefix = receipt.get("verified_prefix", {})
        if prefix and (not exception or not prefix["url"].endswith("/" + url) or prefix["bytes"] <= 0):
            raise ValueError(f"Invalid partial source record for {url}")
        if bool(source.captures or source.rendered_matches or visit.get("origin_visit")) == bool(exception):
            raise ValueError(f"Expected a verified archive or a documented retrieval exception for {url}")
        rows.append(
            ArchiveEdition(
                uses="", devices_or_editions="",
                url=url,
                sha256=digest,
                exact_archives=" | ".join(c.url for c in source.captures),
                rendered_matches=" | ".join(c.url for c in source.rendered_matches),
                unverified_capture=receipt.get("partial_archive"),
                search_only=source.history_url,
                alternate_live=receipt.get("alternate_live"),
                content_archive=content,
                origin_visit=visit.get("origin_visit"),
                visit_date=visit.get("date"),
                retrieval_exception=exception,
                archived_landing_pages=" | ".join(receipt.get("archived_landing_pages", {})),
                verified_prefix_archive=prefix.get("url"),
                prefix_bytes=prefix.get("bytes"),
            )
        )
    if seen != visits.keys():
        raise ValueError("Unlinked Software Heritage origin visit")
    return rows


def serialize(ledger):
    """One stable JSON line per offering or capture for small, reviewable diffs."""
    data = ledger.model_dump(mode="json")

    def encode(obj):
        return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))

    lines = ["{", f'"schema_version":{data["schema_version"]},', '"inputs":' + encode(data["inputs"]) + ","]
    for key in ("captures", "reviews"):
        lines += [f'"{key}":[', ",\n".join(encode(row) for row in data[key]), "]," if key == "captures" else "]"]
    return "\n".join(lines + ["}", ""])


SOURCES = TABLE.with_name("sources.csv")


def proposal(ledger, directory=PROPOSAL):
    directory.mkdir(exist_ok=True, parents=True)
    for path, data in ((LEDGER, serialize(ledger)), (TABLE, table(ledger)), (SOURCES, sources(ledger))):
        (directory / path.name).write_text(data, encoding="utf-8", newline="\n")


def verify(expected, saved):
    """Report which review is missing or stale. Never update the review on a read."""
    for snap in (expected, saved):
        if snap.schema_version != 1:
            raise ValueError("Unsupported ledger schema")

    def rows(snap):
        return {r.device + "/" + r.profile: r.model_dump(mode="json") for r in snap.reviews}

    compare(rows(expected), rows(saved), "offerings")
    compare(expected.inputs, saved.inputs, "source digests")
    if expected.captures != saved.captures:
        raise ValueError("Stale archive register")


class CheckedInputs(NamedTuple):
    """Inputs used in this replay, including source dispositions and per-axis conversions."""

    ledger: EvidenceLedger
    editions: tuple[Edition, ...]
    observations: int
    readings: list[dict]
    web: dict[tuple[str, str], cells.WebLocation]


def check_observations(documents: Sequence[ArchiveEdition], paths: list[Path], identities: set[str]) -> int:
    """Check retained source and prefix links without invoking a model or fit."""
    registered = {row.sha256 for row in documents}
    prefixes = {r.sha256: r.prefix_bytes for r in documents if r.verified_prefix_archive}
    observed_prefixes = set()
    observations = 0
    for path in paths:
        book = captures.book(path)
        for row in book.records:
            if row.sha256 not in registered or not identities.issuperset(row.devices):
                raise ValueError(f"Unlinked observation in {path.name} at {row.key}")
            if row.extent == "prefix" and row.sha256 in prefixes:
                length = book.context.get("source_prefix_bytes", book.context.get("size_bytes"))
                if length != prefixes[row.sha256]:
                    raise ValueError(f"Partial archive length differs from {path.name}")
                observed_prefixes.add(row.sha256)
            observations += 1
    if prefixes.keys() != observed_prefixes:
        raise ValueError("A partial archive must be linked to a recorded document prefix")

    return observations


def checked_inputs(*, refit: bool = False) -> CheckedInputs:
    """Check source custody, observations, SI inputs and model decisions in dependency order."""
    from research.allan.capture import field_units

    manifest().check_files()
    saved = load_ledger(LEDGER)
    compare(digests(), saved.inputs, "source digests")
    compare(figure_paths.points(), figure_paths.frozen_points(), "ADIS digitization")
    documents = assigned_editions(saved)
    observations = check_observations(documents, sorted(captures.DATA.glob("*.json")), set(catalog))
    field_units.digitize()
    register = read(cells.FILE)
    web = cells.web_locations(register)
    readings = list(cells.checks(register))
    expected = _derive(refit=refit)
    verify(expected, saved)
    review = benchmarks.reviewed()
    scopes = {f"{r.device}/{r.profile}" for r in expected.reviews}
    if set(review.horizons) != scopes or any(set(row) != {"gyro", "accel"} for row in review.horizons.values()):
        raise ValueError("Missing or stale numerical checks")
    compare(qualification.build(), read(RESOURCES / "figures.json"), "figure index")
    from research.allan.capture import bmi085_guides

    list(bmi085_guides.coefficients())
    return CheckedInputs(saved, documents, observations, readings, web)


def replay_diagnostics() -> dict[str, dict]:
    """Return regenerated reports by manifest ID only after comparing their reviewed results."""
    from research.allan.models import endpoint, hg1700, run_scenarios, stress_cases
    from research.lidar import xsens_curves

    def native(value):
        return json.loads(json.dumps(value, allow_nan=False))

    saved = benchmarks.reviewed()
    cases, fits = run_scenarios.build()
    compare_scenarios(cases, read(run_scenarios.TARGET), "run scenarios")
    compare(native(fits["axis_screen"]), read(run_scenarios.AXIS_FITS), "axis fits")
    cases, checks = stress_cases.build()
    compare_scenarios(cases, read(stress_cases.DATA), "stress cases")
    compare(native(benchmarks.sensitivity_samples(checks)), saved.sensitivity.model_dump(mode="json"), "stress checks")
    ends, grades, guides = endpoint.build(), hg1700.build(), xsens_curves.build()
    compare(native(benchmarks.diagnostics(ends, grades, guides)), saved.diagnostics, "additional screens")
    return {
        "allan.family_transfer": fits,
        "allan.stress_checks": checks,
        "allan.endpoint_checks": ends,
        "allan.hg1700_checks": grades,
        "lidar.xsens_guides_results": guides,
    }


def check(*, refit=False):
    verified = checked_inputs(refit=refit)
    if refit:
        replay_diagnostics()
    return verified.ledger


def summary(ledger):
    counts = Counter(r.decision for r in ledger.reviews)
    fits = [c.fit for r in ledger.reviews for c in (r.gyro, r.accel) if c.fit]
    print(f"{len(ledger.reviews)} offerings · {len(ledger.reviews) * 2} sensor reviews")
    print(" · ".join(f"{key} {n}" for key, n in sorted(counts.items())))
    print(f"{len(fits)} channel screens · {len(fits) * len(MODELS)} candidate comparisons")
    print(f"Matched scalar inputs (including donors) · {sum(bool(r.source_device) for r in ledger.reviews)}")
    for sensor in FIELDS:
        coverage = Counter(getattr(row, sensor).coverage for row in ledger.reviews)
        print(sensor + " · " + " · ".join(f"{k} {v}" for k, v in sorted(coverage.items())))
    print("Physical run qualification and new measurement collection are outside this review.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refit", action="store_true", help="Also replay both training splits with SciPy.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--propose", action="store_true", help="Write proposed changes under artifacts/ for review.")
    mode.add_argument("--schema", action="store_true", help="Print the ledger JSON Schema.")
    args = parser.parse_args()
    if args.schema:
        print(json.dumps(EvidenceLedger.model_json_schema(), indent=2))
        return
    if args.propose:
        ledger = build(refit=args.refit)
        proposal(ledger)
        print(f"Proposed files in {PROPOSAL}. The reviewed snapshot is unchanged.")
    else:
        try:
            ledger = check(refit=args.refit)
        except (ValueError, KeyError, AssertionError, OSError) as exc:
            raise SystemExit(f"Review incomplete. {exc}") from exc
        print("Desk review current. No unrecorded offerings.")
    if args.refit:
        print("Replayed the manufacturer fits and the separate Xsens diagnostic screens.")
    summary(ledger)


if __name__ == "__main__":
    main()
