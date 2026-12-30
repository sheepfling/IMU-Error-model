"""The archive work list must cover every cited edition without upgrading other files or search links."""

from collections import Counter
from collections.abc import Iterator
from io import StringIO
import csv
import json

import pytest

from examples.qualification.source_review import claims
from imu_catalog import catalog
from research import archives, ingestion, recovery
from research.allan import ledger
from research.records import manifest


@pytest.fixture(scope="module")
def checked() -> ingestion.Review:
    return ingestion.review()
####


@pytest.fixture(scope="module")
def links(checked: ingestion.Review) -> archives.ArchiveRegister:
    return archives.inventory(checked)
####


def test_all_source_uses_are_retained(checked: ingestion.Review, links: archives.ArchiveRegister) -> None:
    pinned = {(row.url, row.sha256) for row in checked.editions}
    assert pinned == {key for key, row in links.targets.items() if row.edition}
    assert {entry.url for entry in links.ordered()} >= {
        archives.original(s.url) for register in checked.registers.values() for s in register.sources.values()
    }
    for offering in catalog.offerings():
        key = offering.device, offering.profile
        assigned = links.sources(key)
        assert {str(s.url) for s, _ in claims(offering)} <= {ref for row in assigned for ref in row["references"]}
        for source, _ in claims(offering):
            entry = links.cited(str(source.url), *key)
            assert entry and str(source.url) in entry.references[key]
            archives_found = entry.exact | entry.inspected | entry.rendered | entry.candidates | entry.related
            preserved = {archives.replay_id(url) for url in archives_found | entry.discovery}
            assert {archives.replay_id(str(url)) for url in source.archive_urls} <= preserved
        ####
        for role, case in checked.profiles[key].comparison.opt_in.items():
            for source in case.document.metadata.sources:
                assert any(role in row["roles"] and str(source.url) in row["references"] for row in assigned)
            ####
        ####
    ####
    figure = next(row for row in links.sources(("ADIS16475-2", "nominal")) if "short_noise_case" in row["roles"])
    assert any(ref.endswith("#page=10") for ref in figure["references"])
    assert figure["sha256"] and figure["exact_archives"]
    assert all("/web/*/https://web.archive.org" not in row["search_only"] for row in links.rows())
####


def test_no_source_or_archive_in_the_reviewed_inputs_falls_out_of_the_register(links: archives.ArchiveRegister) -> None:
    """Check URL fields and dictionary keys, even outside the parameter-source schemas."""
    def urls(value: object) -> Iterator[str]:
        if isinstance(value, dict):
            for key, item in value.items():
                yield from urls(key)
                yield from urls(item)
            ####
        elif isinstance(value, list):
            for element in value:
                yield from urls(element)
            ####
        elif isinstance(value, str) and value.startswith(("https://", "http://")):
            yield archives.replay_id(value)
        ####
    ####

    paths = {path for _, _, path in ledger.reviewed_paths()}
    paths.update(dataset.file for dataset in manifest().datasets.values())
    bundled = ledger.ROOT / "packages/imu-catalog/src/imu_catalog/data/example_profiles"
    paths.update((bundled / "catalog.json", bundled / "presentation.json"))
    exported = {
        archives.replay_id(link)
        for row in links.rows()
        for value in row.values() if isinstance(value, str)
        for link in value.split(archives.SEPARATOR)
    }
    for path in sorted(paths):
        if path.suffix == ".json":
            assert set(urls(json.loads(path.read_bytes()))) <= exported, path
        elif path.suffix == ".csv":
            with path.open(encoding="utf-8", newline="") as stream:
                assert set(urls(list(csv.reader(stream)))) <= exported, path
            ####
        ####
    ####
####


