import json
from datetime import datetime, timezone
from pathlib import Path

from imu_error_model import ProfileSource, SourceRole
from imu_catalog import DeviceKind, catalog


def test_capture_requires_exact_instant_and_resource() -> None:
    original = "https://example.org/spec.pdf?edition=2"
    prefix = "https://web.archive.org/web/"
    links = [prefix + stamp + "/" + original for stamp in ("*", "20250101", "20250231000000")]
    links.append(prefix + "20250101000000/" + original.replace("=2", "=1"))
    links.append("https://archive.is/?url=" + original)
    data = {"url": original + "#page=4", "date": "2026-12-24", "archive_urls": links}
    source = ProfileSource.model_validate(data)
    assert source.snapshot_url is source.snapshot_time is None
    assert source.wayback_history == links[0]
    links.append(prefix + "20250102120304/" + original)
    captured = ProfileSource.model_validate(data)
    assert str(captured.snapshot_url) == links[-1]
    assert captured.snapshot_time == datetime(2025, 1, 2, 12, 3, 4, tzinfo=timezone.utc)
####


def test_hardware_documentation_coverage() -> None:
    from examples.catalog_explorer import citations, registers

    listing_only = set()
    captures = set()
    public_urls = set()
    for device in catalog.devices():
        for source in device.sources():
            assert source.wayback_history in map(str, source.archive_urls)
        ####
        if device.identity.kind != DeviceKind.HARDWARE:
            assert not device.documentation
            continue
        ####
        if device.identity.family == "iphone":
            # The phone study supplies measurements without an Apple IMU datasheet.
            assert not device.documentation
            study, = device.sources()
            assert study.role == SourceRole.REFERENCE
            assert str(study.url) == {
                "iphone_xr": "https://www.mdpi.com/1424-8220/23/17/7609",
                "iphone_4": "https://www.mdpi.com/2227-7102/5/1/26",
                "iphone_13_pro": "https://hpcas.inesc-id.pt/~3dcave/papers/MSc_ArthurLago_2023.pdf",
            }[device.name]
            continue
        ####
        assert device.documentation
        public_urls.update(str(s.url) for s in device.documentation)
        if all(s.role == SourceRole.PART_LISTING for s in device.documentation):
            listing_only.add(device.name)
        else:
            assert any(s.role == SourceRole.DATASHEET for s in device.documentation)
        ####
        captures.update(
            str(link) for source in device.documentation if source.role == SourceRole.DATASHEET
            for link in source.archive_urls
            if link.host == "web.archive.org" and str(link) != source.wayback_history
        )
    ####
    assert listing_only == {
        "cat_3338538", "cat_4336936", "cat_5630598", "cat_5967347", "cat_6700535", "trimble_gs510",
    }
    register = Path(__file__).resolve().parents[1] / "examples/imu_profiles/archive_checks.json"
    checks = json.loads(register.read_text(encoding="utf-8"))
    assert captures <= set(checks)

    records = registers()
    linked = {str(link) for row in catalog.offerings() for c in citations(row, *records) for link in c.source.archive_urls}
    assert set(checks) <= linked
    assert any(s.snapshot_url for s in catalog["hg9900"].documentation if s.role == SourceRole.SPECIFICATION)
    assert set(json.loads(register.with_name("public_checks.json").read_text())) == public_urls
    assert all(len(item["sha256"]) == 64 and item["edition"] for item in checks.values())
    assert all(s.snapshot_url is None for s in catalog["trimble_gs510"].documentation)
    assert any(s.snapshot_url for s in catalog["trimble_gs520"].documentation)
####


