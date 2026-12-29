"""Check the same profile selection and export path available to an installed caller."""

from html.parser import HTMLParser
from io import StringIO

import numpy as np
import pytest

from examples.catalog_explorer import entries
from imu_error_model import load_profile_document_stream
from imu_catalog import PerformanceCondition, ProfileOffering, catalog


def test_hg9900_published_statistics_remain_distinct() -> None:
    spec = catalog["hg9900"].published
    assert spec and spec.source and "hg9900-inertial" in str(spec.source.url)
    assert spec.gyro_repeatability_deg_h == pytest.approx([.0041] * 3)
    assert spec.gyro_stability_deg_h == pytest.approx([.0021] * 3)
    assert spec.accel_stability_ug == (25, 25, 25)
    assert spec.accel_repeatability_ug == 25
    assert spec.vrw_m_s_sqrt_h == pytest.approx([.0025 * .3048] * 3)
    assert spec.arw_deg_sqrt_h == pytest.approx([.0021] * 3)
####


def test_discovery_filters_profiles_independently_of_device_defaults() -> None:
    rows = catalog.offerings()
    inventory = {(d.name, p) for d in catalog.devices() for p in d.profiles}
    assert {(r.device, r.profile) for r in rows} == inventory and len(rows) == len(inventory)
    assert all(ProfileOffering.model_validate_json(row.model_dump_json()) == row for row in rows)
    white = catalog.offerings(white_noise_only=True)
    stochastic = catalog.offerings(requires_seed=True)
    assert white and set(r.device for r in white) <= set(catalog)
    assert {(r.device, r.profile) for r in white} == {(r.device, r.profile) for r in rows if r.white_noise_only}
    assert stochastic and {(r.device, r.profile) for r in stochastic} == {
        (r.device, r.profile) for r in rows if r.requires_seed
    }
    long_life = catalog.offerings(manufacturer="Honeywell", condition=PerformanceCondition.TEN_YEAR)
    assert long_life and set((r.device, r.profile) for r in long_life) == {
        (r.device, r.profile) for r in catalog.offerings(manufacturer="Honeywell")
        if r.condition == PerformanceCondition.TEN_YEAR
    }
    assert catalog.offerings(profile="random_walk", active=True) == ()
    adis, = catalog.offerings(manufacturer="ADI", part_number="ADIS16470AMLZ", white_noise_only=True)
    assert adis.profile == "random_walk" and adis.caveats and adis.sources[0].snapshot_time
    cat, = catalog.offerings(issuer="Cat", part_number="470-4959", profile="optimistic")
    assert cat.accel_noise_ug_sqrt_hz is not None
    np.testing.assert_allclose(cat.accel_noise_ug_sqrt_hz, 50)
    assert catalog.offerings(model="missing") == ()
####


def test_isolated_studies_match_native_units() -> None:
    # Native walks in degrees/sqrt(hour) and feet/second/sqrt(hour).
    for name, arw, vrw in [
        ("hg1700ag58", .125, .065), ("hg1700ag59", .20, .065), ("hg1700ag60", .30, .065),
        ("hg1700ag61", .50, .065), ("hg1700ag71", .125, .065), ("hg5700aa01", .025, .065),
        ("hg5700ba01", .012, .065), ("hg5700ca01", .006, .065), ("hg9900", .0021, .0025),
    ]:
        device = catalog[name]
        row, = catalog.offerings(model=name, white_noise_only=True)
        assert row.profile == "random_walk" and not row.active
        assert row.accel_noise_ug_sqrt_hz is not None
        np.testing.assert_allclose(row.accel_noise_ug_sqrt_hz, vrw*.3048/60/9.80665e-6)
        assert row.gyro_noise_deg_s_sqrt_hz is not None
        np.testing.assert_allclose(row.gyro_noise_deg_s_sqrt_hz, arw/60)
        assert device.resolve().config.accelerometer.bias_std != 0
    ####
    icm, = catalog.offerings(model="ICM-42688-P", white_noise_only=True)
    assert icm.accel_noise_ug_sqrt_hz is not None
    np.testing.assert_allclose(icm.accel_noise_ug_sqrt_hz, [65, 65, 70])
    assert icm.gyro_noise_deg_s_sqrt_hz is not None
    np.testing.assert_allclose(icm.gyro_noise_deg_s_sqrt_hz, .0028)
    assert "1.8" in icm.revision
    for row in catalog.offerings(white_noise_only=True):
        profile = catalog[row.device].resolve(row.profile)
        for axis in (profile.config.accelerometer, profile.config.gyroscope):
            assert axis.turn_on_bias_std == axis.bias_std == axis.flicker_bias_std == 0
            assert axis.scale_factor == axis.nonlinear_factor == 0
            assert not axis.apply_clipping and axis.quantization_step is None
        ####
    ####
