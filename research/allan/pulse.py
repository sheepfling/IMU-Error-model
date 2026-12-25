"""Recover Pulse mean traces from pinned, original SBG figures (requires Pillow)."""

from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).parent
COLORS = ((198, 12, 48), (22, 133, 123), (30, 115, 190))


def calibrate(pixel, ticks):
    (a, low), (b, high) = ticks
    return low * (high / low) ** ((pixel - a) / (b - a))


def trace(mask, x):
    """Score line continuity across 25 columns to reject dotted spread traces."""
    ys = np.flatnonzero(mask[:, x])
    best = (0, 0.0)
    for run in np.split(ys, np.flatnonzero(np.diff(ys) > 1) + 1):
        if len(run) < 2:
            continue
        center = float(run.mean())
        start = max(0, int(center) - 32)
        j, i = np.where(mask[start : int(center) + 33, x - 12 : x + 13])
        j = j + start - center
        i = i - 12
        score = max(len(set(i[abs(j - s * i) < 2.6])) for s in np.arange(-1.5, 2.6, 0.2))
        best = max(best, (score, center))
    return best


def sample(rgb, frame):
    left, top, right, bottom = frame
    masks = [np.abs(rgb[top + 2 : bottom - 2, :right].astype(np.int16) - color).max(axis=2) < 40 for color in COLORS]
    points = []
    for target in range(245, 1920, 72):
        options = []
        for x in range(max(left + 12, target - 28), min(right - 12, target + 29), 2):
            scores, ys = zip(*(trace(mask, x) for mask in masks), strict=True)
            options.append(((min(scores), sum(scores), -abs(x - target)), [x, *[y + top + 2 for y in ys]]))
        score, point = max(options)
        if score[0] >= 21:
            points.append(point)
    return points


def run():
    manifest = json.loads((HERE / "clips.json").read_text())
    output = Path("artifacts/pulse-review")
    output.mkdir(parents=True, exist_ok=True)
    figures = []
    for c in manifest["clips"]:
        if "log_ticks" not in c:
            continue
        key = c["source"]
        path = Path("artifacts/source-images") / (key + ".png")
        if sha256(path.read_bytes()).hexdigest() != key:
            raise ValueError(f"Unexpected source for {c['file']}")
        im = Image.open(path).convert("RGB")
        points = sample(np.asarray(im), c["frame_px"])
        draw = ImageDraw.Draw(im)
        for x, *ys in points:
            for y, color in zip(ys, COLORS, strict=True):
                draw.ellipse((x - 7, y - 7, x + 7, y + 7), outline="white", width=4)
                draw.ellipse((x - 6, y - 6, x + 6, y + 6), outline=color, width=2)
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
    (HERE / "pulse_points.json").write_text(json.dumps(figures, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


if __name__ == "__main__":
    run()
