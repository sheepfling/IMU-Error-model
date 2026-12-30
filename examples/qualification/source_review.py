"""Generate an offline index of public hardware references and dated captures."""

import json
from html import escape
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, TypeAdapter

from imu_error_model import ProfileSource, SourceRole
from imu_catalog import Catalog, DeviceKind, ProfileOffering, catalog


class PublicCheck(BaseModel, extra="forbid"):
    checked_on: str
    result: str
####


class Inspection(BaseModel, extra="forbid"):
    format: Literal["pdf", "html", "markdown"] = "pdf"
    edition: str
    inspected_on: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    warning: str
####


def link(url: str, label: str) -> str:
    return f'<a href="{escape(url)}" target="_blank" rel="noreferrer">{escape(label)}</a>'
####


def route(url: str, purpose: str) -> str:
    """Distinguish multiple archived or live references to the same subject."""
    from research.archives import dated

    live = dated(url)
    host = urlsplit(live or url).netloc
    if live:
        stamp = url.split("/")[4]
        host += f" · {stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}"
    ####
    return link(url, f"{purpose} · {host}")
####


def registers() -> tuple[dict[str, Inspection], dict[str, PublicCheck]]:
    register = (Path(__file__).parents[1] / "imu_profiles") / "archive_checks.json"
    checks = TypeAdapter(dict[str, Inspection]).validate_json(register.read_bytes())
    public_checks = TypeAdapter(dict[str, PublicCheck]).validate_json(
        register.with_name("public_checks.json").read_bytes()
    )
    return checks, public_checks
####


def claims(row: ProfileOffering, index: Catalog = catalog) -> list[tuple[ProfileSource, tuple[str, ...]]]:
    """Collect the cited source and all uses of its URL, including part and relationship claims."""
    device = index[row.device]
    sources: dict[str, ProfileSource] = {}
    uses: dict[str, list[str]] = {}

    def add(source: ProfileSource, claim: str) -> None:
        url = str(source.url)
        if url not in sources or sources[url].role == SourceRole.REFERENCE:
            sources[url] = source
        ####
        labels = uses.setdefault(url, [])
        if claim not in labels:
            labels.append(claim)
        ####
    ####

    if device.identity.kind == DeviceKind.SYNTHETIC and device.name in catalog:
        return []
    ####
    for source in row.sources:
        add(source, "Profile reference" if source.role == SourceRole.REFERENCE else
            "Assembly identity" if source.role == SourceRole.PART_LISTING else "Profile documentation")
    ####
    estimate = device.estimates.get(row.profile, device.estimates["nominal"])
    published = estimate.published or device.published
    if published and published.source:
        add(published.source, "Published performance")
    ####
    if published and published.package:
        add(published.package.source, "Physical package")
    ####
    for source in device.documentation:
        if str(source.url) not in sources:
            add(source, "Other device documentation")
        ####
    ####
    for part in device.identity.part_numbers:
        for source in part.evidence.sources:
            add(source, f"{part.issuer} {part.number} · {part.evidence.kind.value}")
        ####
    ####
    for relation in device.identity.relationships:
        for source in relation.evidence.sources:
            add(source, f"{relation.kind.value.replace('_', ' ')} {relation.target} · {relation.evidence.kind.value}")
        ####
    ####

    return [(source, tuple(uses[url])) for url, source in sources.items()]
####