def test_supplemental_editions_and_alternate_pages() -> None:
    from examples.catalog_explorer import citations, registers, supplemental

    register = Path(__file__).resolve().parents[1] / "examples/imu_profiles/archive_checks.json"
    checks = json.loads(register.read_text(encoding="utf-8"))
    records = registers()
    urls = {str(c.source.url).split("#")[0] for r in catalog.offerings() for c in citations(r, *records)}
    editions = supplemental("pdf_editions")
    assert set(editions) <= urls
    for url, item in editions.items():
        capture = item.get("matching_capture")
        if capture:
            archived = checks[capture]
            if item["match"] == "Identical PDF bytes":
                assert archived["sha256"] == item["sha256"]
            else:
                assert item["edition"].endswith(archived["edition"])
                assert "144 dpi" in item["match"]
            ####
        ####
        if "SBG-Pulse-20-" in url or "SBG-Pulse-80-" in url:
            assert capture and checks[capture]["sha256"] == item["sha256"]
        ####
        if "SBG-Pulse-40-" in url:
            historical = item["historical_capture"]
            assert capture and checks[capture]["sha256"] == item["sha256"]
            assert checks[historical]["sha256"] != item["sha256"]
            assert "V1 hardware" in checks[historical]["warning"]
        ####
    ####
    pages = supplemental("alternate_pages")
    assert set(pages) <= urls
    assert all(link.startswith("https://web.archive.org/web/") for link in pages.values())
####


def test_model_capture_assignments() -> None:
    from examples.catalog_explorer import citations, registers, supplemental

    records = registers()
    expected = {
        "sbg_pulse_40": "20261225212052",
        "sbg_pulse_40_v2": "20261225213952",
        "sbg_pulse_20": "20261225213915",
        "sbg_pulse_80": "20261225214022",
        "sbg_pulse_80_oem": "20261225214117",
        "livox_avia": "20261225211329",
        "livox_horizon": "20261225211425",
        "livox_mid_360": "20261225211318",
        "xsens_mti_630": "20261225211403",
        "iam_20680ht": "20250906034929",
        "ouster_os0_rev_7_1": "20250906034929",
        "ouster_os1_rev_7_1": "20250906034929",
    }
    for name, stamp in expected.items():
        for row in catalog[name].offerings:
            links = citations(row, *records)
            assert any(c.capture and f"/web/{stamp}" in c.capture for c in links), name
        ####
    ####
    for model in ("ADIS16477", "ADIS16507"):
        for grade in (1, 2, 3):
            device = catalog[f"{model}-{grade}"]
            sheet, = device.documentation
            part, = device.identity.part_numbers
            source, = part.evidence.sources
            assert source.url == sheet.url
            assert source.snapshot_url and source.snapshot_url == sheet.snapshot_url
        ####
    ####
    for name in ("icm_40609_d", "livox_mid_360"):
        source, = (s for s in catalog[name].sources() if s.url.host == "product.tdk.com.cn")
        alternate = supplemental("alternate_pages")[str(source.url)]
        assert source.snapshot_url is None
        assert alternate in map(str, source.archive_urls)
        assert "DS-000330 Rev 1.2" in records[0][alternate].edition
    ####
    for name in ("sbg_pulse_20", "sbg_pulse_40_v2", "sbg_pulse_80", "sbg_pulse_80_oem"):
        sheet, = (s for s in catalog[name].documentation if s.role == SourceRole.DATASHEET)
        assert str(sheet.snapshot_url) == supplemental("pdf_editions")[str(sheet.url)]["matching_capture"]
        if name.startswith("sbg_pulse_80"):
            assert any("/20250425082837/" in str(link) for link in sheet.archive_urls)
        ####
    ####
####


