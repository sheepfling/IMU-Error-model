"""Presentation follows reviewed device identities and exact document editions."""

import json
from pathlib import Path
from shutil import copytree

import pytest

from examples.catalog_explorer import citations, device_records, entries, family_photos, registers, research_links
from imu_catalog import Catalog, catalog
from imu_catalog.plugins import load_package


ROOT = Path(__file__).resolve().parents[1]


def test_stale_fit_report_is_excluded_with_recovery_instructions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from examples.catalog_explorer import long_duration_studies

    monkeypatch.chdir(tmp_path)
    long_duration_studies.cache_clear()
    report = tmp_path / "artifacts/long-profiles/report.json"
    report.parent.mkdir(parents=True)
    report.write_text(json.dumps({"versions": {}, "results": {"ADIS16470": {}}}))
    try:
        with pytest.warns(UserWarning, match="python -m research.allan.long_profiles"):
            assert long_duration_studies() == {}
        ####
    finally:
        long_duration_studies.cache_clear()
    ####
####


def test_unverified_brochure_never_supplies_a_photo(tmp_path: Path) -> None:
    assert family_photos(tmp_path) == {}
    digest = "a3b0ca56b2d7ddef148dcb793a933f8f6609b9ea1e12b42e01425b663b0fcf84"
    (tmp_path / f"{digest}.pdf").write_bytes(b"unverified")
    assert family_photos(tmp_path) == {}
####


def test_reviewed_variants_and_sources() -> None:
    checks = registers()
    for device in catalog.values():
        view = device.presentation
        view.check_profiles(device.name, device.profiles)
        if view.figures:
            editions = {c.inspection.edition for c in citations(device.offerings[0], *checks) if c.inspection}
            assert any(f.edition in editions for f in view.figures), device.name
        ####
    ####
    ca = catalog["hg1930ca50"].presentation
    aa = catalog["hg1930aa50"].presentation
    assert ca.family_comparison == "standard"
    assert ca.profile_labels["nominal"] == "Typical"
    assert [n.profiles for n in ca.notes if n.title == "Pitch and yaw"] == [("standard",)]
    assert all(n.title != "Pitch and yaw" for n in aa.notes)
    assert catalog["cat_5630598"].presentation.proxy_name == "GS520"
    assert research_links()["cat_5630598"].protocol is None
    assert research_links()["trimble_gs520"].protocol == "SAE J1939"
####


def test_only_reviewed_sources_supply_characterization() -> None:
    evidence = ROOT / "research/evidence"
    traces = json.loads((evidence / "data/traces.json").read_text(encoding="utf-8"))
    phones = json.loads((evidence / "data/iphone.json").read_text(encoding="utf-8"))
    keys = {item["device"] for item in traces}
    assert {key for binding in research_links().values() for key in binding.trace_keys} == keys
    for name, binding in research_links().items():
        if binding.photo_edition:
            assert binding.photo_edition in {f.edition for f in catalog[name].presentation.figures}
        ####
        if binding.coefficient_study:
            assert binding.coefficient_study in phones["devices"]
        ####
    ####
####


def test_provider_uses_same_presentation_without_inheriting_prefix(tmp_path: Path) -> None:
    root = copytree(ROOT / "examples/catalog_plugin/lab_imu", tmp_path / "package")
    manifest = root / "catalog.yaml"
    original_index = Catalog(load_package(root))
    original = manifest.read_text(encoding="utf-8")
    text = original.replace("name: lab_demo", """name: hg1930lab
    presentation:
      display_name: Independent test
      profile_labels: {diffusion: Wandering bias}
      notes:
        - section: model
          profiles: [diffusion]
          text: Illustrative diffusion only.""")
    manifest.write_text(text, encoding="utf-8")
    index = Catalog(load_package(root))
    record, = device_records(entries(index=index), index)
    assert record.presentation.display_name == "Independent test"
    assert record.presentation.profile_labels["diffusion"] == "Wandering bias"
    assert len(record.presentation.notes) == 1
    assert not record.presentation.figures and not record.research_links.trace_keys
    assert not record.research_links.power_cycles
    for profile in index["hg1930lab"].profiles:
        assert index["hg1930lab"].resolve(profile).config == original_index["lab_demo"].resolve(profile).config
    ####
    manifest.write_text(text.replace("profiles: [diffusion]", "profiles: [missing]"), encoding="utf-8")
    with pytest.raises(ValueError, match="unknown presentation profiles"):
        load_package(root)
    ####
####


def test_editorial_labels_do_not_replace_raw_evidence() -> None:
    from examples.catalog_explorer import research_notes

    register = research_notes()
    matches = [
        row for rows in register["devices"].values() for row in rows
        if row["source_id"] == "h4930" and row["parameter"] == "gyro_scale_accuracy"
    ]
    assert matches
    for row in matches:
        assert register["labels"][row["source_id"]][row["parameter"]] == "Gyro scale repeatability (corrected label)"
    ####
####
