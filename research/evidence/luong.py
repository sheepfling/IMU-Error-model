"""Replay the unscaled HG4930 Allan plot from the archived Luong dissertation."""

import argparse
from hashlib import sha256
from pathlib import Path

import numpy as np

from examples.catalog.family_studies import LUONG, LUONG_SHA, LUONG_TRACE
from research.records import diagnostic_bytes


def extract(pdf: Path) -> dict:
    """Return original pixel runs by panel and RGB axis, retaining gaps between visible traces."""
    import pymupdf

    if sha256(pdf.read_bytes()).hexdigest() != LUONG_SHA:
        raise ValueError("Unexpected dissertation revision")
    with pymupdf.open(pdf) as doc:
        image = next(v for v in doc[186].get_image_info(xrefs=True) if v["xref"] == 793)
        bitmap = pymupdf.Pixmap(doc, 793)
        rgb = np.frombuffer(bitmap.samples, np.uint8).reshape(800, 1200, 3).astype(int)
    # One column every quarter decade inside the traces plus the last shared endpoint.
    columns = sorted({round(156.5 + (q/4-1)*(1086-156.5)/8) for q in range(6, 35)} | {1045})
    panels = []
    for channel, unit, top, bottom, ticks in (
        ("Gyroscope", "rad/s", 60, 333, [[89, -3], [333, -7]]),
        ("Accelerometer", "m/s²", 439, 712, [[458.5, -1], [712, -5]]),
    ):
        axes = {}
        for i, axis in enumerate("XYZ"):
            runs, missing = [], []
            for x in columns:
                start = max(top, 146) if x >= 980 else top
                v = rgb[start:bottom+1, x]
                rows = start + np.flatnonzero(v[:, i] - np.delete(v, i, axis=1).max(axis=1) >= 90)
                if not rows.size:
                    missing.append(x)
                    continue
                if np.any(np.diff(rows) != 1):
                    raise ValueError(f"Ambiguous {channel} {axis} at column {x}")
                runs.append([x, int(rows[0]), int(rows[-1])])
            axes[axis] = dict(runs=runs, missing=missing)
        panels.append(dict(channel=channel, unit=unit, rows=[top, bottom], y_log_ticks=ticks, axes=axes))
    return dict(
        url=LUONG + "#page=187", sha256=LUONG_SHA, edition="Luong (2025)", pdf_page=187, printed_page=166,
        figure="6.16(a)", tested_suffix=None, x_unit=None, x_log_ticks=[[156.5, 1], [1086, 9]],
        crop_pt=[round(v, 4) for v in image["bbox"]], xref=793, size_px=[1200, 800],
        rgb_sha256=sha256(bitmap.samples).hexdigest(), columns=columns,
        method="Zero-based RGB, top left. X/Y/Z red/green/blue at least 90 above both other channels. "
               "Exclude x ≥ 980 and y ≤ 145 together. Runs give column and inclusive first and last row. "
               "Use the midpoint. Tick pairs give pixel and log10 value. Read ADev from ordinates.",
        panels=panels,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, required=True)
    data = extract(parser.parse_args().pdf)
    if diagnostic_bytes(data) != LUONG_TRACE.read_bytes():
        raise ValueError("Recheck retained HG4930 points")
    print("Verified HG4930 Figure 6.16(a) against the source bitmap")