def test_pending_is_exact_complement_of_recovered(checked: ingestion.Review, links: archives.ArchiveRegister) -> None:
    all_rows = list(csv.DictReader(StringIO(links.csv().decode())))
    queue = list(csv.DictReader(StringIO(links.csv(pending=True).decode())))
    assert queue == [row for row in all_rows if row["action"]]
    assert {row["scope"] for row in queue} == {"pinned", "supporting", "recording_lead"}
    assert {(r["url"], r["sha256"]) for r in queue if r["scope"] == "pinned"} == {
        (doc.url, doc.sha256) for doc in checked.editions if doc.retrieval_exception
    }
    assert len(all_rows) == len(links.targets) == len({row["source_key"] for row in all_rows})
    assert {d.sha256 for d in checked.editions if d.retrieval_exception} <= {r["sha256"] for r in queue}
    assert all(row["url"] and row["search_only"].endswith(row["original_url"]) for row in queue)
    assert all(not (r["exact_archives"] or r["rendered_matches"] or r["origin_visit"]) for r in queue)
    for item in links.ordered():
        if item.disposition()[1]:
            continue
        ####
        assert item.exact or item.rendered or (item.inspected and not item.digest) or (
            item.edition and item.edition.origin_visit and item.edition.visit_date
        )
    ####
    assert sum(len(target.checks) for target in links.ordered()) == len(archives.copies())
####


def test_review_reports_share_the_edition_queue(links: archives.ArchiveRegister) -> None:
    from html import escape

    from examples.qualification.source_review import render
    from research.evidence.source_coverage import coverage

    report = render().split('<details id="archive-needed">')[1].split("</table>")[0]
    work = links.rows(pending=True)
    assert f"Sources awaiting archiving ({len(work)})" in report
    for row in work:
        assert escape(row["url"]) in report and escape(row["action"]) in report
        if row["devices"]:
            assert all(escape(name) in report for name in row["devices"].split(archives.SEPARATOR))
        ####
    ####
    for citation in coverage():
        source = links.cited(str(citation["url"]), str(citation["device"]), str(citation["profile"]))
        assert source and source.key == citation["source_key"]
        assert source.disposition() == (citation["recovery_status"], citation["archive_action"])
        if not citation["archive_action"]:
            assert citation["status"] not in ("response or index only", "no matched check")
        ####
    ####
####


def test_reused_urls_and_incomplete_or_unrelated_evidence(links: archives.ArchiveRegister) -> None:
    def one(fragment: str) -> dict:
        row, = [item.record() for item in links.ordered() if fragment in item.url]
        return row
    ####

    repeated = Counter(item.url for item in links.ordered())
    for name in ("SBG-Pulse-40-MK012EN.pdf", "SBG-Pulse-80-MK062EN.pdf"):
        url, = [u for u in repeated if u.endswith(name)]
        a, b = [row for row in links.ordered() if row.url == url]
        assert a.key != b.key and a.digest != b.digest
        assert a.exact and b.exact and a.exact.isdisjoint(b.exact)
    ####
    for path in ("kudos.dfo.no/dokument/", "ri_thesis_20260505225109.pdf"):
        row = one(path)
        assert row["archived_landing_pages"] and row["action"] and not row["exact_archives"]
    ####
    oxford = one("files/dxd07gt363")
    assert oxford["prefix_bytes"] == 46_349_618 and oxford["verified_prefix_archive"] and oxford["action"]
    study = one("HG1900HG1930_Performance_Analysis.pdf")
    assert study["status"] == "byte_match" and not study["action"]
    assert "20160912143047" in study["exact_archives"][0]
    assert {r["result"] for r in study["replay_checks"]} == {"incomplete", "mirror"}
    assert "20240222114648" in study["related_only"][0]
    assert one("2371563122")["context_links"][0].endswith("#issuecomment-2371563122")
    assert one("github.com/sjtuyinjie/M3DGR")["status"] == "reviewed_capture"
    requested = one("MTi%20600-series%20Datasheet.pdf")
    assert "20261226044605" in requested["discovery_only"][0]
    assert "20261205210014" in requested["exact_archives"][0]
    assert not any("20261226044605" in url for url in requested["exact_archives"])
    assert one("/OEM-HG1930/OEM-HG1930.pdf")["status"] == "byte_match"
    for device, slug in (("sbg_pulse_40", "legacy-pulse-40-v1"), ("sbg_pulse_40_v2", "pulse-40-oem")):
        history, = [s for s in links.sources((device, "nominal")) if "documentation history" in s["roles"]]
        assert slug in history["url"] and history["status"] == "reviewed_capture"
    ####
    leads = [item for item in links.ordered() if item.url.endswith(".bag")]
    assert len(leads) == 3
    assert all(item.disposition()[1] and not item.citations and item.context for item in leads)
    assert one("/en/catcorp/product/596-7347")["status"] == "incomplete"
    assert one("/en/catcorp/product/670-0535")["status"] == "reviewed_capture"
    assert one("/es/catcorp/product/670-0535")["action"]
    assert one("ADIS16575-16576-16577.pdf")["status"] == "related_only"
    xsens = one("/xsens_mti-630-ahrs_datasheet.pdf")
    assert xsens["content_archive"] and xsens["alternate_live"] and xsens["action"]
    icm = one("/ICM-20948-datasheet.pdf")
    assert icm["status"] == "byte_match" and icm["alternate_live"]
    assert any("invensense.tdk.com/" in url for url in icm["exact_archives"])
    assert all(row["sha256"] == icm["sha256"] for row in icm["replay_checks"])
    assert set(icm["exact_archives"]).isdisjoint(one("/ds-000189-icm-20948-datasheet-2024.pdf")["exact_archives"])
