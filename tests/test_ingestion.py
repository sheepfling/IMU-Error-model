"""The publication path from a named offering to its original evidence and executable model."""

from collections import Counter
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from math import radians
from pathlib import Path
import subprocess
import sys
from urllib.request import Request
from zipfile import ZipFile

from pydantic import ValidationError
import pytest

from examples.catalog_explorer import build_page, entries
from imu_error_model import Characterization, ImuConfig, catalog, load_profile_document_stream
from research import acceptance, bundle, captures, ingestion, records, recovery
from research.contracts import ModelQualification
from research.intake import Register
from research.units import normalize, xyz
from research.allan import ledger
from research.allan.capture.cells import web_locations
from research.reports import csv_report


@pytest.fixture(scope="module")
def reviewed() -> ingestion.Review:
    return ingestion.review()
####


def test_source_register_uses_one_root_through_a_linked_checkout(tmp_path: Path) -> None:
    linked = tmp_path / "linked checkout"
    try:
        linked.symlink_to(records.ROOT.parent, target_is_directory=True)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows did not grant symlink creation")
        ####
        raise
    ####
    # Import from the alias first, as when PYTHONPATH contains /tmp on macOS.
    program = """
import sys
sys.path.insert(0, sys.argv[1])
from research.allan import ledger
assert ledger.digests() == ledger.load_ledger().inputs
"""
    subprocess.run([sys.executable, "-c", program, str(linked)], check=True)
####


def test_every_advertised_model_replays_its_review(reviewed: ingestion.Review) -> None:
    offerings = catalog.offerings()
    assert len(reviewed.profiles) == len(offerings)
    assert {o.device for o in offerings if o.profile == "nominal"} == {d.name for d in catalog.devices()}
    for o in offerings:
        flow = json.loads(json.dumps(reviewed.describe(o.device, o.profile), allow_nan=False))
        assert flow["identity"]["purpose"]
        model = flow["model"]
        assert model["requires_seed"] == o.requires_seed == (model["draw_seed"] is not None)
        profile = catalog[o.device].resolve(o.profile, seed=model["draw_seed"])
        assert ImuConfig.model_validate(model["config"]) == profile.config
        assert model["config_sha256"] == sha256(profile.config.model_dump_json().encode()).hexdigest()
        assert model["sample_period_s"] == profile.sample_period_s
        assert (model["parameter_distribution"] is not None) == o.requires_seed
        comparison = flow["comparison"]
        assert comparison["horizon"]["physical_run_limit_s"] is None
        assert all(c.get("physical_run_limit_s") is None for c in comparison["opt_in"].values())
        for role, case in comparison["opt_in"].items():
            other = load_profile_document_stream(StringIO(json.dumps(case["document"])))
            assert not other.metadata.active
            if role == "short_noise_case" and o.device in {"bmi088", "icm_20948"}:
                assert "board_study" in other.metadata.tags
                assert other.sample_period_s == 0.01 and profile.sample_period_s == 0.005
            else:
                assert other.sample_period_s == profile.sample_period_s
            ####
        ####
        if o.profile == "nominal":
            assert comparison["long_option"] not in {"isolation", "open"}
        ####
        for group in flow["normalization"].values():
            for reading in group:
                if reading["quantity"] == "Reported stability":
                    assert reading["selected_si"] is None
                elif reading["source_si"] is not None:
                    assert reading["selected_si"] == pytest.approx(reading["source_si"], rel=1e-10, abs=0)
                ####
            ####
        ####
    ####
####


def test_parameter_draws_preserve_their_assumed_basis(reviewed: ingestion.Review) -> None:
    draws = {name for (name, _), trace in reviewed.profiles.items() if trace.draw_seed is not None}
    assert draws == {d.name for d in catalog.devices() if d.supports_sampling}
    assert len(draws) == 8
    for name in draws:
        d = catalog[name]
        model = reviewed.describe(name, "stochastic")["model"]
        assert model["draw_basis"] == "assumed"
        advertised = Characterization.model_validate(model["parameter_distribution"])
        assert advertised.sample(model["draw_seed"]) == ImuConfig.model_validate(model["config"])
        pair = d.sample(2, seed=7)
        assert pair == d.sample(2, seed=7)
        assert pair[0].config != pair[1].config
    ####
####


