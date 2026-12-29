"""Build the offline archive register and work list, including references outside model inputs."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
import re
from typing import Literal, Self
from urllib.parse import urldefrag, urlsplit

from pydantic import TypeAdapter, model_validator

from examples.qualification.source_review import claims
from imu_error_model import ProfileSource
from imu_catalog import catalog
from imu_catalog.qualification.scenarios import ShortNoiseCase, StressCase

from . import captures
from .allan.ledger import LINKS, RECOVERY, csv_text, read
from .contracts import Edition, ModelQualification
from .ingestion import Review
from .intake import Digest, Text, Url
from .records import Record, decode, manifest
from .software import check_binding

Offering = tuple[str, str]
Key = tuple[str, str | None]
WAYBACK = re.compile(r"https://web\.archive\.org/web/(\d{14})(?:id_)?/(https?://\S+)")
SEPARATOR = " | "


def original(link: str) -> str:
    """Allow a page anchor to vary. Preserve the exact path, query, case and protocol."""
    return urldefrag(link).url
####


def dated(link: str) -> str:
    """Return the embedded resource for an actual date. Calendars and submission links are discovery only."""
    match = WAYBACK.fullmatch(link)
    if match:
        datetime.strptime(match[1], "%Y%m%d%H%M%S")
        return original(match[2])
    ####
    return ""
####


def replay_id(link: str) -> str:
    """Navigation anchors and Wayback's unmodified-byte flag do not change the archived instant."""
    return re.sub(r"^https://web\.archive\.org/web/(\d{14})(?:id_)?/", r"\1/", original(link))
####


class Replay(Record):
    """A supplementary retrieval check. An observed page digest is separate from the model input digest."""

    url: Url
    archive_url: Url
    sha256: Digest
    checked_on: Text
    result: Literal[
        "byte_match", "page", "document", "incomplete", "other_edition", "live_match", "content_only", "mirror"
    ]
    note: Text

    @model_validator(mode="after")
    def direct(self) -> Self:
        datetime.strptime(self.checked_on, "%Y-%m-%d")
        if self.result == "content_only":
            check_binding(self.url, self.sha256, self.archive_url, None, None)
            return self
        ####
        if self.result == "live_match":
            if self.url == self.archive_url or urlsplit(self.archive_url).hostname == "web.archive.org":
                raise ValueError("Expected a different live retrieval route")
            ####
            return self
        ####
        archived = dated(self.archive_url)
        if not archived:
            raise ValueError("Missing timestamp on archive check")
        ####
        if self.result not in ("mirror", "other_edition") and urlsplit(archived)[1:] != urlsplit(self.url)[1:]:
            raise ValueError("Supplementary replay needs an exact date and original resource")
        ####
        return self
    ####
####


