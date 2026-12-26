"""Check source revisions, variant identity and PDF coordinate anchors offline.

Run with one or more directories of locally retrieved PDFs. Matching uses
file content, independent of the local filename. No source files are copied.
"""

import argparse
from hashlib import sha256
from importlib.resources import files
import json
from pathlib import Path

from imu_error_model import catalog
from imu_error_model.qualification import operating_conditions


def verify(directories: list[Path]) -> None:
    import pymupdf

    documents = json.loads(files("imu_error_model.qualification").joinpath("conditions.json").read_bytes())
    sources = {item["sha256"]: item for item in documents if item["sha256"]}
    indexed = [item for item in documents if item.get("access") == "indexed_text"]
    if len(indexed) + len(sources) != len(documents):
        raise ValueError("A condition source is repeated or lacks an access record")
    for item in indexed:
        if item["sha256"] or item["pages"] or any(n["location_pt"] for n in item["notes"]):
            raise ValueError("An indexed-only source cannot assert byte or coordinate verification")
        for name in item["devices"]:
            if not any(c.url == item["url"] and c.source_sha256 is None for c in operating_conditions(name)):
                raise ValueError(f"Unmapped indexed reading for {name}")
    paths = {sha256(p.read_bytes()).hexdigest(): p for folder in directories for p in folder.glob("*.pdf")}
    absent = [f"{doc['title']} {doc['url']}" for digest, doc in sources.items() if digest not in paths]
    if absent:
        raise ValueError("Missing exact source edition(s)\n" + "\n".join(absent))
    total = 0
    devices = set()
    for digest, doc in sources.items():
        with pymupdf.open(paths[digest]) as pdf:
            if len(pdf) != doc["pages"]:
                raise ValueError(f"Page count mismatch in {doc['title']}")
            for note in doc["notes"]:
                page = pdf[note["page"] - 1]
                if not note["location_pt"]:
                    raise ValueError("Missing PDF region")
                for box in note["location_pt"]:
                    region = pymupdf.Rect(box)
                    if not page.rect.contains(region) or not page.get_textbox(region + (-1, -1, 1, 1)).strip():
                        raise ValueError(f"Bad anchor for {doc['title']}, page {note['page']}, {box}")
                total += 1
            for name in doc["devices"]:
                items = [c for c in operating_conditions(name) if c.source_sha256 == digest]
                if catalog[name].name != name or len(items) != len(doc["notes"]):
                    raise ValueError(f"Unknown variant or missing notes for {name}")
                devices.add(name)
    print(f"Verified {total} condition anchors in {len(sources)} source editions on {len(devices)} devices.")
    print(f"Skipped byte verification for {len(indexed)} indexed-text sources.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", type=Path, nargs="+")
    verify(parser.parse_args().directories)