def test_preserve_source_scope_and_missing_values(reviewed: ingestion.Review) -> None:
    limited = reviewed.describe("intel_realsense_l515")
    assert limited["evidence"]["input_device"] == "bmi085"
    assert limited["evidence"]["source_inputs"]["component_proxy"]
    assert limited["comparison"]["gyro"]["coverage"] == "no_curve"
    assert limited["comparison"]["horizon"]["physical_run_limit_s"] is None
    ideal = reviewed.describe("ideal")
    assert ideal["sources"]["references"] == []
    zero = ideal["normalization"]["gyro"][0]
    assert zero["source_si"] is None and zero["selected_si"] == [0, 0, 0]
    cat = reviewed.describe("cat_3338538")
    assert cat["comparison"]["decision"] == "proxy"
    proxy = cat["normalization"]["gyro"][0]
    assert proxy["source_si"] is None and min(proxy["selected_si"]) > 0
    study = reviewed.describe("livox_avia", "m3dgr_experimental")
    digest = study["evidence"]["source_inputs"]["sha256"]
    original = reviewed.describe("livox_avia")["sources"]
    assert not any(d["sha256"] == digest for d in original["documents"])
    assert any(d["sha256"] == digest for d in original["other_device_research"])
    assert any(d["sha256"] == digest for d in study["sources"]["documents"])
####


def test_normalization_and_figure_scope(reviewed: ingestion.Review) -> None:
    flow = reviewed.describe("hg1930ca50", "standard")
    norm = flow["normalization"]
    assert norm["gyro"][0]["source_si"] == pytest.approx([radians(x) / 60 for x in (0.125, 0.09, 0.09)])
    assert norm["accel"][0]["source_si"] == pytest.approx([0.3 * 0.3048 / 60] * 3)
    assert flow["comparison"]["horizon"]["figure_ranges_s"] == {}
    observed = reviewed.describe("ADIS16470")
    assert observed["comparison"]["horizon"]["figure_ranges_s"]["gyro"][1] > 3000
    assert observed["comparison"]["horizon"]["physical_run_limit_s"] is None
    assert observed["comparison"]["gyro"]["fit"]
    assert any(s["exact_archives"] for s in observed["sources"]["documents"])
####


def test_stale_input_blocks_catalog_before_chart_generation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    output = tmp_path / "dataset"
    monkeypatch.setattr(ledger, "digests", lambda: {})
    with pytest.raises(ValueError, match="source digests"):
        build_page(dataset_dir=output)
    ####
    assert not output.exists()
####


def test_offline_proposal_and_generated_views(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    source = captures.DATA / "clips.json"
    prior = source.read_bytes()
    proposal = captures.propose(source, captures.read(source))
    assert proposal == Path("artifacts/research/proposed/clips.json")
    assert captures.book(proposal) == captures.book(source)
    assert source.read_bytes() == prior
    report = csv_report("adis_window").splitlines()
    assert len(report) == 961 and b"tau_s,deviation,role" in report[0]
####


def test_html_locator_pins_original_literal(tmp_path: Path) -> None:
    html = b"<html><td>0.012</td></html>"
    loc = {"location": "Table 1, row 1", "offset": 10, "unit": "deg/sqrt(h)"}
    digest = sha256(html).hexdigest()
    doc = {"sha256": digest, "title": "Example", "access": "Product table", "web": {"arw": loc}}
    register = {"sources": {"test": doc}, "rows": [{"source": "test", "arw": ["deg/sqrt(h)", ["0.012"]]}]}
    file = tmp_path / "example.html"
    file.write_bytes(html)
    assert web_locations(register, [tmp_path])[digest, "arw"].offset == 10
    file.write_bytes(html + b" ")
    with pytest.raises(ValueError, match="Missing pinned HTML"):
        web_locations(register, [tmp_path])
    ####
    file.write_bytes(html)
    loc["offset"] = 11
    with pytest.raises(ValueError, match="Changed arw"):
        web_locations(register, [tmp_path])
    ####
    doc["web"] = {}
    with pytest.raises(ValueError, match="Incomplete HTML"):
        web_locations(register)
    ####
####


def test_new_panel_needs_no_device_specific_reader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reviewed: ingestion.Review
) -> None:
    """Use one real ADIS table reading in an isolated manifest and preserve its scope."""
    original = reviewed.describe("ADIS16470")
    source = json.loads(json.dumps(original["evidence"]["source_inputs"]))
    cell = next(s for s in source["cells"] if s["field"] == "arw")
    panel = dict(
        url=source["url"],
        sha256=source["sha256"],
        edition=source["title"],
        devices=["ADIS16470"],
        sensor="gyro",
        locator="Specifications",
        quantity="Angular random walk",
        condition=source["condition"],
        **cell,
    )
    data = records.manifest().model_dump()
    data["datasets"]["allan.test_cell"] = dict(
        path="allan/data/test_cell.json", owner="research.captures", ledger=True, panel_method="table"
    )
    layout = records.Manifest.model_validate(data)
    monkeypatch.setattr(captures, "manifest", lambda: layout)
    monkeypatch.setattr(records, "ROOT", tmp_path)
    target = layout.datasets["allan.test_cell"].file
    target.parent.mkdir(parents=True)
    captures.write(target, [panel])
    assert captures.read(target) == [panel]
    assert list(captures.contextual_sources()) == [("ADIS16470", source["url"], source["sha256"])]
    with pytest.raises(ValueError, match="printed"):
        captures.capture("test_cell", [dict(panel, printed=float(cell["printed"]))])
    ####
    with pytest.raises(ValueError, match="locator"):
        captures.capture("test_cell", [dict(panel, locator="")])
    ####
    data["datasets"]["allan.test_cell"]["ledger"] = False
    with pytest.raises(ValueError, match="pinned"):
        records.Manifest.model_validate(data)
    ####