@dataclass
class Target:
    """Preserve different editions of a reused URL, including archive and recovery limitations."""

    url: str
    digest: str | None
    edition: Edition | None = None
    recording_lead: bool = False
    labels: set[str] = field(default_factory=set)
    citations: dict[Offering, set[str]] = field(default_factory=lambda: defaultdict(set))
    references: dict[Offering, set[str]] = field(default_factory=lambda: defaultdict(set))
    exact: set[str] = field(default_factory=set)
    inspected: set[str] = field(default_factory=set)
    rendered: set[str] = field(default_factory=set)
    candidates: set[str] = field(default_factory=set)
    discovery: set[str] = field(default_factory=set)
    related: set[str] = field(default_factory=set)
    context: set[str] = field(default_factory=set)
    alternates: set[str] = field(default_factory=set)
    notes: set[str] = field(default_factory=set)
    checks: list[Replay] = field(default_factory=list)
    content_archive: str | None = None

    @property
    def key(self) -> str:
        """Stable join key across the whole register, a single model export and the pending list."""
        return sha256((self.url + "\n" + (self.digest or "")).encode()).hexdigest()
    ####

    def cite(self, key: Offering, role: str, link: str) -> None:
        self.citations[key].add(role)
        self.references[key].add(link)
    ####

    def add_link(self, link: str) -> None:
        """Retain calendars and submission URLs as metadata only. Never fetch them."""
        if dated(link):
            self.candidates.add(link)
        else:
            self.discovery.add(link)
        ####
    ####

    def disposition(self) -> tuple[str, str]:
        """Return recovery status and next action. Only an empty action closes the retrieval task."""
        pinned = self.edition
        if pinned and pinned.retrieval_exception:
            if pinned.prefix_bytes or pinned.unverified_capture:
                return "partial", "Recover and verify the complete document"
            ####
            if pinned.content_archive:
                return "content_only", "Verify the pinned path in a dated repository snapshot"
            ####
            return "missing", "Find a dated copy of the cited edition"
        ####
        if self.exact:
            return "byte_match", ""
        ####
        if pinned and pinned.origin_visit:
            return "dated_repository", ""
        ####
        if self.rendered:
            return "render_match", ""
        ####
        if self.inspected and self.digest is None:
            return "reviewed_capture", ""
        ####
        if self.content_archive:
            return "content_only", "Verify the pinned path in a dated repository snapshot"
        ####
        if self.candidates:
            return "unverified", "Verify the replay and the cited edition"
        ####
        if any(check.result == "incomplete" for check in self.checks):
            return "incomplete", "Recover the document or page content in a dated capture"
        ####
        if self.related:
            return "related_only", "Find a matching capture of the cited resource"
        ####
        if self.recording_lead:
            return "missing", "Locate the recording and verify its identity before seeking a dated copy"
        ####
        return "missing", "Find a dated copy of the cited resource"
    ####

    def record(self) -> dict:
        """Keep links machine readable. Entries used as discovery aids cannot upgrade a model."""
        status, action = self.disposition()
        pinned = self.edition
        live = dated(self.url) or self.url
        calendar = "https://web.archive.org/web/*/" + live
        return dict(
            source_key=self.key,
            scope="pinned" if pinned else "recording_lead" if self.recording_lead else "supporting",
            url=self.url,
            original_url=live,
            sha256=self.digest,
            status=status,
            action=action,
            exact_archives=sorted(self.exact),
            reviewed_captures=sorted(self.inspected),
            rendered_matches=sorted(self.rendered),
            content_archive=pinned.content_archive if pinned else self.content_archive,
            origin_visit=pinned.origin_visit if pinned else None,
            visit_date=pinned.visit_date if pinned else None,
            alternate_live=sorted(self.alternates),
            context_links=sorted(self.context),
            search_only=calendar,
            discovery_only=sorted(self.discovery - {calendar}),
            unverified=sorted(self.candidates),
            related_only=sorted(self.related - self.exact - self.inspected - self.rendered),
            archived_landing_pages=pinned.archived_landing_pages.split(SEPARATOR)
            if pinned and pinned.archived_landing_pages
            else [],
            prefix_bytes=pinned.prefix_bytes if pinned else None,
            verified_prefix_archive=pinned.verified_prefix_archive if pinned else None,
            notes=sorted(self.notes),
            replay_checks=[check.model_dump(mode="json", exclude={"url"}) for check in self.checks],
        )
    ####
####


@dataclass
class ArchiveRegister:
    """One row per source and edition. Each model keeps its own roles, even when the link is shared."""

    targets: dict[Key, Target] = field(default_factory=dict)

    def target(self, link: str, digest: str | None = None) -> Target:
        url = original(link)
        return self.targets.setdefault((url, digest), Target(url, digest))
    ####

    def sources(self, key: Offering) -> list[dict]:
        """Return links used by one offering and identify context separately from assigned inputs."""
        return [
            dict(**entry.record(), roles=sorted(entry.citations[key]), references=sorted(entry.references[key]))
            for entry in self.ordered()
            if key in entry.citations
        ]
    ####

    def ordered(self) -> list[Target]:
        return sorted(self.targets.values(), key=lambda row: (row.url, row.digest or ""))
    ####

    def cited(self, link: str, device: str, profile: str | None = None) -> Target | None:
        """Resolve a specific catalog citation. Leave cross-profile edition conflicts unassigned."""
        url = original(link)
        matches = [
            t for t in self.targets.values()
            if t.url == url and any(
                key[0] == device and (profile is None or profile == key[1])
                and any(role.startswith("citation · ") for role in uses)
                for key, uses in t.citations.items()
            )
        ]
        return matches[0] if len(matches) == 1 else None
    ####

    def rows(self, *, pending: bool = False) -> list[dict]:
        """Project the same edition register into the complete or outstanding CSV table."""
        result = []
        for entry in self.ordered():
            record = entry.record()
            if pending and not record["action"]:
                continue
            ####
            record["replay_checks"] = [
                f"{check.checked_on} {check.result} {check.sha256} {check.archive_url}" for check in entry.checks
            ]
            result.append(
                dict(
                    scope=record.pop("scope"),
                    action=record.pop("action"),
                    status=record.pop("status"),
                    sources=SEPARATOR.join(sorted(entry.labels)),
                    url=record.pop("url"),
                    search_only=record.pop("search_only"),
                    devices=SEPARATOR.join(sorted({key[0] for key in entry.citations})),
                    roles=SEPARATOR.join(sorted({role for group in entry.citations.values() for role in group})),
                    **{k: SEPARATOR.join(v) if isinstance(v, list) else v for k, v in record.items()},
                    original_links=SEPARATOR.join(
                        sorted({link for group in entry.references.values() for link in group})
                    ),
                    offerings=SEPARATOR.join("/".join(key) for key in sorted(entry.citations)),
                )
            )
        ####
        return result
    ####

    def csv(self, *, pending: bool = False) -> bytes:
        """UTF-8, with the same columns even when every source is backed up."""
        rows = self.rows(pending=pending)
        if not rows:
            return csv_text([dict.fromkeys(self.rows()[0])]).splitlines(keepends=True)[0].encode()
        ####
        return csv_text(rows).encode()
    ####
