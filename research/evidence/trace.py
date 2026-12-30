"""Recover printed vector paths from hash-pinned editions. Optional PyMuPDF step."""

import json
from hashlib import sha256
from pathlib import Path

import numpy as np
import pymupdf

ROOT = Path(__file__).resolve().parents[2]
PDF = ROOT / "artifacts/source-pdfs"
FFI = "010b9ed039595733f15427d76fdb3c329cef03c31613b26a5c1be0bdd7553ddb"
URL = (
    "https://kudos.dfo.no/dokument/16a32fc8-ee98-4b96-8980-ed8c29aea582/filer/ad233042-291b-4cb8-ad88-a69a611fdf2c.pdf"
)
# PDF page, figure, frame path, mean path, positive limit (symmetric ordinate).
SOURCES = {
    "ADIS16475 Rev D": [(10, 12, 184, 189, 0.5), (10, 13, 215, 218, 0.5), (11, 14, 32, 37, 0.5)],
    "ADIS16477 Rev E": [(11, 12, 694, 707, 0.5), (11, 13, 835, 842, 0.5), (12, 14, 116, 128, 0.5)],
    "ADIS16505 Rev C": [
        (12, 13, 25, 30, 0.5),
        (12, 14, 50, 33, 1),
        (12, 15, 73, 78, 0.5),
        (14, 25, 132, 137, 0.2),
        (14, 26, None, 158, 0.2),
    ],
    "ADIS16507 Rev A": [
        (12, 13, 25, 30, 0.5),
        (12, 14, 50, 33, 1),
        (12, 15, 73, 78, 0.5),
        (14, 26, 137, 156, 0.2),
        (14, 27, 159, 178, 0.2),
    ],
    "ADIS16500 Rev A": [(11, 9, 134, 139, 0.5), (13, 18, 138, 157, 0.2), (13, 19, 160, 179, 0.2)],
    "ADIS16501 Rev B": [(11, 9, 417, 293, 1), (13, 17, 276, 424, 0.2), (13, 18, 430, 578, 0.2)],
}


def trace(digest, url, page, figure, frame, indices, limits, log=False):
    path = PDF / (digest + ".pdf")
    assert sha256(path.read_bytes()).hexdigest() == digest
    with pymupdf.open(path) as pdf:
        strokes = pdf[page - 1].get_drawings()
    ####
    # ADIS16505 figures 24 and 26 draw their top and bottom grid lines separately.
    if frame is None:
        frame = (157, 149)
    ####
    if isinstance(frame, tuple):
        top, bottom = frame
        box = pymupdf.Rect(strokes[top]["rect"].tl, strokes[bottom]["rect"].br)
    else:
        box = strokes[frame]["rect"]
    ####

    x0, y0, x1, y1 = box
    assert x1 - x0 > 165 and y1 - y0 > 130
    a, b, c, d = limits
    series = {}
    for label, ids in indices.items():
        points = []
        for index in ids:
            path_items = strokes[index]["items"]
            for kind, start, *controls, end in path_items:
                assert kind in ("l", "c")
                if not points:
                    points.append(start)
                ####
                assert abs(points[-1] - start) < 0.01
                if kind == "c":
                    u, v = controls
                    for t in np.arange(1, 16) / 16:
                        points.append(
                            start * ((1 - t) ** 3)
                            + u * (3 * t * (1 - t) ** 2)
                            + v * (3 * t * t * (1 - t))
                            + end * (t**3)
                        )
                    ####
                ####
                points.append(end)
            ####
        ####

        def convert(point):
            x = a + (b - a) * (point.x - x0) / (x1 - x0)
            y = d - (d - c) * (point.y - y0) / (y1 - y0)
            return [round(10**v if log else v, 8) for v in (x, y)]
        ####


        series[label] = list(map(convert, points))
    ####
    # Displace by half a printed stroke in either coordinate. This is
    # a plot-reading scale, not a confidence interval for the measurements.
    half_width = strokes[next(iter(indices.values()))[0]]["width"] / 2
    dx = half_width * (b - a) / (x1 - x0)
    dy = half_width * (d - c) / (y1 - y0)
    reading_scale = {"x": round(dx, 6), "y": round(dy, 6), "units": "decades" if log else "axis units"}
    return dict(
        half_stroke=reading_scale,
        sha256=digest,
        url=f"{url}#page={page}",
        pdf_page=page,
        figure=figure,
        frame_pt=list(map(lambda v: round(v, 4), box)),
        paths=indices,
        series=series,
        log_axes=log,
        axis_bounds_exponents=limits if log else None,
        axis_bounds=None if log else limits,
    )
####