####


def test_contextual_trace_keeps_gaps_and_unassigned_grades() -> None:
    reading = captures.Observation(
        key=(0,),
        method="trace",
        sha256="a" * 64,
        extent="document",
        devices=(),
        sensor="gyro",
        unit="°/s",
        page=1,
        figure=5,
        observation=dict(
            family="unassigned test family",
            url="https://example.org/test",
            edition="test",
            locator="Fig. 5",
            quantity="Allan deviation",
            condition="unspecified",
            axes="unspecified",
            tau_s=[1, 2, 3],
            values=[1.0, None, 0.0],
        ),
    )
    captures.check_reading(reading)
    assert reading.observation["values"] == [1.0, None, 0.0] and not reading.devices
    for invalid in ({"tau_s": [1, 1, 2]}, {"values": [1.0, 2.0]}, {"tau_s": [-1, 2, 3]}, {"values": [1, False, 0]}):
        with pytest.raises(ValueError):
            captures.check_reading(reading.model_copy(update={"observation": reading.observation | invalid}))
        ####
    ####
####


def test_recovery_distinguishes_complete_and_partial_sources(reviewed: ingestion.Review) -> None:
    docs = reviewed.documents
    plan = recovery.routes(docs)
    assert len(plan) == 86
    gs520 = recovery.routes(docs, "trimble_gs520")
    sheet = gs520["b54c8887a4670bd919b414be4325c16376a85d48f4bbfd21426e91b9940ce14b"]
    assert sum("sitech-japan.com" in url for url in sheet) == 2
    assert sum("web.archive.org" in url for url in sheet) >= 2
    (report,) = gs520["d8c66736da02b0d7f94eedaa55383f77d6c49efa62d0e985f1f696cc9bb2f7a0"]
    assert report.startswith("https://sitech-france.fr/")
    partial = {
        r.sha256 for path in captures.DATA.glob("*.json") for r in captures.book(path).records if r.extent == "prefix"
    }
    assert {d["sha256"] for d in docs} - plan.keys() == partial
    (oxford,) = [d for d in docs if d["verified_prefix_archive"]]
    assert oxford["sha256"] in partial and oxford["prefix_bytes"] == 46_349_618
    assert "20261028141756if_/" in oxford["verified_prefix_archive"]
    assert not oxford["exact_archives"] and oxford["retrieval_exception"]
    assert not set(plan).intersection(partial)
    assert plan.keys() > recovery.routes(docs, "hg1930ca50").keys()
    for d in docs:
        if d["sha256"] in plan:
            urls = plan[d["sha256"]]
            assert d["url"] in urls
            assert not d["rendered_matches"] or d["rendered_matches"] not in urls
            assert d["search_only"] not in urls
        ####
    ####
####