####


def copies() -> tuple[Replay, ...]:
    """Read only reviewed supplemental checks. Existing archive receipts and imported research stay intact."""
    path = manifest().datasets["evidence.backups"].file
    data = decode(path.read_bytes())
    entries = TypeAdapter(tuple[Replay, ...]).validate_python(data)
    if len({(row.url, replay_id(row.archive_url)) for row in entries}) != len(entries):
        raise ValueError("Duplicate archive check")
    ####
    return entries
####


def backup_routes(device: str | None = None) -> dict[str, tuple[str, ...]]:
    """Map checked supplemental body hashes to direct retrieval links. Do not substitute a different edition."""
    receipts = copies()
    if device:
        from .ingestion import review

        receipts = tuple(
            check
            for target in inventory(review()).ordered()
            if any(name == device for name, _ in target.citations)
            for check in target.checks
        )
    ####
    matches: dict[str, list[str]] = defaultdict(list)
    for receipt in receipts:
        if receipt.result in ("incomplete", "other_edition"):
            continue
        ####
        # An archived page in the browser can include the Wayback toolbar and rewritten links.
        # Ask for its original response body when checking the recorded digest.
        link = WAYBACK.sub(r"https://web.archive.org/web/\1id_/\2", receipt.archive_url)
        if link not in matches[receipt.sha256]:
            matches[receipt.sha256].append(link)
        ####
    ####
    return {digest: tuple(urls) for digest, urls in sorted(matches.items())}
####


def _apply(register: ArchiveRegister, replay: Replay) -> None:
    """A checked page cannot resolve an edition conflict or establish receipt of a pinned file."""
    targets = [t for t in register.targets.values() if t.url == replay.url]
    # A different host can recover the exact document. A merely similar
    # edition at a mirror cannot satisfy a pinned digest.
    pinned_mirror = replay.result == "mirror" and any(t.digest for t in targets)
    if replay.result in ("byte_match", "live_match", "content_only") or pinned_mirror:
        targets = [t for t in targets if t.digest == replay.sha256]
    ####
    if len(targets) != 1:
        raise ValueError(f"Unassigned or ambiguous archive check for {replay.url}")
    ####
    target = targets[0]
    link = replay.archive_url
    if replay.result == "byte_match" or pinned_mirror:
        if target.edition and target.edition.retrieval_exception:
            raise ValueError("Update the pinned recovery record for a matching copy")
        ####
        target.exact.add(link)
    elif replay.result == "live_match":
        target.alternates.add(link)
    elif replay.result == "content_only":
        target.content_archive = link
    elif replay.result in ("page", "document", "mirror"):
        if target.digest:
            raise ValueError("Need a matching hash for the cited edition")
        ####
        target.inspected.add(link)
    else:
        target.related.add(link)
    ####
    target.notes.add(replay.note)
    target.checks.append(replay)
####