def minute_plots() -> dict:
    """Recover the six FFI paths as columns of plotted ordinates, never as raw samples."""
    path = PDF / (FFI + ".pdf")
    if sha256(path.read_bytes()).hexdigest() != FFI:
        raise ValueError("Check FFI edition")
    ####
    panels = []
    # PDF page, figure, frame path, inclusive blue path indices, upper and lower labels.
    with pymupdf.open(path) as pdf:
        for page, figure, frame, first, last, top, bottom in (
            (109, 140, 0, 90, 100, 10., 9.8),
            (109, 141, 101, 179, 189, -0.08, -0.22),
            (110, 142, 0, 77, 87, 0.02, -0.12),
            (117, 153, 84, 154, 164, 0.01, -0.015),
            (118, 154, 0, 77, 88, 0.001, -0.006),
            (118, 155, 89, 151, 161, -0.01, -0.025),
        ):
            strokes = pdf[page - 1].get_drawings()
            box = strokes[frame]["rect"]
            columns: list[list[int]] = []
            for stroke in strokes[first:last + 1]:
                if stroke["color"] != (0., 0., 1.):
                    raise ValueError("Expected blue FFI trace")
                ####
                for kind, a, b in stroke["items"]:
                    if kind != "l":
                        raise ValueError("Expected FFI line segments")
                    ####
                    for point in (a, b):
                        x = (point.x - box.x0) * 434 / box.width
                        y = (point.y - box.y0) * 342 / box.height
                        i, j = round(x), round(y)
                        if max(abs(x - i), abs(y - j)) > 0.002 or not 0 <= j <= 342:
                            raise ValueError("Unexpected FFI drawing grid")
                        ####
                        if i == len(columns):
                            columns.append([])
                        ####
                        if i != len(columns) - 1:
                            raise ValueError("Missing or reversed column")
                        ####
                        if not columns[i] or columns[i][-1] != j:
                            columns[i].append(j)
                        ####
                    ####
                ####
            ####
            if len(columns) != 428:
                raise ValueError("Recheck FFI plot extent")
            ####
            panels.append(dict(
                figure=f"3.{figure}", pdf_page=page, frame_pt=[round(v, 2) for v in box],
                frame_path=frame, first_path=first, last_path=last, url=f"{URL}#page={page}",
                unit="°/s" if figure >= 153 else "m/s²", axis="XYZ"[len(panels) % 3],
                top=top, bottom=bottom, columns=columns,
            ))
        ####
    ####
    return dict(
        source_average_s=60, frame_minutes=2500, x_divisions=434, y_divisions=342,
        method="Linear axes. Upper left origin. Each column index is x. Values are y vertices in drawing "
               "order with consecutive repeats removed. Path IDs are inclusive. Multiple minutes share "
               "one x coordinate. This is drawing geometry, not a uniformly sampled time series.",
        panels=panels,
    )
####


def diagnostic(points):
    """Equal temperature weighting, interpolating only inside the plotted path."""
    x, y = np.array(points).T
    if x[0] > x[-1]:
        x, y = x[::-1], y[::-1]
    ####
    assert np.all(np.diff(x) > 0) and x[0] <= -20 and x[-1] >= 60
    t = np.arange(-20, 61, 5)
    ppm = np.interp(t, x, y) * 1e4
    slope, offset = np.polyfit(t - 25, ppm, 1)
    residual = ppm - offset - slope * (t - 25)
    return dict(
        slope_ppm_per_c=round(slope, 3),
        intercept_ppm_at_25=round(offset, 2),
        rms_residual_ppm=round(float(np.sqrt(np.mean(residual**2))), 2),
        domain_c=[-20, 60],
        step_c=5,
    )
####




def recover():
    editions = json.loads((ROOT / "examples/imu_profiles/archive_checks.json").read_text())
    records = []
    for title, entries in SOURCES.items():
        family = title.split()[0]
        url, doc = next((k, v) for k, v in editions.items() if v["edition"] == title)
        for i, (page, fig, frame, stroke, limit) in enumerate(entries):
            accel = fig >= 17
            variant = not accel and family not in {"ADIS16500", "ADIS16501"}
            unit = "%" if accel or family.startswith("ADIS164") else "°/s"
            data = trace(doc["sha256"], url, page, fig, frame, {"Mean": [stroke]}, [-60, 100, -limit, limit])
            data.update(
                temperature="Ambient" if family.startswith("ADIS164") else "Temperature",
                edition=title,
                device=family + f"-{i + 1}" if variant else family,
                channel="Accelerometer" if accel else "Gyroscope",
                unit=unit,
                x_unit="°C",
                sweep=("Cold to hot" if i == len(entries) - 2 else "Hot to cold") if accel else None,
                linear_fit=diagnostic(data["series"]["Mean"]) if unit == "%" else None,
            )
            records.append(data)
        ####
    ####
    for page, fig, start, limits in [(111, "3.143", 534, [0, 4, -4, -2]), (119, "3.156", 694, [-4, 1, -2, 1])]:
        ids = {axis: [start + 2 * i, start + 2 * i + 1] for i, axis in enumerate("XYZ")}
        data = trace(FFI, URL, page, fig, 0, ids, limits, True)
        data.update(
            edition="FFI 2014/01970",
            device="hg1930",
            channel="Gyroscope" if page == 119 else "Accelerometer",
            unit="°/h" if page == 119 else "m/s²",
            x_unit="h" if page == 119 else "s",
            pre_sum_s=1,
        )
        records.append(data)
    ####
    return records
####




if __name__ == "__main__":
    runs = Path(__file__).parent / "data/hg1930_runs.json"
    if minute_plots() != json.loads(runs.read_bytes())["minute_plots"]:
        raise ValueError("FFI minute plots differ from the reviewed record")
    ####
    (Path(__file__).parent / "data/traces.json").write_text(
        json.dumps(recover(), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )
####