def test_partial_backup_cannot_enter_the_complete_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    payload = b"%PDF-1.5 truncated example"
    digest = sha256(payload).hexdigest()
    source = "https://web.archive.org/web/20261201010000if_/https://example.org/thesis.pdf"
    incomplete = dict(sha256=digest, verified_prefix_archive=source, prefix_bytes=len(payload))
    monkeypatch.setattr(ledger, "source_rows", lambda _: [incomplete])
    monkeypatch.chdir(tmp_path)
    seen = []

    def fake_retrieve(key, urls, label, *, prefix_bytes):
        assert prefix_bytes == len(payload)
        seen.append((key, urls))
        return payload
    ####


    monkeypatch.setattr(recovery, "retrieve", fake_retrieve)
    assert recovery.main(["--prefixes", "--fetch"]) == 0
    assert recovery.main(["--prefixes", "--fetch"]) == 0
    assert seen == [(digest, (source,))]
    root = tmp_path / "artifacts"
    assert (root / "source-prefixes" / f"{digest}.part").read_bytes() == payload
    assert not (root / "source-pdfs").exists()
    with pytest.raises(ValueError, match="Expected a prefix"):
        recovery.cache_copy(root, digest, payload, prefix_bytes=len(payload) + 1)
    ####
####


def test_recover_local_edition_for_digest_and_named_extractors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = b"%PDF-1.5 pinned example"
    digest = sha256(data).hexdigest()
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    (downloads / "paper (3).pdf").write_bytes(data)
    (downloads / "unrelated.pdf").write_bytes(b"%PDF-1.5 unpinned")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(recovery, "routes", lambda *_: {digest: ("https://example.org/paper",)})
    args = ["--local", str(downloads)]
    root = tmp_path / "artifacts"
    expected = root / "source-pdfs" / f"{digest}.pdf"
    assert recovery.main(args) == 0
    assert not root.exists()
    assert recovery.main([*args, "--cache-local"]) == 0
    assert list(expected.parent.iterdir()) == [expected]
    assert recovery.verified_path(root / "hou.pdf", digest) == expected
    assert recovery.verified_path(expected.parent / "hou.pdf", digest) == expected
    assert recovery.main([*args, "--fetch"]) == 0
    named = root / "hou.pdf"
    named.write_bytes(b"wrong edition")
    with pytest.raises(ValueError, match="Unexpected edition"):
        recovery.verified_path(named, digest)
    ####
    named.write_bytes(data)
    assert recovery.verified_path(named, digest) == named
    expected.write_bytes(b"corrupt")
    assert recovery.main([*args, "--cache-local"]) == 1
    assert expected.read_bytes() == b"corrupt"
    with pytest.raises(ValueError, match="Source bytes"):
        recovery.cache_copy(root, digest, b"changed after indexing")
    ####
####


def test_follow_only_registered_attachment_and_require_matching_bytes() -> None:
    pdf = b"original PDF"
    prefix = pdf[:6]
    key = sha256(prefix).hexdigest()

    def longer(url, timeout):
        return BytesIO(pdf)
    ####

    url = "https://example.org/thesis.pdf"
    assert recovery.retrieve(key, [url], "prefix", opener=longer, prefix_bytes=len(prefix)) == prefix
    with pytest.raises(ValueError, match="No matching source"):
        recovery.retrieve(key, [url], "document", opener=longer)
    ####
    url = "https://example.org/paper?edition=3&file=2"
    landing = "https://example.org/publication"
    seen = []

    def opener(request: str | Request, timeout: int) -> BytesIO:
        if isinstance(request, Request):
            assert request.full_url == url and request.get_header("Referer") == landing
            return BytesIO(pdf)
        ####
        seen.append(request)
        return BytesIO(
            b"newer PDF"
            if request == url
            else b'<html><a href="https://example.org/paper?edition=3&amp;file=2">Paper</a></html>'
        )
    ####


    targets = ["https://web.archive.org/save/" + url, url, url, landing]
    assert recovery.retrieve(sha256(pdf).hexdigest(), targets, "paper", opener=opener) == pdf
    assert seen == [url, landing]
    with pytest.raises(ValueError, match="No matching source"):
        recovery.retrieve("0" * 64, targets, "paper", opener=opener)
    ####
####


