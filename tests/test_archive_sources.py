import json
from datetime import datetime, timezone
from pathlib import Path

from imu_error_model import DeviceKind, ProfileSource, SourceRole, catalog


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
        assert device.documentation
        public_urls.update(str(s.url) for s in device.documentation)
        if all(s.role == SourceRole.PART_LISTING for s in device.documentation):
            listing_only.add(device.name)
        else:
            assert any(s.role == SourceRole.DATASHEET for s in device.documentation)
        ####
        captures.update(str(s.snapshot_url) for s in device.documentation if s.snapshot_url)
    ####
    assert listing_only == {
        "cat_3338538", "cat_4336936", "cat_5630598", "cat_5967347", "cat_6700535", "trimble_gs510",
    }
    register = Path(__file__).resolve().parents[1] / "examples/imu_profiles/archive_checks.json"
    checks = json.loads(register.read_text(encoding="utf-8"))
    pages = {str(s.snapshot_url) for s in catalog["hg9900"].documentation if s.role == SourceRole.SPECIFICATION and s.snapshot_url}
    assert len(pages) == 1
    assert set(checks) == captures - pages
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
        if "SBG-Pulse-" in url:
            assert not capture
            assert all(item["sha256"] != c["sha256"] for c in checks.values())
        ####
    ####
    pages = supplemental("alternate_pages")
    assert set(pages) <= urls
    assert all(link.startswith("https://web.archive.org/web/") for link in pages.values())
####
