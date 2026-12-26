"""Recover Pulse mean traces from pinned, original SBG figures (requires Pillow)."""

from hashlib import sha256
import json
from pathlib import Path
from collections.abc import Sequence
from typing import NamedTuple

import numpy as np
from PIL import Image, ImageDraw

from research.allan.capture.pulse_records import Clip, JointReading, Pixel

HERE = Path(__file__).parents[1]
COLORS = ((198, 12, 48), (22, 133, 123), (30, 115, 190))


def calibrate(pixel: float, ticks: Sequence[Sequence[float]]) -> float:
    (a, low), (b, high) = ticks
    return low * (high / low) ** ((pixel - a) / (b - a))
####


class Continuity(NamedTuple):
    """Number of supported columns in the window and mean ordinate in the cropped image."""

    score: int
    center: float
####


def trace(mask: np.ndarray, x: int) -> Continuity:
    """Score line continuity across 25 columns to reject dotted spread traces."""
    ys = np.flatnonzero(mask[:, x])
    best = (0, 0.0)
    for run in np.split(ys, np.flatnonzero(np.diff(ys) > 1) + 1):
        if len(run) < 2:
            continue
        ####
        center = float(run.mean())
        start = max(0, int(center) - 32)
        j, i = np.where(mask[start : int(center) + 33, x - 12 : x + 13])
        j = j + start - center
        i = i - 12
        score = max(len(set(i[abs(j - s * i) < 2.6])) for s in np.arange(-1.5, 2.6, 0.2))
        best = max(best, (score, center))
    ####
    return Continuity(*best)
####


def sample(rgb: np.ndarray, frame: Sequence[int]) -> list[JointReading]:
    """Select jointly readable X, Y and Z ordinates at each supported column."""
    left, top, right, bottom = frame
    masks = [np.abs(rgb[top + 2 : bottom - 2, :right].astype(np.int16) - color).max(axis=2) < 40 for color in COLORS]
    points = []
    for target in range(245, 1920, 72):
        options = []
        for x in range(max(left + 12, target - 28), min(right - 12, target + 29), 2):
            scores, ys = zip(*(trace(mask, x) for mask in masks), strict=True)
            point = JointReading(x, *(y + top + 2 for y in ys))
            options.append(((min(scores), sum(scores), -abs(x - target)), point))
        ####
        score, point = max(options)
        if score[0] >= 21:
            points.append(point)
        ####
    ####
    return points
####


def independent_samples(rgb: np.ndarray, clip: Clip, joint: list[JointReading]) -> dict[str, list[Pixel]]:
    """Map each readable axis to extra source pixels in gaps of the joint training grid."""
    left, top, right, bottom = clip.frame_px
    ticks = clip.log_ticks.x_px_seconds
    xs = [point.column for point in joint]
    first = max(left + 13, 200)
    intervals = [(first - 35, xs[0])] if xs[0] - first > 100 else []
    intervals.extend((a, b) for a, b in zip(xs, xs[1:]) if calibrate(b, ticks) / calibrate(a, ticks) > 10**0.5)
    result = {}
    for label, color in zip("XYZ", COLORS, strict=True):
        mask = np.abs(rgb[top + 2 : bottom - 2, :right].astype(np.int16) - color).max(axis=2) < 40
        readings = []
        for lower, upper in intervals:
            for target in range(lower + 35, upper - 27, 65):
                choices = []
                for x in range(max(left + 13, target - 15), min(right - 13, target + 16)):
                    score, y = trace(mask, x)
                    if score >= 24:
                        choices.append((score, -abs(x - target), x, y + top + 2))
                    ####
                ####
                if choices:
                    _, _, x, y = max(choices)
                    readings.append(Pixel(x, y))
                ####
            ####
        ####
        if readings:
            result[label] = readings
        ####
    ####
    return result
####


def extract_independent() -> None:
    """Leave the original fit inputs unchanged. Source coordinates in pixels from the upper left."""
    manifest = json.loads((HERE / "data/clips.json").read_text())
    original = json.loads((HERE / "data/pulse_points.json").read_text())
    checks = json.loads((HERE / "data/pulse_checks.json").read_text())
    result = {}
    output = Path("artifacts/pulse-review")
    output.mkdir(parents=True, exist_ok=True)
    for clip in manifest["clips"]:
        if "log_ticks" not in clip:
            continue
        ####
        key = clip["source"]
        path = Path("artifacts/source-images") / (key + ".png")
        if sha256(path.read_bytes()).hexdigest() != key:
            raise ValueError("Pulse source changed")
        ####
        im = Image.open(path).convert("RGB")
        figure = next(f for f in original if f["sha256"] == key)
        if clip["log_ticks"] != figure["log_ticks"]:
            raise ValueError("Check the original plot calibration")
        ####
        extra = checks["pixels"] if checks["sha256"] == key else []
        joint = [JointReading(*p) for p in sorted(figure["pixels"] + extra)]
        points = independent_samples(np.asarray(im), Clip.model_validate(clip), joint)
        if points:
            result[key] = points
            draw = ImageDraw.Draw(im)
            for data in points.values():
                for x, y in data:
                    draw.ellipse((x - 6, y - 6, x + 6, y + 6), outline="black", width=2)
                ####
            ####
            im.save(output / ("axes_" + clip["file"]))
        ####
    ####
    (HERE / "data/pulse_axes.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
####


def run() -> None:
    manifest = json.loads((HERE / "data/clips.json").read_text())
    output = Path("artifacts/pulse-review")
    output.mkdir(parents=True, exist_ok=True)
    figures = []
    for c in manifest["clips"]:
        if "log_ticks" not in c:
            continue
        ####
        key = c["source"]
        path = Path("artifacts/source-images") / (key + ".png")
        if sha256(path.read_bytes()).hexdigest() != key:
            raise ValueError(f"Unexpected source for {c['file']}")
        ####
        im = Image.open(path).convert("RGB")
        points = sample(np.asarray(im), c["frame_px"])
        draw = ImageDraw.Draw(im)
        for x, *ys in points:
            for y, color in zip(ys, COLORS, strict=True):
                draw.ellipse((x - 7, y - 7, x + 7, y + 7), outline="white", width=4)
                draw.ellipse((x - 6, y - 6, x + 6, y + 6), outline=color, width=2)
            ####
        ####
        im.save(output / c["file"])
        ticks = c["log_ticks"]
        source = manifest["sources"][key]
        figures.append(
            dict(
                sha256=key,
                devices=c["devices"],
                sensor=c["sensor"],
                unit=c["unit"],
                condition="SBG XYZ means. Only jointly visible samples retained. Test conditions and record lengths unverified.",
                image_url=source["url"],
                edition=source["edition"],
                log_ticks=ticks,
                pixels=points,
                tau_s=[calibrate(row[0], ticks["x_px_seconds"]) for row in points],
                values={
                    axis: [calibrate(row[i], ticks["y_px_value"]) for row in points] for i, axis in enumerate("XYZ", 1)
                },
            )
        )
    ####
    (HERE / "data/pulse_points.json").write_text(json.dumps(figures, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
####


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--independent", action="store_true", help="Read visible axes in gaps of the joint study")
    if parser.parse_args().independent:
        extract_independent()
    else:
        run()
    ####
####