def test_unified_registers(reviewed: ingestion.Review) -> None:
    statuses: Counter[str] = Counter()
    unmatched = set()
    for key, register in reviewed.registers.items():
        for label, rows in register.devices.items():
            statuses.update(row.normalized.status for row in rows)
            device = register.matches[label]
            if device is None:
                unmatched.add((key, label))
            else:
                study = reviewed.profiles[device, "nominal"].evidence.contextual_studies[key]
                assert study.label == label and study.observations == rows
            ####
        ####
    ####

    assert statuses == {"converted": 1289, "unknown": 476, "descriptive": 69, "unresolved": 1}
    assert len(unmatched) == 25
    assert sum(len(p.evidence.calibration) for p in reviewed.profiles.values()) == 605
    original = reviewed.registers["evidence.register"]
    raw = original.model_dump(mode="json")
    raw["matches"].pop("GS520")
    with pytest.raises(ValidationError, match="identity mismatch"):
        Register.model_validate(raw)
    ####

    raw = original.model_dump(mode="json")
    raw["devices"]["GS520"][0]["source_id"] = "wrong"
    with pytest.raises(ValidationError, match="Unknown source"):
        Register.model_validate(raw)
    ####

    raw = original.model_dump(mode="json")
    reading = next(o for o in raw["devices"]["GS520"] if o["normalized"]["status"] == "converted")
    reading["normalized"]["value"] = -42
    with pytest.raises(ValidationError, match="Invalid normalization"):
        Register.model_validate(raw)
    ####
####


def test_normalize_original_observable() -> None:
    assert normalize("temperature_range", (-40, 85), "degC").value == pytest.approx((233.15, 358.15))
    assert normalize("temperature_resolution", 0.125, "degC").value == 0.125
    assert normalize("gain", 0, "ppm").value == 0
    assert normalize("gain", None, "ppm").status == "unknown"
    assert normalize("available", False, "bool").status == "descriptive"
    assert normalize("walk", 0.1, "ft/s/sqrt(h)").value == pytest.approx(0.000508)
    assert normalize("noise", 10, "ug/sqrt(Hz)").value == pytest.approx(98.0665e-6)
    assert xyz("arw", "°/√h", [("XY", "0.12"), ("Z", "0.06")]) == pytest.approx(
        (radians(0.002), radians(0.002), radians(0.001))
    )
    with pytest.raises(ValueError, match="Unrecognized unit"):
        normalize("gain", 100, "guess")
    ####

    with pytest.raises(ValueError, match="axes"):
        xyz("arw", "°/√h", [("Y", "0.12"), ("Z", "0.06")])
    ####

    with pytest.raises(ValueError, match="Unsupported unit"):
        xyz("vrw", "°/√h", [("Shared", "0.12")])
    ####
####


def test_reject_mismatched_qualification(reviewed: ingestion.Review) -> None:
    record = reviewed.describe("ADIS16470")
    record["normalization"]["gyro"][0]["field"] = "vrw"
    with pytest.raises(ValidationError, match="source conversion"):
        ModelQualification.load(json.dumps(record))
    ####

    record = reviewed.describe("ADIS16470")
    record["evidence"]["calibration"][0]["normalized"] = -1
    with pytest.raises(ValidationError, match="Calibration conversion"):
        ModelQualification.load(json.dumps(record))
    ####

    record = reviewed.describe("ADIS16470")
    record["comparison"]["decision"] = "withheld"
    with pytest.raises(ValidationError, match="Decision conflicts"):
        ModelQualification.load(json.dumps(record))
    ####

    record = next(v.model_dump(mode="json") for v in reviewed.profiles.values() if v.model.requires_seed)
    record["model"]["draw_seed"] += 1
    with pytest.raises(ValidationError, match="draw does not reproduce"):
        ModelQualification.load(json.dumps(record))
    ####
####


