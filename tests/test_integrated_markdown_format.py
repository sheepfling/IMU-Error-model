import json
from pathlib import Path

from scripts.check_markdown import FORBIDDEN, link_target_error, source_text


def test_archive_urls_and_readable_citations_keep_local_paths_out() -> None:
    receipts = Path("research/evidence/data/backups.json")
    items = json.loads((Path(__file__).parents[1] / receipts).read_text(encoding="utf-8"))
    # A guide filename in the public register must still fail as an unqualified local path.
    entry = next(item for item in items if FORBIDDEN.search(item["archive_url"]) and FORBIDDEN.search(item["note"]))
    filename = entry["archive_url"].rsplit("/", 1)[-1]
    checked = source_text(receipts, json.dumps([entry, {"url": filename, "note": "local/" + filename, "other": filename}]))
    assert [key for key, line in checked if FORBIDDEN.search(line)] == [
        "/1/url", "/1/note", "/1/other"
    ]
####


def test_profile_research_can_link_public_evidence() -> None:
    source = "https://parts.cat.com/en/catcorp/product/563-0598"
    assert link_target_error(source, evidence=True) is None
    assert link_target_error(source)
    for invalid in ["http://example.org", "file:///tmp/local", "//example.org", "https:///missing", "/tmp/local"]:
        assert link_target_error(invalid, evidence=True)
    ####
####