def render() -> str:
    from research.archives import inventory
    from research.ingestion import review

    register = inventory(review())
    checks, public_checks = registers()
    directory = (Path(__file__).parents[1] / "imu_profiles")
    editions = json.loads((directory / "pdf_editions.json").read_bytes())
    supporting = json.loads((directory / "supporting_archives.json").read_bytes())
    devices = catalog.search(kind=DeviceKind.HARDWARE)
    rows = []
    for device in devices:
        references = []
        parts = device.identity.part_numbers
        sources = {str(s.url): s for s in device.sources()}
        for offering in device.offerings:
            for source in offering.sources:
                sources.setdefault(str(source.url), source)
            ####
        ####
        for claim in (*parts, *device.identity.relationships):
            for source in claim.evidence.sources:
                sources.setdefault(str(source.url), source)
            ####
        ####
        for source in sources.values():
            label = source.role.value.replace("_", " ")
            numbers = [p.number for p in parts if any(s.url == source.url for s in p.evidence.sources)]
            public = link(str(source.url), f"{', '.join(numbers) or label} · {source.url.host}")
            result = public_checks.get(str(source.url))
            if result:
                public += f" ({escape(result.result)}, {escape(result.checked_on)})"
            ####
            history = link(source.wayback_history, "History")
            capture = "No dated capture"
            info = ""
            if source.snapshot_url and source.snapshot_time:
                url = str(source.snapshot_url)
                capture = link(url, source.snapshot_time.strftime("%Y-%m-%d %H:%M:%S UTC"))
                check = checks.get(url)
                info = "Indexed only"
                if check:
                    info = (f"{escape(check.edition)} <strong>{escape(check.warning)}</strong>"
                            f"<details><summary>Inspected {escape(check.inspected_on)}</summary>"
                            f"SHA-256 <code>{check.sha256}</code></details>")
                ####
            ####
            for backup in source.archive_urls:
                url = str(backup)
                if url in checks and backup != source.snapshot_url:
                    label = "Other edition" if url.endswith("/" + str(source.url)) else "Alternate URL"
                    if source.url.host == "parts.cat.com":
                        label = "Historical CAT listing (Spanish)" if "/es/" in url else "Historical CAT listing"
                    ####
                    extra = link(url, f"{label} · {checks[url].edition}")
                    capture = f"{capture} · {extra}" if source.snapshot_url else extra
                ####
            ####
            edition = editions.get(str(source.url), {})
            if historical := edition.get("historical_capture"):
                backup = edition["matching_capture"]
                capture = link(historical, "Historical PDF · " + historical.split("/")[4][:4])
                capture += " · " + link(backup, "Byte-matched backup · " + backup.split("/")[4][:4])
                info = (f"{escape(edition['edition'])} · {escape(checks[historical].warning)}"
                        f"<details><summary>SHA-256</summary>Historical <code>{checks[historical].sha256}</code>"
                        f"<br>Backup <code>{checks[backup].sha256}</code></details>")
            ####
            if related := supporting.get(str(source.url)):
                capture += " · " + link(related["url"], "Supporting evidence · " + related["label"])
                info = escape(related["note"])
            ####
            target = register.cited(str(source.url), device.name)
            if target:
                backups = sorted(target.exact | target.inspected | target.rendered)
                if backups and capture == "No dated capture":
                    capture = link(backups[0], "Byte-matched archive" if target.exact else "Reviewed archive")
                ####
                if action := target.disposition()[1]:
                    info += f"<small> Archive pending · {escape(action)}.</small>"
                ####
            ####
            references.append(f"<p>{public} · {history} · {capture}<br>{info}</p>")
        ####
        names = " · ".join([device.name, *device.identity.aliases, *(p.number for p in parts)])
        rows.append(f"<tr><th>{escape(names)}</th><td>{''.join(references)}</td></tr>")
    ####
    queue = []
    for item in register.ordered():
        name, action = item.disposition()
        if not action:
            continue
        ####
        meta = item.record()
        devices_using_source = {device for device, _ in item.citations}
        devices_named = {catalog[key].presentation.display_name or key for key in devices_using_source}
        labels = " · ".join(sorted(devices_named or item.labels))
        descriptors = " · ".join(sorted((item.labels | devices_using_source) - devices_named)) if devices_named else ""
        links = [link(item.url, "Cited resource"), link(meta["search_only"], "Search captures")]
        links.extend(route(url, "Context") for url in sorted(item.context))
        links.extend(route(url, "Alternate route") for url in sorted(item.alternates))
        notes = " ".join(sorted(item.notes))
        other = [route(url, "Related only") for url in sorted(item.related)]
        other.extend(route(url, "Unverified capture") for url in sorted(item.candidates))
        if meta["content_archive"]:
            other.append(link(meta["content_archive"], "File contents"))
        ####
        if meta["verified_prefix_archive"]:
            other.append(link(meta["verified_prefix_archive"], "Partial file"))
        ####
        other.extend(route(url, "Archived landing page") for url in meta["archived_landing_pages"])
        queue.append(
            f'<tr><th scope="row">{escape(labels)}<br><small>{meta["scope"].replace("_", " ")}</small></th>'
            f'<td><b>{escape(action)}</b><p>{escape(notes)}</p>{" · ".join(links)}'
            f'<details><summary>Source details</summary>{name.replace("_", " ")}<br>'
            f'{escape(descriptors)}<br><code>{escape(item.url)}</code><br><code>{item.digest or "No pinned digest"}</code>'
            f'<p>{" · ".join(other)}</p></details></td></tr>'
        )
    ####
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>IMU source review</title>
<style>
body{{max-width:960px;margin:auto;font:16px/1.5 system-ui;color:#183448;padding:1em}}
table{{width:100%;border-collapse:collapse}} th,td{{text-align:left;border-top:1px solid #adc;padding:1em}}
a{{color:#065c95}} strong{{color:#a43806}} summary{{cursor:pointer}} code{{overflow-wrap:anywhere}}
input{{font:inherit;padding:.5em;width:100%;box-sizing:border-box}}
th,td{{overflow-wrap:anywhere;vertical-align:top}} table{{table-layout:fixed}} th:first-child{{width:30%}}
summary{{padding:.45em 0;color:#00685d;font-weight:600}} a{{text-underline-offset:.15em}}
@media(max-width:600px){{
 thead{{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}}
 table,tbody,tr:not([hidden]),th,td{{display:block}} th:first-child{{width:auto}}
 th{{padding:.7em 0 .2em}} td{{padding:.25em 0 .75em;border:0}} small{{font-weight:400}}
}}
p{{margin:.4em 0}} @media print{{tr{{break-inside:avoid}}}}
</style>
<h1>IMU source review</h1><p>{len(devices)} hardware entries including inactive estimates.
Public links include available review dates. Access may vary by client.
History opens a search. Timestamps open archived copies. Inspection identifies the file only.
Check each grade and condition before accepting parameters. Part listings may omit inertial performance.</p>
<input type="search" aria-label="Search sources" placeholder="Filter by model, part number or source">
<output aria-live="polite"></output>
<details id="archive-needed"><summary>Sources awaiting archiving ({len(queue)})</summary>
<p>Preserve the cited edition. A link to a study does not establish retrieval of its recordings.</p>
<table><thead><tr><th>Source</th><th>Next action and links</th></tr></thead>
<tbody>{''.join(queue)}</tbody></table></details>
<table><thead><tr><th>Model</th><th>Public link · Archive · Edition</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<script>
const normalize=s=>s.toLowerCase().replace(/[^a-z0-9]/g,'');
const pending=document.getElementById('archive-needed');
if(location.hash==='#archive-needed')pending.open=true;
document.querySelector('input').oninput=e=>{{
 const query=normalize(e.target.value);
 for(const row of document.querySelectorAll('tbody tr'))
  row.hidden=!normalize(row.textContent).includes(query);
 const remaining=pending.querySelectorAll('tbody tr:not([hidden])').length;
 const models=document.querySelectorAll('body > table tbody tr:not([hidden])').length;
 document.querySelector('output').textContent=query ? remaining+' pending · '+models+(models===1?' device':' devices') : '';
}};
</script></html>"""
####


if __name__ == "__main__":
    output = Path("artifacts/source-review.html")
    output.parent.mkdir(exist_ok=True)
    output.write_text(render(), encoding="utf-8")
    print(output.resolve())
####