def test_publish_all_records(reviewed: ingestion.Review, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = bundle.write_bundle(reviewed, tmp_path / "models.zip")
    original = path.read_bytes()
    with ZipFile(path) as archive:
        assert json.loads(archive.read("schemas/ModelQualification.json"))["title"] == "ModelQualification"
        assert json.loads(archive.read("inputs.json")) == reviewed.evidence.inputs
        assert json.loads(archive.read("sources.json")) == reviewed.documents
        assert archive.read("intake.lock") == acceptance.LOCK.read_bytes()
        steps = json.loads(archive.read("stages.json"))["stages"]
        assert list(steps) == ["research", "capture", "digitization", "qualification"]
        assert {k: v for stage in steps.values() for k, v in stage["inputs"].items()} == reviewed.evidence.inputs
        assert len(steps["qualification"]["profiles"]) == len(reviewed.profiles)
        assert steps["qualification"]["physical_run_limits"] == 0
        data = json.loads(archive.read("digitization.json"))
        assert len(data["fit_inputs"]) == steps["digitization"]["fit_panels"] == 33
        assert len(data["source_cells"]) == steps["digitization"]["xyz_fields"]
        assert all(row["x_unit"] is None for row in data["unscaled_hg4930"])
        assert len(data["unassigned_family_figures"]) == 6
        for key, digest in reviewed.evidence.inputs.items():
            assert sha256(archive.read("inputs/" + key)).hexdigest() == digest
        ####

        for key, register in reviewed.registers.items():
            assert Register.model_validate(records.decode(archive.read(f"registers/{key}.json"))) == register
        ####

        rows = list(csv.DictReader(StringIO(archive.read("index.csv").decode())))
        assert len(rows) == len(reviewed.profiles)
        for row in rows:
            raw = archive.read(row["file"])
            assert sha256(raw).hexdigest() == row["sha256"]
            record = ModelQualification.load(raw)
            expected = reviewed.describe(row["device"], row["profile"])
            assert record.model_dump(mode="json") == expected
            assert raw == bundle.json_bytes(expected)
        ####
    ####

    assert bundle.write_bundle(reviewed, path).read_bytes() == original
    monkeypatch.setattr(bundle, "reviewed_inputs", lambda: iter([("missing.json", b"{}")]))
    with pytest.raises(ValueError, match="changed during publication"):
        bundle.write_bundle(reviewed, path)
    ####

    assert path.read_bytes() == original
####


def test_intake_stops_before_missing_downstream_files() -> None:
    """Deny downstream file reads even through a fresh CLI import and the packaged ledger."""
    program = """
from pathlib import Path
import sys
from research.allan import ledger

stop = sys.argv[1]
names = ("research", "capture", "digitization", "qualification")
forbidden = {p.resolve() for stage, _, p in ledger.reviewed_paths() if names.index(stage) > names.index(stop)}
def guard(event, args):
    if event == "open" and isinstance(args[0], str) and Path(args[0]).resolve() in forbidden:
        raise RuntimeError("Premature read: " + args[0])
sys.addaudithook(guard)
from research.__main__ import main
raise SystemExit(main(["--through", stop]))
"""
    for stage in ("research", "capture", "digitization"):
        run = subprocess.run([sys.executable, "-c", program, stage], capture_output=True, check=True)
        result = json.loads(run.stdout)
        assert result["through"] == stage and list(result["stages"])[-1] == stage
        assert len(result["stages"]["research"]["archive_exceptions"]) == 6
        assert not result["candidate"]
    ####
####


def test_intake_freezes_the_reviewed_prefix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from research import stages

    prior = tmp_path / "prior.json"
    saved = stages.checkpoint("capture")
    prior.write_bytes(bundle.json_bytes(saved))
    later = stages.checkpoint("digitization", against=prior)
    assert later["stages"]["capture"] == saved["stages"]["capture"]
    assert later["stages"]["digitization"]["xyz_fields"] == 303
    # A changed draft can be inspected, but cannot inherit the earlier sign-off.
    original = ledger.reviewed_inputs

    def modified(stage):
        for key, data in original(stage):
            yield key, data + b" " if key == "source_cells.json" else data
        ####
    ####

    monkeypatch.setattr(ledger, "reviewed_inputs", modified)
    assert stages.checkpoint("research", against=prior)["stages"]["research"] == saved["stages"]["research"]
    with pytest.raises(ValueError, match="capture input.*source_cells"):
        stages.checkpoint("capture")
    ####
    assert stages.checkpoint("capture", candidate=True)["candidate"]
    with pytest.raises(ValueError, match="Review capture"):
        stages.checkpoint("digitization", against=prior, candidate=True)
    ####
    with pytest.raises(ValueError, match="cannot qualify"):
        stages.checkpoint("qualification", candidate=True)
    ####
    del saved["stages"]["research"]
    prior.write_bytes(bundle.json_bytes(saved))
    with pytest.raises(ValueError, match="Incomplete"):
        stages.checkpoint("capture", against=prior)
    ####
####


def test_normalization_change_blocks_qualification_before_model_review(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from research import stages

    prior = tmp_path / "numbers.json"
    prior.write_bytes(bundle.json_bytes(stages.checkpoint("digitization")))
    monkeypatch.setattr(stages, "review", lambda: pytest.fail("model review ran before evidence verification"))
    convert = stages.cells.convert
    monkeypatch.setattr(stages.cells, "convert", lambda field, row: convert(field, row) * 2)
    with pytest.raises(ValueError, match="Review digitization"):
        stages.checkpoint("qualification", against=prior)
    ####
####


def test_family_handoff(reviewed: ingestion.Review) -> None:
    current = acceptance.snapshot(reviewed)
    assert acceptance.encode(current) == acceptance.LOCK.read_bytes()
    prior = acceptance.read()
    family = "adis1647x"
    for name, record in current["profiles"].items():
        if record["family"] == family:
            del prior["profiles"][name]
        ####
    ####
    added = list(acceptance.status(current, prior, family))
    assert added and all(set(row["stages"].values()) == {"pending"} for row in added)
    assert all(set(row["stages"].values()) == {"removed"} for row in acceptance.status(prior, current, family))
    assert all("pending" not in row["stages"].values() for row in acceptance.status(current, prior, "hg4930"))
####


@pytest.mark.parametrize("stage", ["research", "capture", "digitization", "qualification"])
def test_intake_impact(stage: str) -> None:
    prior, current = acceptance.read(), acceptance.read()
    target = "ADIS16470/nominal"
    profile = current["profiles"][target]
    if stage == "research":
        current["sources"][profile["editions"][0]] = "changed archive"
    else:
        profile["stages"][stage] = "changed dependency"
    ####
    rows = {row["offering"]: row["stages"] for row in acceptance.status(current, prior)}
    order = ["research", "capture", "digitization", "qualification"]
    expected = ["research"] if stage == "research" else order[order.index(stage):]
    assert [s for s in order if rows[target][s] == "invalidated"] == expected
    assert "invalidated" not in rows["hg4930aa51/nominal"].values()
####


def test_unaccepted_inventory_blocks_release(reviewed: ingestion.Review, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    prior = acceptance.read()
    prior["inputs"]["capture"]["orphan"] = "removed"
    assert acceptance.changed_inputs(acceptance.read(), prior)["capture"] == ["orphan"]
    path = tmp_path / "prior.lock"
    path.write_bytes(acceptance.encode(prior))
    monkeypatch.setattr(acceptance, "LOCK", path)
    monkeypatch.setattr(ingestion, "candidate_review", lambda **kwargs: reviewed)
    with pytest.raises(ValueError, match="Intake acceptance"):
        build_page()
    ####
    with pytest.raises(ValueError, match="Intake acceptance"):
        bundle.write_bundle(reviewed, tmp_path / "unapproved.zip")
    ####
    assert not (tmp_path / "unapproved.zip").exists()
####


def test_fit_inputs_do_not_redigitize(monkeypatch: pytest.MonkeyPatch) -> None:
    from research.allan.capture import figure_paths

    monkeypatch.setattr(figure_paths, "points", lambda: pytest.fail("fit attempted to redigitize"))
    assert ("ADIS16470", "gyro") in ledger.load_fit_inputs()
####


def test_plugin_does_not_inherit_acceptance() -> None:
    extension = catalog.with_package(ledger.ROOT / "examples/catalog_plugin/lab_imu")
    rows = entries(index=extension)
    plugin = [row for row in rows if row.identity.name == "lab_demo"]
    assert plugin and all("ingestion" not in row.horizon for row in plugin)
    assert any("ingestion" in row.horizon for row in rows if row.identity.name == "ADIS16470")
####


def test_platform_roundoff_isolated_to_computed_diagnostics(reviewed: ingestion.Review) -> None:
    from math import nextafter

    key = "hg1120aa50", "nominal"
    profile = reviewed.profiles[key].model_copy(deep=True)
    stability = profile.model.channels["gyro"].stability
    assert stability
    original = stability.white_equal_s
    single = ingestion.Review(
        reviewed.evidence, reviewed.documents, reviewed.observations, reviewed.families, reviewed.registers, {key: profile}
    )
    before = acceptance.snapshot(single)
    object.__setattr__(stability, "white_equal_s", tuple(nextafter(x, 0.0) for x in original))
    assert before == acceptance.snapshot(single)
    object.__setattr__(stability, "white_equal_s", tuple(x * 1.001 for x in original))
    assert before != acceptance.snapshot(single)
####