####


def test_discovery_and_bad_replay_cannot_close_an_edition() -> None:
    url = "https://example.com/a.pdf"
    book = archives.ArchiveRegister()
    target = book.target(url + "#page=10", "a" * 64)
    assert target is book.target(url, "a" * 64)
    timestamp = "20260302010203"
    link = f"https://web.archive.org/web/{timestamp}/{url}"
    values = dict(url=url, archive_url=link, result="byte_match", checked_on="2026-12-27", sha256=target.digest, note="test")
    for invalid in (link.replace(timestamp, "*"), link.replace(timestamp, "20260230000000"), link + "?another=1"):
        with pytest.raises(ValueError):
            archives.Replay.model_validate(dict(values, archive_url=invalid))
        ####
    ####
    target.add_link(link.replace(timestamp, "*"))
    target.add_link(f"https://web.archive.org/save/{url}")
    assert target.disposition()[0] == "missing"
    target.add_link(link)
    assert target.disposition()[0] == "unverified"
    assert archives.replay_id(link) == archives.replay_id(link.replace(timestamp, timestamp + "id_") + "#page=4")
    assert archives.replay_id(link) != archives.replay_id(link.replace(timestamp, "20260302010204"))
    for override in ({"sha256": "b" * 64}, {"result": "document"}):
        with pytest.raises(ValueError):
            archives._apply(book, archives.Replay.model_validate(dict(values, **override)))
        ####
    ####
    mirror = link.replace("example.com", "example.org")
    with pytest.raises(ValueError, match="Unassigned"):
        archives._apply(book, archives.Replay.model_validate(dict(values, result="mirror", archive_url=mirror, sha256="b" * 64)))
    ####
    archives._apply(book, archives.Replay.model_validate(values))
    assert target.disposition() == ("byte_match", "")
    assert len(book.csv(pending=True).splitlines()) == 1
####


def test_backup_recovery_only_retrieves_checked_content(monkeypatch: pytest.MonkeyPatch) -> None:
    routes = archives.backup_routes()
    assert set(routes) == {r.sha256 for r in archives.copies() if r.result not in ("incomplete", "other_edition")}
    assert all(("/web/" not in link or "id_/" in link) and "/save/" not in link for urls in routes.values() for link in urls)
    assert routes.keys() > archives.backup_routes("hg9900").keys() > set()
    assert not archives.backup_routes("unknown-device")
    monkeypatch.setattr(recovery, "local_files", lambda paths, keys: {})
    monkeypatch.setattr(recovery, "retrieve", lambda *args, **kw: pytest.fail("Unexpected network access"))
    assert recovery.main(["--backups"]) == 1
    with pytest.raises(SystemExit):
        recovery.main(["--prefixes", "--backups"])
    ####
####
