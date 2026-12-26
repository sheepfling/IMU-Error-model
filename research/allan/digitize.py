"""Optional source step. Run from repository root with PyMuPDF and NumPy."""

import argparse
from hashlib import sha256
from pathlib import Path
import json
if __package__:
    from .figure_paths import FigurePath, PATHS
else:
    from figure_paths import FigurePath, PATHS
import pymupdf

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--edges", action="store_true", help="Record visible ends without changing the historical fit grid")
parser.add_argument("--paths", action="store_true", help="Capture path coordinates after checking both original tables")
args = parser.parse_args()
paths = []
out = []
edges = []


def extract(prefix, rev, page, figure, devices, sensor, corner, limits, unit, condition="TC 25 °C"):
    (path,) = Path("artifacts/source-pdfs").glob(prefix + "*.pdf")
    assert sha256(path.read_bytes()).hexdigest() == path.stem
    pdf = pymupdf.open(path)
    drawings = pdf[page - 1].get_drawings()
    # Select the printed frame by its upper left corner. PDF coordinates increase downwards.
    (box,) = [
        d["rect"]
        for d in drawings
        if abs(d["rect"].x0 - corner[0]) < 3
        and abs(d["rect"].y0 - corner[1]) < 3
        and 168 < d["rect"].width < 185
        and 135 < d["rect"].height < 150
    ]
    strokes = {}
    for stroke in drawings:
        r = stroke["rect"]
        color = stroke["color"]
        if (
            not color
            or stroke["width"] < 0.9
            or not stroke["dashes"].startswith("[]")
            or r.width < 80
            or r.height < 6
            or len(stroke["items"]) < 4
            or not (box.x0 <= r.x0 < box.x1 and box.y0 <= r.y0 < box.y1)
        ):
            continue
        ####
        if prefix == "9dfd":
            if max(color) > 0:
                continue
            ####
            axis = "unspecified"
        else:
            if max(color) == min(color):
                continue
            ####
            axis = "XYZ"[color.index(max(color))]
        ####
        segments = []
        for kind, *values in stroke["items"]:
            vertices = values[0] if kind == "qu" else values
            segments.append((kind, *(tuple(point) for point in vertices)))
        if axis in strokes and (figure != 10 or prefix not in ("784f", "3e81")):
            raise ValueError("Unexpected overprint")
        strokes.setdefault(axis, []).append(segments)
    pdf.close()
    record = FigurePath(sha256=path.stem, revision=rev, page=page, figure=figure, devices=devices,
                        sensor=sensor, condition=condition, unit=unit, frame_pt=tuple(box),
                        log10_bounds=limits, strokes=strokes)
    paths.append(record)
    points, endpoints = record.grids()
    out.append(points)
    edges.append(endpoints)
    print(prefix, figure, unit, [(k, round(min(y), 2)) for k, y in out[-1]["values"].items()])


####


g = "°/h"
u = "µg"
m = "µm/s²"
extract("9dfd", "C", 10, 8, ["ADIS16470"], "gyro", (74, 106), [-2, 4, 0, 3], g)
extract("9dfd", "C", 10, 11, ["ADIS16470"], "accel", (352, 106), [-2, 4, 0, 3], u)
for prefix, rev, page, name, corners in [
    ("784f", "D", 10, "ADIS16475", [(71, 104), (71, 293), (71, 483), (350, 105)]),
    ("3e81", "E", 11, "ADIS16477", [(93, 82), (91, 274), (92, 467), (368, 82)]),
]:
    devices = [f"{name}-{i}" for i in range(1, 4)]
    for i, dev in enumerate(devices):
        extract(prefix, rev, page, 8 + i, [dev], "gyro", corners[i], [-3, 5, -1, 3], g)
    ####
    extract(prefix, rev, page, 11, devices, "accel", corners[-1], [-3, 5, -1, 3], u)
####
for prefix, rev, name, x, y, ax, ay in [
    ("08ec", "C", "ADIS16505", 87, 120, 70, 97),
    ("5250", "A", "ADIS16507", 87, 120, 70, 99),
    ("e928", "A", "ADIS16500", 87, 120, 87, 99),
    ("ca27", "B", "ADIS16501", 90, 102, 91, 104),
]:
    many = name.endswith(("5", "7"))
    devices = [f"{name}-{i}" for i in range(1, 4)] if many else [name]
    temp = "TA 25 °C" if prefix == "ca27" else "TC 25 °C"
    for i, dev in enumerate(devices):
        extract(
            prefix,
            rev,
            11,
            7 + i,
            [dev],
            "gyro",
            (x, y + i * 196.4),
            [-1, 5, -1 if prefix == "ca27" or i == 1 else 0, 2],
            g,
            temp + ", 10 h settling",
        )
    ####
    extract(prefix, rev, 14 if many else 13, 23 if many else 15, devices, "accel", (ax, ay), [-1, 5, 1, 3], m, temp)
####
for fig, devs, corner, bounds in [
    (7, ["75-2", "76-2", "77-2"], (92, 83), [-1, 4, -1, 2]),
    (8, ["76-3", "77-3"], (94, 288), [-2, 3.3, 0, 2]),
    (21, ["75-2"], (96, 478), [-1, 3.3, 0, 2]),
    (22, ["76-2", "76-3"], (372, 83), [-2, 3.7, 0, 3]),
    (23, ["77-2", "77-3"], (369, 279), [-1, 4, 0, 3]),
]:
    extract(
        "c934",
        "0",
        11 if fig < 10 else 13,
        fig,
        ["ADIS165" + s for s in devs],
        "gyro" if fig < 10 else "accel",
        corner,
        bounds,
        g if fig < 10 else u,
    )
####
original = (Path(__file__).parent / "results/points.json")
if args.paths:
    if out != json.loads(original.read_bytes()) or edges != json.loads(original.with_name("adis_edges.json").read_bytes()):
        raise ValueError("Source extraction changed. Check the original grids and endpoints before capturing paths.")
    PATHS.write_text("[\n" + ",\n".join(record.model_dump_json() for record in paths) + "\n]\n", encoding="utf-8")
elif args.edges:
    if json.loads(original.read_bytes()) != out:
        raise ValueError("Source extraction changed. Check the original grids before extending them.")
    original.with_name("adis_edges.json").write_text(json.dumps(edges, indent=2) + "\n")
else:
    original.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
