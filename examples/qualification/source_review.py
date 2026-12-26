"""Generate an offline index of public hardware references and dated captures."""

import json
from html import escape
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, TypeAdapter

from imu_error_model import DeviceKind, catalog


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


def registers() -> tuple[dict[str, Inspection], dict[str, PublicCheck]]:
    register = (Path(__file__).parents[1] / "imu_profiles") / "archive_checks.json"
    checks = TypeAdapter(dict[str, Inspection]).validate_json(register.read_bytes())
    public_checks = TypeAdapter(dict[str, PublicCheck]).validate_json(
        register.with_name("public_checks.json").read_bytes()
    )
    return checks, public_checks
####


def render() -> str:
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
            references.append(f"<p>{public} · {history} · {capture}<br>{info}</p>")
        ####
        names = " · ".join([device.name, *device.identity.aliases, *(p.number for p in parts)])
        rows.append(f"<tr><th>{escape(names)}</th><td>{''.join(references)}</td></tr>")
    ####
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>IMU source review</title>
<style>
body{{max-width:960px;margin:auto;font:16px/1.5 system-ui;color:#183448;padding:1em}}
table{{width:100%;border-collapse:collapse}} th,td{{text-align:left;border-top:1px solid #adc;padding:1em}}
a{{color:#065c95}} strong{{color:#a43806}} summary{{cursor:pointer}} code{{overflow-wrap:anywhere}}
input{{font:inherit;padding:.5em;width:100%;box-sizing:border-box}}
th,td{{overflow-wrap:anywhere}} table{{table-layout:fixed}} th:first-child{{width:30%}}
@media(max-width:600px){{th,td{{padding:.4em}}}}
p{{margin:.4em 0}} @media print{{tr{{break-inside:avoid}}}}
</style>
<h1>IMU source review</h1><p>{len(devices)} hardware entries including inactive estimates.
Public links include available review dates. Access may vary by client.
History opens a search. Timestamps open archived copies. Inspection identifies the file only.
Check each grade and condition before accepting parameters. Part listings may omit inertial performance.</p>
<input type="search" aria-label="Search sources" placeholder="Filter by model, part number or source">
<table><thead><tr><th>Model</th><th>Public link · Archive · Edition</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<script>
const normalize=s=>s.toLowerCase().replace(/[^a-z0-9]/g,'');
document.querySelector('input').oninput=e=>{{
 for(const row of document.querySelectorAll('tbody tr'))
  row.hidden=!normalize(row.textContent).includes(normalize(e.target.value));
}};
</script></html>"""
####


if __name__ == "__main__":
    output = Path("artifacts/source-review.html")
    output.parent.mkdir(exist_ok=True)
    output.write_text(render(), encoding="utf-8")
    print(output.resolve())
####
