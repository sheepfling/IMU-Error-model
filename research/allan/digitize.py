"""Optional source step. Run from repository root with PyMuPDF and NumPy."""

from hashlib import sha256
from pathlib import Path
import json
import numpy as np
import pymupdf

out = []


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
    a, b, c, d = limits
    traces = {}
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
            axis = "XYZ"[int(np.argmax(color))]
        ####
        xy = []
        for kind, *values in stroke["items"]:
            if kind == "l":
                xy.extend(values)
            elif kind == "qu":
                xy.extend(list(values[0]))
            elif kind == "c":
                for t in np.linspace(0, 1, 41):
                    xy.append(
                        sum(
                            w * np.array(pt)
                            for w, pt in zip([(1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t**3], values)
                        )
                    )
                ####
            else:
                raise ValueError(kind)
            ####
        ####
        x, y = np.array(xy).T
        # Median ordinate within narrow bins suppresses outline thickness and reverse paths.
        xx, idx = np.unique(np.round(x, 1), return_inverse=True)
        yy = np.array([np.median(y[idx == i]) for i in range(len(xx))])
        logx = a + (b - a) * (xx - box.x0) / box.width
        logy = d - (d - c) * (yy - box.y0) / box.height
        if axis in traces:
            assert figure == 10 and prefix in ("784f", "3e81")  # repeated overprints
        ####
        traces[axis] = logx, logy
    ####
    assert len(traces) == (1 if prefix == "9dfd" else 3), (prefix, figure, traces.keys())
    start = max(x[0] for x, y in traces.values())
    end = min(x[-1] for x, y in traces.values())
    grid = np.arange(np.ceil(start * 4), np.floor(end * 4) + 1) / 4
    out.append(
        dict(
            sha256=path.stem,
            revision=rev,
            page=page,
            figure=figure,
            devices=devices,
            sensor=sensor,
            condition=condition,
            unit=unit,
            frame_pt=[round(t, 3) for t in box],
            log10_bounds=limits,
            tau_s=list(10**grid),
            values={ax: list(np.round(10 ** np.interp(grid, x, y), 5)) for ax, (x, y) in traces.items()},
        )
    )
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
Path(__file__).with_name("points.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