def _reference_pages(result: ArchiveRegister) -> None:
    """Keep source permalinks and recording leads without claiming any underlying data were recovered."""
    datasets = manifest().datasets
    # The public comment is a convenient way to read a pinned API response.
    # A link to the repository tree does not establish the revision's file bytes.
    for record in captures.book(datasets["allan.boxi_sources"].file).records:
        body = record.observation
        item = result.targets[original(str(body["url"])), record.sha256]
        for field_name in ("comment", "html_url", "pull_request", "pins"):
            value = body.get(field_name)
            if value:
                for link in value if isinstance(value, list) else [value]:
                    item.context.add(TypeAdapter(Url).validate_python(link))
                ####
            ####
        ####
    ####
    leads = read(datasets["lidar.dataset_leads"].file)
    for record in leads["recordings"]:
        url = TypeAdapter(Url).validate_python(record["url"])
        item = result.target(url, record["sha256"])
        item.recording_lead = True
        item.labels.add(f'{leads["dataset"]} · {record["id"]} · recording lead')
        item.context.add(leads["dataset_page"])
        item.notes.add(record["retrieval"])
        if not record["independently_analyzed"]:
            item.notes.add("Unassigned recording lead. The dataset page cannot establish recovery of this file.")
        ####
    ####
    repository = result.target(TypeAdapter(Url).validate_python(leads["m3dgr"]["url"]))
    repository.labels.add("M3DGR · project page")
####


