"""Reproduce the offline characterization gallery from SHA-pinned sources."""

import argparse
from hashlib import sha256
from html import escape
import json
from pathlib import Path
from typing import Any
from urllib.request import urlopen
from zipfile import ZipFile

from research import captures
from imu_error_model.qualification import load_ledger

MANIFEST = (Path(__file__).parents[1] / "data/clips.json")


def source_path(root: Path, key: str, source: dict[str, Any], fetch: bool) -> Path:
    ext = source["format"]
    path = root / ("source-images" if ext == "png" else "source-pdfs") / f"{key}.{ext}"
    if not path.exists() and fetch:
        # A calendar URL or a newer edition is never an acceptable replacement.
        links = load_ledger().source(source["url"], key)
        urls = [c.url for c in links.captures] + [source.get("archive"), source["url"]]
        failures = []
        for url in dict.fromkeys(urls):
            if not url:
                continue
            try:
                with urlopen(url, timeout=60) as response:
                    data = response.read()
            except OSError as exc:
                failures.append(f"{url} ({exc})")
                continue
            if sha256(data).hexdigest() == key:
                break
            failures.append(f"{url} (different bytes)")
        else:
            raise ValueError(f"No matching source for {source['edition']}: {', '.join(failures)}")
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
    if sha256(path.read_bytes()).hexdigest() != key:
        raise ValueError(f"Unexpected source bytes in {path}")
    return path


def render(path: Path, clip: dict[str, Any]) -> bytes:
    import pymupdf

    native = path.suffix == ".png"
    unit = "px" if native else "pt"
    crop = pymupdf.Rect(clip["crop_" + unit])
    frame = pymupdf.Rect(clip.get("frame_" + unit, crop))
    if frame.is_empty or not crop.contains(frame):
        raise ValueError(f"Invalid frame in {clip['file']}")
    if native:
        image = pymupdf.Pixmap(str(path))
        if crop != image.irect:
            raise ValueError("Native image dimensions changed")
        return path.read_bytes()
    with pymupdf.open(path) as doc:
        if not 1 <= clip["page"] <= len(doc):
            raise ValueError("Invalid page")
        page = doc[clip["page"] - 1]
        if not page.rect.contains(crop) or list(page.rect)[2:] != clip["page_size_pt"]:
            raise ValueError(f"Invalid page or crop in {clip['file']}")
        return page.get_pixmap(clip=crop, dpi=216).tobytes("png")


def card(c: dict[str, Any], source: dict[str, Any]) -> str:
    name = escape(c["file"])
    page = c.get("page")
    suffix = f"#page={page}" if page else ""
    links = [("Source", source["url"] + suffix)]
    if "archive" in source:
        links.append(("Archive", source["archive"] + suffix))
    for url in source.get("guides", []):
        links.append((url.split("/")[-2].partition("-user-")[0], url))
    refs = " · ".join(f'<a href="{escape(url)}">{escape(label)}</a>' for label, url in links)
    title = escape(source["edition"] + " · " + c.get("sensor", "") + " " + c["kind"].replace("_", " "))
    coords = f"p. {page} · {c['crop_pt']} pt" if page else f"{c['crop_px']} px"
    return f"""<figure><a href="{name}"><img loading="lazy" src="{name}" alt="{title}"></a>
    <figcaption><strong>{title}</strong><br>{escape(", ".join(c["devices"]))}
    <br>{escape(c.get("note", c.get("condition", "")))}<br>{coords} · {refs}</figcaption></figure>"""


def build(root: Path, fetch: bool = False) -> None:
    manifest = captures.read(MANIFEST)
    paths = {k: source_path(root, k, s, fetch) for k, s in manifest["sources"].items()}
    out = root / "characterization-clips"
    out.mkdir(parents=True, exist_ok=True)
    content = [
        """<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>IMU characterization sources</title><style>
    body{font:16px/1.5 system-ui;color:#172d39;max-width:1200px;margin:auto;padding:2%}
    main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,430px),1fr));gap:2rem}
    figure{margin:0;border-top:1px solid #ccc;padding:1rem 0}img{width:100%;height:auto}
    a{color:#00695c}figcaption{overflow-wrap:anywhere}</style>
    <h1>IMU characterization sources</h1><a href="clips.json">Coordinates and SHA-256 hashes</a>
    <p>Open an image for full resolution. Frequency response and specification tables cannot substitute for Allan traces.</p><main>"""
    ]
    files = []
    for c in manifest["clips"]:
        data = render(paths[c["source"]], c)
        c["clip_sha256"] = sha256(data).hexdigest()
        (out / c["file"]).write_bytes(data)
        files.append(c["file"])
        content.append(card(c, manifest["sources"][c["source"]]))
    (out / "index.html").write_text("\n".join(content) + "</main></html>", encoding="utf-8")
    (out / "clips.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with ZipFile(out.with_suffix(".zip"), "w") as bundle:
        for name in ["index.html", "clips.json", *files]:
            bundle.write(out / name, name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="Download missing pinned sources")
    build(Path("artifacts"), parser.parse_args().fetch)