####


def test_all_explorer_downloads_round_trip() -> None:
    for item in entries():
        row = item.offering
        expected = catalog[row.device].resolve(row.profile, seed=item.seed)
        actual = load_profile_document_stream(StringIO(item.document.model_dump_json()), fmt="json")
        assert actual.config == expected.config
        assert actual.metadata == expected.metadata
        assert row.output_hz is not None
        assert actual.sample_period_s == pytest.approx(1 / row.output_hz)
    ####
####


def test_catalog_evidence_covers_sources_and_distinguishes_proxies(tmp_path) -> None:
    rows = entries(tmp_path)
    for entry in rows:
        assert entry.run is None
        urls = [str(c.source.url) for c in entry.citations]
        assert len(urls) == len(set(urls))
        if entry.offering.device == "ideal":
            assert not urls
        else:
            assert set(str(s.url) for s in entry.offering.sources) <= set(urls)
        ####
        assert all("github.com/sheepfling" not in url.lower() for url in urls)
        for claim in (*entry.identity.relationships, *entry.identity.part_numbers):
            assert all(str(s.url) in urls for s in claim.evidence.sources)
        ####
        for c in entry.citations:
            assert c.history == c.source.wayback_history
            assert bool(c.capture) == bool(c.timestamp)
            if c.capture:
                assert c.capture == str(c.source.snapshot_url)
            ####
        ####
    ####
    proxy = next(r for r in rows if r.offering.device == "trimble_gs510")
    assert all(c.source.role == "reference" for c in proxy.citations if c.capture)
    pulse = next(r for r in rows if r.offering.device == "sbg_pulse_40_v2")
    brochure, = (c for c in pulse.citations if c.inspection and c.inspection.format == "pdf")
    assert brochure.public_check and brochure.inspection and not brochure.inspection.warning
    assert "Pulse-40 V2" in brochure.inspection.edition
    assert brochure.capture == str(brochure.source.archive_urls[0])
####


def test_evidence_requires_matching_run(tmp_path) -> None:
    from examples.catalog_explorer import qualification
    from examples.qualification.qualify_catalog import run

    device = catalog["ideal"]
    row, = device.offerings
    path = tmp_path / "ideal-nominal.json"
    path.write_text("{}", encoding="utf-8")
    assert qualification(path, row, device.resolve()) is None
    result = run(("ideal", "nominal"))
    path.write_text(result.model_dump_json(), encoding="utf-8")
    assert qualification(path, row, device.resolve()) == result
    assert qualification(path, row, catalog["human"].resolve()) is None
    assert qualification(path, row.model_copy(update={"profile": "other"}), device.resolve()) is None
####


