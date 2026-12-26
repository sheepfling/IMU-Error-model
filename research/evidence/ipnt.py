"""Read Yu et al.'s marked calibration residuals without fitting a temperature law.

The JSON stores the original page references and unconnected bitmap markers.
A check against the publisher PDF also verifies the retained and excluded colors.
No source image is required to use the saved markers.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
from pathlib import Path

import numpy as np

from examples.catalog_family_studies import IPNT_SHA, calibration_record


def visible(image, color, x, y):
    """Check a hand-read marker in a 5 × 5 pixel neighborhood, allowing for JPEG artifacts."""
    patch = image[y-2:y+3, x-2:x+3]
    if color == "black":
        return bool(np.any((patch.max(axis=2) <= 169) & (np.ptp(patch, axis=2) <= 55)))
    channel = {"red": 0, "green": 1, "blue": 2}[color]
    others = np.delete(patch, channel, axis=2)
    return bool(np.any(patch[..., channel]-others.max(axis=2) >= (28 if color == "red" else 18)))


def verify(pdf: Path) -> None:
    """Validate the source bytes, product identification, page boxes and marker color selection."""
    import pymupdf
    from PIL import Image

    source = calibration_record()
    if sha256(pdf.read_bytes()).hexdigest() != IPNT_SHA:
        raise ValueError("Retrieve the IPNT proceedings paper rather than the landing page")
    with pymupdf.open(pdf) as doc:
        if not all(part in doc[1].get_text() for part in ("HG1700AG90", "HG5700AA01")):
            raise ValueError("Check original suffixes")
        images = {r["xref"]: r for r in doc[2].get_image_info(xrefs=True)}
        for p in source["panels"]:
            info = images[p["xref"]]
            if [round(q, 4) for q in info["bbox"]] != p["crop_pt"] or p["page"] != 3:
                raise ValueError("Unexpected source page or crop")
            data = doc.extract_image(p["xref"])["image"]
            if sha256(data).hexdigest() != p["jpeg_sha256"]:
                raise ValueError("Image bytes changed")
            with Image.open(io.BytesIO(data)) as bitmap:
                image = np.array(bitmap.convert("RGB"), dtype=np.int16)
            for name, record in p["series"].items():
                for field in ("xy_px", "excluded_px"):
                    for x, y in record[field]:
                        if visible(image, record["marker"], x, y) != (field == "xy_px"):
                            raise ValueError(f"Review JPEG colors for Fig. {p['figure']}, {name}, {x}, {y}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path)
    args = parser.parse_args()
    if args.pdf:
        verify(args.pdf)
    for row in calibration_record()["panels"]:
        print(row["part"], row["figure"], {k: len(v["xy_px"]) for k, v in row["series"].items()})
