"""Recover the Allan curve grids from numerical PDF coordinates without source binaries."""

from collections.abc import Iterator, Sequence
from itertools import pairwise
import json
from pathlib import Path
from typing import Literal, NamedTuple, Self, TypedDict

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, JsonValue, TypeAdapter, field_validator, model_validator

HERE = Path(__file__).parents[1]
PATHS = HERE / "data/adis_paths.json"
Point = tuple[float, float]
Axis = Literal["X", "Y", "Z", "unspecified"]
Segment = tuple[Literal["l"], Point, Point] | tuple[Literal["qu", "c"], Point, Point, Point, Point]


class Polyline(BaseModel):
    """A continuous run of straight line segments in one stroke, in PDF points."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    polyline: list[Point] = Field(min_length=2)
####


StoredSegment = Polyline | Segment
_STROKES = TypeAdapter(dict[Axis, list[list[StoredSegment]]])


def compact(stroke: Sequence[Segment]) -> Iterator[StoredSegment]:
    """Store a shared vertex once. Never bridge a gap, curve, quadrilateral or overprint."""
    vertices: list[Point] = []
    for segment in stroke:
        if vertices and (segment[0] != "l" or vertices[-1] != segment[1]):
            yield Polyline(polyline=vertices)
            vertices = []
        ####
        if segment[0] == "l":
            if not vertices:
                vertices.append(segment[1])
            ####
            vertices.append(segment[2])
        else:
            yield segment
        ####
    ####
    if vertices:
        yield Polyline(polyline=vertices)
    ####
####


def expand(stroke: Sequence[StoredSegment]) -> Iterator[Segment]:
    """Restore both endpoints of every original PDF line, including repeated coordinates."""
    for part in stroke:
        if isinstance(part, Polyline):
            for start, end in pairwise(part.polyline):
                yield ("l", start, end)
            ####
        else:
            yield part
        ####
    ####
####


class Coordinates(NamedTuple):
    log_seconds: np.ndarray
    log_deviation: np.ndarray
    endpoints_pt: list[list[float]]
####


class EndpointGrid(TypedDict):
    """Original plot coordinates and the two visible boundary points for each axis."""

    sha256: str
    page: int
    figure: int
    frame_pt: list[float]
    log10_bounds: list[int | float]
    axis_endpoints_pt: dict[Axis, list[list[float]]]
####


class Grids(NamedTuple):
    """Named fields for the original sampled figure and its separate per-axis boundary readings."""

    points: dict[str, JsonValue]
    edges: EndpointGrid
####


def grid_seconds(exponents: np.ndarray) -> np.ndarray:
    """Use the scalar power operation for the archived log-grid keys.

    SIMD power kernels can differ by an ulp. A shared tick must match the
    original time exactly, including when the denser holdout grid is built.
    """
    return np.fromiter((10.0 ** float(x) for x in exponents), dtype=float, count=len(exponents))
####


class FigurePath(BaseModel):
    """One plot. Axis keys map to ordered strokes, each containing absolute PDF coordinates."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    sha256: str = Field(pattern="^[0-9a-f]{64}$")
    page: int = Field(gt=0)
    figure: int = Field(gt=0)
    revision: str
    devices: list[str]
    sensor: Literal["gyro", "accel"]
    condition: str
    unit: Literal["°/h", "µg", "µm/s²"]
    frame_pt: tuple[float, float, float, float]
    log10_bounds: tuple[int | float, int | float, int | float, int | float]
    strokes: dict[Axis, list[list[Segment]]]

    @field_validator("strokes", mode="before")
    @classmethod
    def original_strokes(cls, raw: object) -> dict[Axis, list[list[Segment]]]:
        """Map each axis to ordered source strokes, accepting both raw PDF and polyline records."""
        return {
            axis: [list(expand(stroke)) for stroke in strokes]
            for axis, strokes in _STROKES.validate_python(raw).items()
        }
    ####


    @model_validator(mode="after")
    def check_axes(self) -> Self:
        if set(self.strokes) not in (set("XYZ"), {"unspecified"}):
            raise ValueError("Unexpected axis assignment")
        ####
        x0, y0, x1, y1 = self.frame_pt
        a, b, c, d = self.log10_bounds
        if x0 >= x1 or y0 >= y1 or a >= b or c >= d:
            raise ValueError("Invalid chart calibration")
        ####
        for strokes in self.strokes.values():
            if not strokes or not all(strokes):
                raise ValueError("Empty stroke")
            ####
        ####
        return self
    ####


    def coordinates(self, axis: Axis) -> Coordinates:
        """Return log10 seconds, log10 printed deviation, and visible endpoint positions in points."""
        x0, y0, x1, y1 = self.frame_pt
        a, b, c, d = self.log10_bounds
        xy = []
        # Preserve the original extractor's last-overprint convention for Figure 10.
        for kind, *values in self.strokes[axis][-1]:
            if kind != "c":
                xy.extend(values)
            else:
                for t in np.linspace(0, 1, 41):
                    xy.append(
                        sum(
                            w * np.array(pt)
                            for w, pt in zip(
                                [(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t**3], values, strict=True
                            )
                        )
                    )
                ####
            ####
        ####
        x, y = np.array(xy).T
        inside = (x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)
        endpoints = (x[inside].min(), x[inside].max())
        boundary = [[float(t), float(np.median(y[(x == t) & inside]))] for t in endpoints]
        xx, idx = np.unique(np.round(x, 1), return_inverse=True)
        yy = np.array([np.median(y[idx == i]) for i in range(len(xx))])
        return Coordinates(a + (b - a) * (xx - x0) / (x1 - x0), d - (d - c) * (yy - y0) / (y1 - y0), boundary)
    ####


    def grids(self) -> Grids:
        """Recreate the historical common quarter-decade grid and separate endpoint register."""
        traces: dict[Axis, Coordinates] = {ax: self.coordinates(ax) for ax in self.strokes}
        start = max(x[0] for x, _, _ in traces.values())
        end = min(x[-1] for x, _, _ in traces.values())
        grid = np.arange(np.ceil(start * 4), np.floor(end * 4) + 1) / 4
        edges = EndpointGrid(
            sha256=self.sha256,
            page=self.page,
            figure=self.figure,
            frame_pt=list(self.frame_pt),
            log10_bounds=list(self.log10_bounds),
            axis_endpoints_pt={k: v.endpoints_pt for k, v in traces.items()},
        )
        points = self.model_dump(mode="json", exclude={"strokes"})
        points.update(
            frame_pt=[round(t, 3) for t in self.frame_pt],
            tau_s=grid_seconds(grid).tolist(),
            values={ax: list(np.round(10 ** np.interp(grid, x, y), 5)) for ax, (x, y, _) in traces.items()},
        )
        return Grids(points, edges)
    ####
####


def path_bytes(records: Sequence[FigurePath]) -> bytes:
    """Serialize one panel at a time without rounding, interpolation or sampling."""
    lines = []
    for record in records:
        raw = record.model_dump(mode="json", exclude={"strokes"})
        raw["strokes"] = {
            axis: [[p.model_dump() if isinstance(p, Polyline) else p for p in compact(stroke)] for stroke in strokes]
            for axis, strokes in record.strokes.items()
        }
        lines.append(json.dumps(raw, ensure_ascii=False, allow_nan=False, separators=(",", ":")))
    ####
    return ("[\n" + ",\n".join(lines) + "\n]\n").encode()
####


def load_paths(path: Path = PATHS) -> list[FigurePath]:
    """Load one entry per document/page/figure. Shared variant panels occur once."""
    records = TypeAdapter(list[FigurePath]).validate_python(json.loads(path.read_bytes()))
    if len({(p.sha256, p.page, p.figure) for p in records}) != len(records):
        raise ValueError("Duplicate source figure")
    ####
    return records
####


def verify_paths() -> list[FigurePath]:
    """Refuse a capture which cannot regenerate both existing tables."""
    records = load_paths()
    points, edges = zip(*(p.grids() for p in records), strict=True)
    for name, actual in (("results/points.json", points), ("results/adis_edges.json", edges)):
        if list(actual) != json.loads((HERE / name).read_bytes()):
            raise ValueError(f"Coordinates do not reproduce {name}")
        ####
    ####
    return records
####


if __name__ == "__main__":
    records = verify_paths()
    print(len(records), "figures,", sum(len(p.strokes) for p in records), "traces verified")
####