def test_catalog_reading_guide_matches_paper() -> None:
    import hashlib
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    digest = hashlib.sha256()
    for name in ("imu_error_model.tex", "imu_style.tex", "imu_error_model_references.bib"):
        digest.update((root / "docs" / name).read_bytes().replace(b"\r\n", b"\n"))
    ####
    guide = (root / "website/paper.html").read_text(encoding="utf-8")
    assert digest.hexdigest() in guide, "Recompile the paper and run python scripts/catalog_paper.py"
    class PaperIndex(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.anchors: dict[str, str | None] = {}
            self.block_math = False
        ####

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            attributes = dict(attrs)
            if anchor := attributes.get("id"):
                self.anchors[anchor] = attributes.get("data-equations")
            ####
            if tag == "math" and attributes.get("display") == "block":
                self.block_math = True
            ####
        ####
    ####

    paper = PaperIndex()
    paper.feed(guide)
    assert paper.block_math
    assert {"ref-allan1966", "a-gyroscope-example-at-1-khz", "tab:stress-example"} <= paper.anchors.keys()
    assert paper.anchors["scale-factor-and-radial-nonlinearity"] == "3.7"
    assert paper.anchors["drift-without-recovery"] == "6.14–6.15"
    assert paper.anchors["what-the-simulation-dots-verify"] == "6.16"
####


def test_offline_catalog_and_cat_sources() -> None:
    import base64
    import gzip
    import json

    from examples.catalog_explorer import build_page
    from examples.studies.cat_specs import ASSEMBLIES, GS520Sheet

    page = build_page()
    encoded = page.split("atob('", 1)[1].split("'", 1)[0]
    data = json.loads(gzip.decompress(base64.b64decode(encoded)))
    devices = data["devices"]
    assert len(devices) == len(catalog.devices())
    assert sum(len(d["profiles"]) for d in devices) == len(catalog.offerings())
    assert len({d["identity"]["name"] for d in devices}) == len(devices)
    for device in devices:
        target = catalog[device["identity"]["name"]]
        profiles = device["profiles"]
        assert tuple(p["offering"]["profile"] for p in profiles) == target.profiles
        base = next(p["document"] for p in profiles if p["offering"]["profile"] == "nominal")
        for item in profiles:
            assert "identity" not in item
            doc = item["document"]
            for axis in ("accelerometer", "gyroscope"):
                doc[axis] = {**base[axis], **doc[axis]}
            ####
            restored = load_profile_document_stream(StringIO(json.dumps(doc)), fmt="json")
            assert restored.config == target.resolve(item["offering"]["profile"], seed=item["seed"]).config
        ####
        if device["seeds_si"]:
            assert len(device["seeds_si"]) == 64 and target.supports_sampling
            controls = target.estimates["nominal"].controls
            assert controls
            sampled = target.resolve("stochastic", seed=7).config
            for parameter, value in zip(controls.sliders().values(), device["seeds_si"][7], strict=True):
                axis, field = parameter.field.value.split(".")
                for channel in ("accelerometer", "gyroscope") if axis == "both" else (axis,):
                    assert getattr(getattr(sampled, channel), field) == value
                ####
            ####
        ####
    ####
    for spec in ASSEMBLIES:
        device = catalog.find(issuer="Cat", part_number=spec.part)
        assert any(s["source"] == spec.source for s in data["assemblies"])
        assert any(str(s.url) == spec.source for s in device.sources())
    ####
    parts = {s.part: s for s in ASSEMBLIES}
    assert parts["333-8538"].dimensions_mm == (114.3, 93.98, 63.5)
    assert parts["563-0598"].interface == "PWM"
    assert parts["596-7347"].mass_kg == pytest.approx(0.1996)
    assert parts["670-0535"].voltage_v is None
    gs520 = catalog.find(issuer="Trimble", part_number="95520-10-625")
    assert gs520 is catalog["trimble_gs520"]
    sheet = GS520Sheet()
    assert sheet.range_m_s2 == pytest.approx(196.133)
    assert sheet.range_rad_s == pytest.approx(4.36332313)
    assert sheet.resolution_rad_s == pytest.approx(0.0040142573)
    assert sheet.output_period_s == gs520.resolve().sample_period_s
    assert {sheet.sheet, sheet.rate_source} <= {str(s.url) for s in gs520.sources()}
####


def test_catalog_simulation_and_source_conditions() -> None:
    from examples.catalog_explorer import simulate
    from examples.qualification.qualify_catalog import record
    from imu_error_model.analysis import analyze_rates

    profile = catalog["ADIS16470"].resolve()
    curves = simulate(profile, 42, 2048)
    values = record(profile.config, profile.sample_period_s, 42, 2048)
    clusters = np.rint(np.asarray(curves.tau) / profile.sample_period_s).astype(int)
    result = analyze_rates(values, profile.sample_period_s, clusters, overlapping=True, segment_length=256)
    np.testing.assert_array_equal(curves.deviation, result.allan_deviation)
    np.testing.assert_array_equal(curves.variance, result.allan_variance)
    bins = np.searchsorted(result.frequency_hz, curves.frequency)
    assert bins.min() == 0 and bins.max() == 128
    np.testing.assert_array_equal(curves.psd, result.psd)
    np.testing.assert_array_equal(curves.asd, result.amplitude_spectral_density)
    rows = entries()
    assert all(r.curves is None for r in rows)
    for row in rows:
        if row.published and row.published.original and row.offering.condition:
            assert row.published.original.condition == row.offering.condition
        ####
        if row.offering.device.startswith("cat_"):
            assert row.published is None
        ####
    ####
####


def test_inspector_draw_values_and_stationary_errors() -> None:
    from examples.catalog_explorer import simulate
    from examples.qualification.qualify_catalog import record

    row = next(r for r in entries() if r.offering.device == "cat_3338538" and r.seed is not None)
    assert row.parameters["output_rate"].evidence == "proxy"
    assert row.parameters["bandwidth"].default is None
    assert row.parameters["gyro_noise"].default == pytest.approx(
        np.rad2deg(row.document.gyroscope.white_noise_density)
    )
    assert row.parameters["arw"].default == pytest.approx(60 * float(row.parameters["gyro_noise"].default or 0))
    profile = catalog["cat_3338538"].resolve("stochastic", seed=row.seed)
    curves = simulate(profile, 123, 2048)
    error = record(profile.config, profile.sample_period_s, 123, 2048)
    error[:, 2] -= 9.80665
    np.testing.assert_array_equal(curves.residual, error)
    np.testing.assert_array_equal(curves.drift, np.cumsum(error, axis=0) * profile.sample_period_s)
####

def test_local_pdf_requires_inspected_hash(tmp_path, monkeypatch) -> None:
    from hashlib import sha256

    from examples import catalog_explorer as explorer
    from examples.qualification.source_review import Inspection

    content = b"%PDF-1.7"
    digest = sha256(content).hexdigest()
    record = Inspection(sha256=digest, edition="Test", inspected_on="2026-12-24", warning="")
    monkeypatch.setattr(explorer, "registers", lambda: ({"test": record}, {}))
    path = tmp_path / f"{digest}.pdf"
    path.write_bytes(b"incorrect edition")
    assert not explorer.local_pdfs(tmp_path)
    path.write_bytes(content)
    assert explorer.local_pdfs(tmp_path) == [digest]
####


def test_adis_profile_methodology() -> None:
    """Keep the worked comparison in docs/catalog.md consistent with the actual models."""
    device = catalog["ADIS16470"]
    base = device.resolve().config
    band = device.resolve("band_density").config
    walk = device.resolve("random_walk").config
    for sensor, reference, density in (
        ("gyroscope", np.deg2rad(0.34) / 60, np.deg2rad(0.008)),
        ("accelerometer", 0.037 / 60, 100 * 9.80665e-6),
    ):
        nominal, alternative, isolated = (getattr(cfg, sensor) for cfg in (base, band, walk))
        assert nominal.white_noise_density == pytest.approx(reference)
        assert isolated.white_noise_density == pytest.approx(reference)
        assert alternative.white_noise_density == pytest.approx(density)
        assert nominal.model_dump(exclude={"white_noise_density"}) == alternative.model_dump(
            exclude={"white_noise_density"}
        )
        assert nominal.bias_std and nominal.flicker_bias_std and nominal.nonlinear_factor
        assert not (isolated.bias_std or isolated.flicker_bias_std or isolated.nonlinear_factor)
    ####
    for model in ("ADIS16475", "ADIS16477"):
        for suffix, limit in enumerate((125, 500, 2000), start=1):
            variant = catalog[f"{model}-{suffix}"]
            assert variant.profiles == ("nominal", "band_density")
            for name in variant.profiles:
                config = variant.resolve(name).config
                assert config.gyroscope.measurement_range == pytest.approx(np.deg2rad(limit))
                assert "white_noise_only" in variant.resolve(name).metadata.tags
            ####
        ####
    ####
####