def inventory(checked: Review) -> ArchiveRegister:
    """Collect every model input, claim, optional case, and register entry, including unassigned research."""
    result = ArchiveRegister()
    pdfs = read(LINKS / "pdf_editions.json")
    alternate = read(LINKS / "alternate_pages.json")
    supporting = read(LINKS / "supporting_archives.json")
    receipts = read(RECOVERY)["files"]
    for doc in checked.editions:
        item = result.target(doc.url, doc.sha256)
        item.edition = doc
        item.labels.add(doc.devices_or_editions)
        receipt = receipts.get(doc.sha256, {})
        if requested := receipt.get("requested_archive"):
            # A requested timestamp may redirect to an earlier capture of the same file.
            if dated(requested) != doc.url:
                raise ValueError(f"Archive request does not identify the cited file {doc.url}")
            ####
            item.discovery.add(requested)
            if receipt.get("warning"):
                item.notes.add(receipt["warning"])
            ####
        ####
        if doc.exact_archives:
            item.exact.update(doc.exact_archives.split(SEPARATOR))
        ####
        if doc.rendered_matches:
            item.rendered.update(doc.rendered_matches.split(SEPARATOR))
        ####
        if doc.retrieval_exception:
            item.notes.add(doc.retrieval_exception)
        ####
        if doc.alternate_live:
            item.alternates.add(doc.alternate_live)
        ####
        if doc.unverified_capture:
            item.related.add(doc.unverified_capture)
        ####
        for page in doc.archived_landing_pages.split(SEPARATOR):
            if url := dated(page):
                item.context.add(url)
            ####
        ####
    ####
    _reference_pages(result)

    # Index known editions before resolving any generic links. In particular a
    # page pointer may cite a document from a supplemental register only.
    pinned: dict[str, set[str]] = defaultdict(set)
    for url, digest in result.targets:
        if digest:
            pinned[url].add(digest)
        ####
    ####
    for study in checked.registers.values():
        for info in study.sources.values():
            if info.sha256:
                pinned[original(info.url)].add(info.sha256)
            ####
        ####
    ####

    def citation(link: str, record: ModelQualification | None = None) -> Target:
        url = original(link)
        if record:
            assigned = {d.sha256 for d in record.sources.documents if d.url == url}
            if len(assigned) == 1:
                return result.target(url, next(iter(assigned)))
            ####
        ####
        # Only an explicit edition or the sole catalog edition can resolve a generic reference.
        digest = pdfs.get(url, {}).get("sha256")
        if not digest and len(pinned[url]) == 1:
            digest = next(iter(pinned[url]))
        ####
        return result.target(url, digest)
    ####

    registered: dict[tuple[str, str], Target] = {}
    for dataset, study in checked.registers.items():
        for name, info in study.sources.items():
            item = result.target(info.url, info.sha256) if info.sha256 else citation(info.url)
            registered[dataset, name] = item
            item.labels.add(f"{dataset}/{name}")
            if info.title:
                item.labels.add(info.title)
            ####
            if info.revision:
                item.labels.add(info.revision)
            ####
            if info.archive_url:
                if info.archive_replay_verified and dated(info.archive_url):
                    item.inspected.add(info.archive_url)
                else:
                    item.add_link(info.archive_url)
                ####
            ####
            for field_name in ("retrieval_url", "pdf_url"):
                if isinstance(value := info.attributes.get(field_name), str) and original(value) != item.url:
                    item.alternates.add(value)
                ####
            ####
        ####
    ####

    def bind(source: ProfileSource, key: Offering, role: str, digest: str | None = None) -> None:
        url = str(source.url)
        item = result.target(url, digest) if digest else citation(url, checked.profiles.get(key))
        item.cite(key, role, str(source.url))
        if not item.labels:
            item.labels.add(source.role.value.replace("_", " ").capitalize())
        ####
        for link in source.archive_urls:
            item.add_link(str(link))
        ####
    ####

    # Keep company relationships separate from evidence about the instrument.
    companies = {name: catalog.manufacturer(name) for name in catalog.companies()}
    for company in companies.values():
        for relation in company.relationships:
            label = f"{company.name} · {relation.role.value.replace('_', ' ')} · {relation.company}"
            for source in relation.evidence.sources:
                item = citation(str(source.url))
                item.labels.add(label)
                for link in source.archive_urls:
                    item.add_link(str(link))
                ####
                for member in (*company.devices, *company.oem_devices):
                    for profile in catalog[member.name].profiles:
                        item.cite((member.name, profile), "company context · " + label, str(source.url))
                    ####
                ####
            ####
        ####
    ####

    for offering in catalog.offerings():
        key = offering.device, offering.profile
        for source, uses in claims(offering):
            bind(source, key, "citation · " + ", ".join(uses))
        ####
        device = catalog[offering.device]
        performance = device.estimates.get(offering.profile, device.estimates["nominal"]).published or device.published
        if performance and performance.source and performance.source.history_url:
            history = str(performance.source.history_url)
            item = citation(history)
            item.labels.add(f"{device.name} · documentation history")
            item.cite(key, "documentation history", history)
        ####
        for note in device.presentation.notes:
            if note.url and (not note.profiles or offering.profile in note.profiles):
                item = citation(str(note.url), checked.profiles.get(key))
                item.labels.add(note.text.removesuffix(" ↗"))
                item.cite(key, f"reader reference · {note.section}", str(note.url))
            ####
        ####
        record = checked.profiles.get(key)
        if record is None:
            continue
        ####
        for doc in record.sources.documents:
            result.target(doc.url, doc.sha256).cite(key, "model · " + doc.uses, doc.url)
        ####
        for doc in record.sources.other_device_research:
            result.target(doc.url, doc.sha256).cite(key, "context", doc.url)
        ####
        for dataset, study_record in record.evidence.contextual_studies.items():
            for name, info in study_record.sources.items():
                registered[dataset, name].cite(key, "context", info.url)
            ####
        ####
        for role, scenario in record.comparison.opt_in.items():
            source_hash = scenario.source_sha256 if isinstance(scenario, ShortNoiseCase) else None
            for source in scenario.document.metadata.sources:
                bind(source, key, role, source_hash)
            ####
            if isinstance(scenario, StressCase):
                for trace in scenario.traces:
                    result.target(trace.url, trace.source_sha256).cite(key, role, trace.url)
                ####
            ####
        ####
    ####

    checked_copies = {c.url: c for c in checked.evidence.captures}
    for item in result.targets.values():
        url = item.url
        if item.digest:
            matching = checked.evidence.source(url, item.digest)
            item.exact.update(c.url for c in matching.captures)
            item.rendered.update(c.url for c in matching.rendered_matches)
        ####
        if url in alternate:
            item.related.add(alternate[url])
        ####
        if url in supporting:
            item.related.add(supporting[url]["url"])
            item.notes.add(supporting[url]["note"])
        ####
        for link in item.candidates:
            if dated(link) != url:
                item.related.add(link)
            elif link in checked_copies:
                if item.digest is None:
                    item.inspected.add(link)
                elif item.digest != checked_copies[link].sha256:
                    item.related.add(link)
                ####
            ####
        ####
        if url in pdfs and pdfs[url]["sha256"] == item.digest:
            item.labels.add(pdfs[url]["edition"])
        ####
    ####
    for replay in copies():
        _apply(result, replay)
    ####
    for item in result.targets.values():
        resolved = {replay_id(link) for link in item.exact | item.inspected | item.rendered | item.related}
        item.candidates = {a for a in item.candidates if replay_id(a) not in resolved}
    ####
    return result
####
