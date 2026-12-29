"""Audit stored catalog citations and locally retained PDFs. No network requests."""

import csv
import json
from collections import Counter
from pathlib import Path
from urllib.parse import urldefrag

from examples.catalog_explorer import citations, local_pdfs, registers, supplemental
from examples.qualification.horizon import studies
from imu_catalog import catalog
from research.archives import inventory
from research.ingestion import review

ROOT = Path(__file__).resolve().parents[2]


def coverage():
    archives, public = registers()
    register = inventory(review())
    editions = supplemental("pdf_editions")
    alternates = supplemental("alternate_pages")
    supporting = supplemental("supporting_archives")
    local = set(local_pdfs(ROOT / "artifacts/source-pdfs"))
    lidar = json.loads((ROOT / "research/lidar/data/register.json").read_bytes())["sources"]
    supplied = {v["url"]: v for v in lidar.values() if v.get("sha256")}
    by_capture = {
        v["archive_url"]: v for v in supplied.values() if v.get("archive_url") and v.get("archive_replay_verified")
    }
    phones = json.loads((ROOT / "research/evidence/data/iphone.json").read_bytes())["sources"]
    replays = {r["archive_url"]: r for r in phones.values() if r["archive_replay_verified"]}
    debug = {d.name for d in catalog.debug_devices()}
    for row in catalog.offerings():
        for c in citations(row, archives, public):
            link = str(c.source.url)
            url = urldefrag(link).url
            target = register.cited(link, row.device, row.profile)
            if target is None:
                raise ValueError(f"Missing or ambiguous citation for {row.device}/{row.profile}: {link}")
            recovery = target.record()
            alternate = alternates.get(url, "")
            alternate_check = archives.get(alternate)
            check = c.inspection
            edition = editions.get(url, {})
            replay = replays.get(c.capture, {})
            file = supplied.get(url, {}) or by_capture.get(c.capture, {})
            result = c.public_check.result if c.public_check else ""
            status = []
            if target.checks:
                status.append("supplementary check · " + recovery["status"].replace("_", " "))
            elif not recovery["action"]:
                status.append("archive register · " + recovery["status"].replace("_", " "))
            if check:
                status.append("archive inspection recorded")
            if alternate:
                status.append("alternate PDF inspected" if alternate_check and alternate_check.format == "pdf" else "alternate page recorded")
            if edition:
                status.append("edition hash recorded")
                if edition.get("matching_capture"):
                    status.append("matching archive recorded")
                ####
            ####
            if replay:
                status.append("study replay recorded")
            if file or result.startswith("Supplied PDF matched"):
                status.append("supplied file")
            if result.startswith(("Cat listing reviewed", "HG9900 specifications", "D10152")):
                status.append("page or listing reviewed")
            role = c.source.role.value
            yield dict(
                device=row.device,
                profile=row.profile,
                kind="reference" if row.device in debug else "hardware",
                role=role,
                claims=" | ".join(c.supports),
                url=link,
                source_key=target.key,
                recovery_sha256=target.digest or "",
                recovery_status=recovery["status"],
                archive_action=recovery["action"],
                recovery_links=" | ".join(sorted(target.exact | target.inspected | target.rendered)),
                status=" | ".join(status) or ("response or index only" if result or c.capture else "no matched check"),
                public_result=result,
                public_date=c.public_check.checked_on if c.public_check else "",
                capture=c.capture or "",
                alternate_capture=alternate,
                alternate_edition=alternate_check.edition if alternate_check else "",
                alternate_sha256=alternate_check.sha256 if alternate_check else "",
                inspected=check.inspected_on if check else "",
                capture_edition=check.edition if check else "",
                warning=check.warning if check else "",
                archive_sha256=check.sha256 if check else replay.get("source_sha256") or "",
                match=edition.get("match", ""),
                matching_capture=edition.get("matching_capture", ""),
                historical_capture=edition.get("historical_capture", ""),
                supporting_document=supporting.get(url, {}).get("url", ""),
                edition=edition.get("edition") or file.get("revision") or replay.get("title", ""),
                edition_sha256=edition.get("sha256") or file.get("sha256") or "",
                local_hash_match=target.digest in local if target.digest else any(
                    d in local for d in [check.sha256 if check else None, edition.get("sha256"), file.get("sha256")]
                ),
                device_figure=row.device in studies(),
            )


def main():
    records = list(coverage())
    directory = ROOT / "artifacts"
    directory.mkdir(exist_ok=True)
    with (directory / "source-coverage.csv").open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    hardware = [r for r in records if r["kind"] == "hardware"]
    index = []
    for name in sorted({r["device"] for r in hardware}):
        rows = [r for r in hardware if r["device"] == name]
        direct = [r for r in rows if r["role"] == "datasheet"]

        def labels(key):
            return " | ".join(sorted({r[key] for r in direct if r[key]}))

        hashes = {r["archive_sha256"] for r in direct if r["archive_sha256"]}
        copies = {r["edition_sha256"] for r in direct if r["edition_sha256"]}
        if hashes & copies:
            status = "Matching SHA-256"
        elif "144 dpi" in labels("match"):
            status = "Matching text and rendered pages"
        elif hashes:
            status = "Archive inspection recorded"
        elif copies:
            status = "Edition or supplied file hash"
        elif labels("alternate_sha256"):
            status = "Alternate PDF inspected"
        elif direct:
            status = "Index only"
        elif any(r["role"] == "part_listing" for r in rows):
            status = "Listing only"
        else:
            status = "Research paper" if any("study replay" in r["status"] for r in rows) else "No direct check"
        index.append(
            dict(
                device=name,
                family=catalog[name].identity.family,
                profiles=len({r["profile"] for r in rows}),
                device_source=status,
                capture_edition=labels("capture_edition"),
                alternate_capture=labels("alternate_capture"),
                alternate_edition=labels("alternate_edition"),
                edition=labels("edition"),
                revision_warning=labels("warning"),
                direct_local_pdf=any(r["local_hash_match"] for r in direct),
                digitized_allan=name in studies(),
                unchecked_urls=len({r["url"] for r in rows if r["status"] == "no matched check"}),
                citations_awaiting_archive=len({r["source_key"] for r in rows if r["archive_action"]}),
            )
        )
    with (directory / "device-source-review.csv").open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=list(index[0]))
        writer.writeheader()
        writer.writerows(index)
    print(len(index), Counter(r["device_source"] for r in index))
    print("Distinct hardware citation URLs", len({r["url"] for r in hardware}))
    print("Matched local datasheet", sum(r["direct_local_pdf"] for r in index))


if __name__ == "__main__":
    main()
