"""Check which Pulse mean lines can actually be read over 0.1 to 1 s.

The fit register remains frozen. These are extra readings on the same
figures. Tests and CSV export decode the retained columns without Pillow.
"""
from __future__ import annotations

import argparse
from collections.abc import Iterator, Mapping, Set
from dataclasses import dataclass
from hashlib import sha256
import json
from math import ceil, floor, log
from pathlib import Path
from typing import Literal, TypedDict

import numpy as np
from pydantic import BaseModel, ConfigDict, TypeAdapter

from research.allan.models.endpoint import EXTRA
from research.allan.models.fit import HERE, UNITS
from research.allan.capture.pulse_records import Clip, EndpointCheck, Frame, JointCheck, LogTicks, Pixel, PulseFigure
from research.allan.validation.qualification import read as calibrate

DATA = HERE / "data/pulse_columns.json"


@dataclass(frozen=True)
class Panel:
    """One calibration, its source frame and the previously sampled columns."""

    figure: PulseFigure
    clip: Clip
    reserved: frozenset[int]
####


@dataclass(frozen=True)
class Columns:
    """Inclusive pixel bounds after removing the context needed at each end."""

    first: int
    last: int
####


class AxisColumns(BaseModel):
    """Continuity scores, readable ordinates and the disjoint new readings on one axis."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    rgb: list[int]
    score: list[int]
    centers_px: list[Pixel]
    extra_x_px: list[int]
####


class PanelColumns(BaseModel):
    """Source coordinates and the X, Y and Z visibility records indexed by axis label."""

    model_config = ConfigDict(extra="forbid")
    url: str
    devices: list[str]
    sensor: str
    unit: str
    log_ticks: LogTicks
    frame_px: Frame
    previous_x_px: list[int]
    first_x_px: int
    last_x_px: int
    axes: dict[str, AxisColumns]
####


class VisibilityStudy(BaseModel):
    """Each panel is keyed by the SHA-256 digest of the exact source image."""

    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1]
    panels: dict[str, PanelColumns]
    coordinates: str
    score: str
    centers_px: str
    extra_x_px: str
    limitation: str
####


class PulseReading(TypedDict):
    """One exported point with both its source-coordinate value and SI deviation."""

    devices: str
    sensor: str
    axis: str
    basis: str
    x_px: int
    y_px: float
    averaging_s: float
    value: float
    unit: str
    deviation_si: float
    url: str
    sha256: str
####


def limits(ticks: LogTicks, frame: Frame) -> Columns:
    """Return the 0.1–1 s columns, keeping 12 pixels of context per side."""
    (a, ta), (b, tb) = ticks.x_px_seconds

    def column(t: float) -> float:
        return a + (b - a) * log(t / ta) / log(tb / ta)
    ####

    return Columns(max(frame.left + 13, ceil(column(.1))), min(frame.right - 13, floor(column(1.))))
####


def separated(centers: Mapping[int, float], used: Set[int]) -> list[int]:
    """Select columns from the column-to-ordinate map, avoiding previously used windows.

    Require three consecutive centers and disjoint 25-pixel neighborhoods.
    """
    candidates = {x for x in centers if x-1 in centers and x+1 in centers}
    chosen: list[int] = []
    while candidates:
        x = max(candidates, key=lambda col: (min(abs(col-j) for j in used), -col))
        if min(abs(x-j) for j in used) < 25:
            break
        ####
        chosen.append(x)
        used = used | {x}
        candidates.remove(x)
    ####
    return sorted(chosen)
####


def figures() -> Iterator[Panel]:
    """Join unique source calibrations to the columns reserved by earlier studies."""
    independent = TypeAdapter(dict[str, dict[str, list[Pixel]]]).validate_json((HERE / "data/pulse_axes.json").read_bytes())
    checks = JointCheck.model_validate_json((HERE / "data/pulse_checks.json").read_bytes())
    old = EndpointCheck.model_validate_json(EXTRA.read_bytes())
    register = json.loads((HERE / "data/clips.json").read_bytes())
    clips = {c["source"]: Clip.model_validate(c) for c in register["clips"] if c.get("log_ticks")}
    for f in TypeAdapter(list[PulseFigure]).validate_json((HERE / "data/pulse_points.json").read_bytes()):
        digest = f.sha256
        clip = clips[digest]
        if (clip.log_ticks != f.log_ticks or clip.unit != f.unit
                or clip.sensor != f.sensor or clip.devices != f.devices):
            raise ValueError("Recheck Pulse panel and calibration")
        ####
        used = {p.column for p in f.pixels}
        for rows in independent.get(digest, {}).values():
            used.update(p.column for p in rows)
        ####
        if digest == checks.sha256:
            used.update(p.column for p in checks.pixels)
        ####
        if digest == old.sha256:
            for record in old.axes.values():
                used.update(p.column for p in record.samples)
            ####
        ####
        yield Panel(f, clip, frozenset(used))
    ####
####


def extract(cache: Path) -> VisibilityStudy:
    """Keep one score and one optional candidate ordinate for every interior pixel column."""
    from PIL import Image
    from research.allan.capture.pulse import COLORS, trace

    panels: dict[str, PanelColumns] = {}
    for source in figures():
        f, clip = source.figure, source.clip
        file = cache / (f.sha256 + ".png")
        if sha256(file.read_bytes()).hexdigest() != f.sha256:
            raise ValueError(f"Wrong bytes for {clip.file}")
        ####
        frame = clip.frame_px
        span = limits(f.log_ticks, frame)
        with Image.open(file) as im:
            pixels = np.array(im.convert("RGB"), dtype=np.int16)[frame.top + 2:frame.bottom - 2, :frame.right]
        ####
        axes: dict[str, AxisColumns] = {}
        for label, color in zip("XYZ", COLORS, strict=True):
            mask = np.max(abs(pixels - color), axis=2) < 40
            scores: list[int] = []
            centers: dict[int, float] = {}
            for x in range(span.first, span.last + 1):
                point = trace(mask, x)
                scores.append(int(point.score))
                if point.score == 25:
                    centers[x] = point.center + frame.top + 2
                ####
            ####
            axes[label] = AxisColumns(
                rgb=list(color), score=scores, centers_px=[Pixel(x, y) for x, y in centers.items()],
                extra_x_px=separated(centers, source.reserved),
            )
        ####
        panels[f.sha256] = PanelColumns(
            url=f.image_url, devices=f.devices, sensor=f.sensor, unit=f.unit, log_ticks=f.log_ticks,
            frame_px=frame, previous_x_px=sorted(source.reserved), first_x_px=span.first, last_x_px=span.last, axes=axes,
        )
    ####
    return VisibilityStudy(
        schema_version=1, panels=panels,
        coordinates="Original PNG pixels from upper left. The key of each panel is its SHA-256 digest.",
        score="Consecutive column index from first_x_px. Number of supporting columns out of 25 using pulse.trace.",
        centers_px="Pairs [x,y] at score 25 only. A candidate can be obscured or affected by the spread lines.",
        extra_x_px="New readings. Clear immediate neighbors. All 25 columns disjoint from previous windows and "
                   "from the new windows on each axis. Pick the most distant first, ties to the left.",
        limitation="Readability is separate from measurement uncertainty. Adjacent pixels are not independent "
                   "measurements. An absent color cannot establish equal XYZ performance.",
    )
####


def readings() -> Iterator[PulseReading]:
    """Yield each disjoint reading and each readable earlier endpoint once per panel and axis."""
    record = VisibilityStudy.model_validate_json(DATA.read_bytes())
    old = EndpointCheck.model_validate_json(EXTRA.read_bytes())
    panels = {p.figure.sha256: p for p in figures()}
    if panels.keys() != record.panels.keys():
        raise ValueError("Changed Pulse panel inventory")
    ####
    for digest, source in panels.items():
        f = source.figure
        panel = record.panels[digest]
        span = limits(f.log_ticks, source.clip.frame_px)
        if (panel.log_ticks != f.log_ticks or panel.url != f.image_url or panel.devices != f.devices
                or panel.unit != f.unit or panel.sensor != f.sensor or panel.frame_px != source.clip.frame_px
                or panel.previous_x_px != sorted(source.reserved) or set(panel.axes) != set("XYZ")
                or span != Columns(panel.first_x_px, panel.last_x_px)):
            raise ValueError("Changed Pulse references")
        ####
        for label in "XYZ":
            axis = panel.axes[label]
            centers = {point.column: point.ordinate for point in axis.centers_px}
            if (len(axis.score) != span.last - span.first + 1 or len(centers) != len(axis.centers_px)
                    or set(centers) != {x for x, n in enumerate(axis.score, span.first) if n == 25}
                    or separated(centers, source.reserved) != axis.extra_x_px):
                raise ValueError("Check Pulse reading selection")
            ####
            samples = {x: "additional" for x in axis.extra_x_px}
            if digest == old.sha256:
                for point in old.axes[label].samples:
                    if span.first <= point.column <= span.last and point.score == 25:
                        if point.ordinate is None or centers.get(point.column) != point.ordinate:
                            raise ValueError("Changed endpoint check")
                        ####
                        samples[point.column] = "endpoint check"
                    ####
                ####
            ####
            for x, basis in sorted(samples.items()):
                y = centers[x]
                t = calibrate(x, f.log_ticks.x_px_seconds)
                value = calibrate(y, f.log_ticks.y_px_value)
                yield PulseReading(
                    devices=" | ".join(f.devices), sensor=f.sensor, axis=label, basis=basis,
                    x_px=x, y_px=y, averaging_s=t, value=value, unit=f.unit,
                    deviation_si=value * UNITS[f.unit], url=panel.url, sha256=digest,
                )
            ####
        ####
    ####
####


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if args.write and not args.images:
        parser.error("Specify the directory of original images")
    ####
    if args.images:
        book = extract(args.images).model_dump(mode="json")
        if args.write:
            DATA.write_text(json.dumps(book, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                            .replace(',"score":[', ',\n"score":[') + "\n", encoding="utf-8")
        elif book != json.loads(DATA.read_bytes()):
            raise ValueError("Unexpected source columns or extra readings")
        ####
    ####
    print(len(list(readings())), "extra axis checks including the endpoint study")
####