def test_historical_listings_and_revision_specific_captures() -> None:
    from examples.catalog_explorer import citations, registers, supplemental
    from examples.qualification.source_review import render

    records = registers()
    checks, _ = records
    pages = supplemental("alternate_pages")
    editions = supplemental("pdf_editions")
    for number in ("333-8538", "433-6936", "563-0598", "552-6116", "470-4959"):
        current = f"https://parts.cat.com/en/catcorp/product/{number}"
        locale = "es" if number == "333-8538" else "en"
        assert pages[current].endswith(f"/https://parts.cat.com/{locale}/catcorp/{number}")
        assert checks[pages[current]].format == "html"
    ####
    for name in ("hg1120aa50", "hg1120ba50", "hg1120ca50"):
        sheets = catalog[name].documentation
        captures = {str(link) for s in sheets for link in s.archive_urls if str(link) in checks}
        assert {checks[url].edition for url in captures} >= {
            "HG1120 N61-1524-000-004 Mar 2018", "N61-1524-000-005 Oct 2019",
        }
    ####
    originals = {url: item for url, item in editions.items() if "N61-1619-000-001" in item["edition"]}
    assert len(originals) == 2
    for item in originals.values():
        historical, backup = item["historical_capture"], item["matching_capture"]
        assert "/20211019192538id_/" in historical and "/20261225221153id_/" in backup
        assert checks[historical].edition == checks[backup].edition == item["edition"]
        assert checks[historical].sha256 != checks[backup].sha256 == item["sha256"]
    ####
    for grade in (58, 59, 60, 61, 71):
        sources = [s for s in catalog[f"hg1700ag{grade}"].sources() if str(s.url) in originals]
        assert len(sources) == 2
        for source in sources:
            edition = originals[str(source.url)]
            assert list(map(str, source.archive_urls[:2])) == [edition["historical_capture"], edition["matching_capture"]]
            if source.url.host == "www.honeywellaerospace.com":
                assert str(source.snapshot_url) == edition["matching_capture"]
            else:
                assert source.snapshot_url is None
            ####
        ####
    ####
    review = render()
    for device in ("livox_avia", "livox_mid_360"):
        for row in catalog[device].offerings:
            links = [c for c in citations(row, *records) if str(c.source.url).endswith("/calibration.md")]
            if row.profile == "m3dgr_experimental":
                calibration, = links
                assert calibration.capture and calibration.capture in review
                assert calibration.inspection and calibration.inspection.format == "markdown"
            else:
                assert not links
            ####
        ####
    ####
####


def test_parts_documents_preserve_page_locators() -> None:
    from examples.catalog_explorer import citations, registers, supplemental

    records = registers()
    editions = supplemental("pdf_editions")
    for name, page in (("cat_4336936", 4), ("trimble_gs510", 14), ("trimble_gs520", 14)):
        refs = citations(catalog[name].offerings[0], *records)
        source, = (c.source for c in refs if str(c.source.url).endswith(f"#page={page}"))
        item = editions[str(source.url).split("#")[0]]
        assert item["matching_capture"].endswith(f"#page={page}")
        assert item["matching_capture"] in map(str, source.archive_urls)
        assert records[0][item["matching_capture"]].sha256 == item["sha256"]
    ####
####


def test_cat_supporting_documents_are_separate_from_listing_captures() -> None:
    from examples.catalog_explorer import citations, registers, supplemental
    from examples.qualification.source_review import render

    related = supplemental("supporting_archives")
    records = registers()
    review = render()
    refs = citations(catalog["cat_5967347"].offerings[0], *records)
    for number, page in (("596-7347", 3), ("642-3881", 25)):
        url = f"https://parts.cat.com/en/catcorp/product/{number}"
        listing, = (c for c in refs if str(c.source.url) == url)
        assert listing.capture is None and url not in supplemental("alternate_pages")
        document = related[url]
        assert document["url"].endswith(f"#page={page}")
        assert document["url"] in review and len(document["sha256"]) == 64
        assert document["url"] not in map(str, listing.source.archive_urls)
    ####
####


def test_catalog_links_exclude_campaign_tracking() -> None:
    from urllib.parse import unquote

    from examples.catalog_explorer import citations, registers, supplemental

    records = registers()
    links = set(records[0]) | set(records[1])
    for row in catalog.offerings():
        for citation in citations(row, *records):
            links.add(str(citation.source.url))
            links.update(map(str, citation.source.archive_urls))
        ####
    ####
    for name in ("alternate_pages", "pdf_editions", "supporting_archives"):
        entries = supplemental(name)
        links.update(entries)
        for item in entries.values():
            if isinstance(item, str):
                links.add(item)
            else:
                links.update(value for value in item.values() if isinstance(value, str) and value.startswith("https://"))
            ####
        ####
    ####
    for link in links:
        assert "utm_source=" not in unquote(link).lower(), link
    ####
####
