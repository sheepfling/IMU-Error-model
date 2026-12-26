"""Check which Pulse mean lines can actually be read over 0.1 to 1 s.

The fit register remains frozen. These are extra readings on the same
figures. Tests and CSV export decode the retained columns without Pillow.
"""
from __future__ import annotations

import argparse
from collections.abc import Iterator
from hashlib import sha256
import json
from math import ceil, floor, log
from pathlib import Path

import numpy as np

from .endpoint import EXTRA
from .fit import HERE, UNITS
from .qualification import read as calibrate

DATA = HERE / "pulse_columns.json"


def limits(ticks, frame) -> tuple[int, int]:
    """Return inclusive source columns for the time band, keeping 12 pixels of context per side."""
    (a, ta), (b, tb) = ticks["x_px_seconds"]
    def column(t):
        return a + (b - a) * log(t / ta) / log(tb / ta)
    return max(frame[0] + 13, ceil(column(.1))), min(frame[2] - 13, floor(column(1.)))


def separated(centers: dict[int, float], used: set[int]) -> list[int]:
    """Farthest clear columns. Require three consecutive centers and disjoint 25-pixel neighborhoods."""
    candidates = {x for x in centers if x-1 in centers and x+1 in centers}
    chosen = []
    while candidates:
        x = max(candidates, key=lambda col: (min(abs(col-j) for j in used), -col))
        if min(abs(x-j) for j in used) < 25:
            break
        chosen.append(x)
        used = used | {x}
        candidates.remove(x)
    return sorted(chosen)


def figures():
    """Yield the six unique source calibrations and the columns reserved for earlier readings."""
    independent = json.loads((HERE / "pulse_axes.json").read_bytes())
    checks = json.loads((HERE / "pulse_checks.json").read_bytes())
    old = json.loads(EXTRA.read_bytes())
    clips = {p["source"]: p for p in json.loads((HERE / "clips.json").read_bytes())["clips"] if p.get("log_ticks")}
    for f in json.loads((HERE / "pulse_points.json").read_bytes()):
        digest = f["sha256"]
        ticks = f["log_ticks"]
        clip = clips[digest]
        if clip["log_ticks"] != ticks or clip["unit"] != f["unit"] or clip["sensor"] != f["sensor"]:
            raise ValueError("Recheck Pulse panel and calibration")
        used = {p[0] for p in f["pixels"]}
        for rows in independent.get(digest, {}).values():
            used.update(p[0] for p in rows)
        if digest == checks["sha256"]:
            used.update(p[0] for p in checks["pixels"])
        if digest == old["sha256"]:
            for record in old["axes"].values():
                used.update(p[0] for p in record["samples"])
        yield f, clip, used


def extract(cache: Path) -> dict:
    """Keep one score and one optional candidate ordinate for every interior pixel column."""
    from PIL import Image
    from .pulse import COLORS, trace

    panels = {}
    for f, clip, used in figures():
        digest = f["sha256"]
        file = cache / (digest + ".png")
        if sha256(file.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Wrong bytes for {clip['file']}")
        frame = clip["frame_px"]
        _, top, right, bottom = frame
        start, end = limits(f["log_ticks"], frame)
        with Image.open(file) as im:
            pixels = np.array(im.convert("RGB"), dtype=np.int16)[top+2:bottom-2, :right]
        axes = {}
        for label, color in zip("XYZ", COLORS, strict=True):
            mask = np.max(abs(pixels-color), axis=2) < 40
            scores, centers = [], {}
            for x in range(start, end+1):
                score, y = trace(mask, x)
                scores.append(int(score))
                if score == 25:
                    centers[x] = y+top+2
            axes[label] = dict(rgb=list(color), score=scores, centers_px=list(map(list, centers.items())),
                               extra_x_px=separated(centers, used))
        panels[digest] = dict(url=f["image_url"], devices=f["devices"], sensor=f["sensor"], unit=f["unit"],
                              log_ticks=f["log_ticks"], frame_px=frame, previous_x_px=sorted(used),
                              first_x_px=start, last_x_px=end, axes=axes)
    return dict(
        schema_version=1, panels=panels,
        coordinates="Original PNG pixels from upper left. The key of each panel is its SHA-256 digest.",
        score="Consecutive column index from first_x_px. Number of supporting columns out of 25 using pulse.trace.",
        centers_px="Pairs [x,y] at score 25 only. A candidate can be obscured or affected by the spread lines.",
        extra_x_px="New readings. Clear immediate neighbors. All 25 columns disjoint from previous windows and "
                   "from the new windows on each axis. Pick the most distant first, ties to the left.",
        limitation="Readability is separate from measurement uncertainty. Adjacent pixels are not independent "
                   "measurements. An absent color cannot establish equal XYZ performance.",
    )


def readings() -> Iterator[dict]:
    """Yield the additional disjoint checks, including the earlier endpoint study, once per panel and axis."""
    record = json.loads(DATA.read_bytes())
    old = json.loads(EXTRA.read_bytes())
    for f, clip, used in figures():
        digest = f["sha256"]
        panel = record["panels"][digest]
        ticks = f["log_ticks"]
        first, last = limits(ticks, clip["frame_px"])
        if (panel["log_ticks"] != ticks or panel["url"] != f["image_url"]
                or panel["previous_x_px"] != sorted(used)
                or (first, last) != (panel["first_x_px"], panel["last_x_px"])):
            raise ValueError("Changed Pulse references")
        for label in "XYZ":
            axis = panel["axes"][label]
            centers = dict(axis["centers_px"])
            if (len(axis["score"]) != last-first+1
                    or set(centers) != {x for x, n in enumerate(axis["score"], first) if n == 25}
                    or separated(centers, used) != axis["extra_x_px"]):
                raise ValueError("Check Pulse reading selection")
            samples = [(x, centers[x], "additional") for x in axis["extra_x_px"]]
            if digest == old["sha256"]:
                for x, y, score in old["axes"][label]["samples"]:
                    if first <= x <= last and score == 25:
                        if centers.get(x) != y:
                            raise ValueError("Changed endpoint check")
                        samples.append((x, y, "endpoint check"))
            for x, y, basis in sorted(samples):
                t = calibrate(x, ticks["x_px_seconds"])
                value = calibrate(y, ticks["y_px_value"])
                yield dict(devices=" | ".join(f["devices"]), sensor=f["sensor"], axis=label,
                           basis=basis, x_px=x, y_px=y, averaging_s=t, value=value, unit=f["unit"],
                           deviation_si=value*UNITS[f["unit"]], url=panel["url"], sha256=digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if args.write and not args.images:
        parser.error("Specify the directory of original images")
    if args.images:
        book = extract(args.images)
        if args.write:
            DATA.write_text(json.dumps(book, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                            .replace(',"score":[', ',\n"score":[') + "\n", encoding="utf-8")
        elif book != json.loads(DATA.read_bytes()):
            raise ValueError("Unexpected source columns or extra readings")
    print(len(list(readings())), "extra axis checks including the endpoint study")
