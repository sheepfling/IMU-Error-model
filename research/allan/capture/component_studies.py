"""Recover independent ICM-20948 and BMI088 experiments. Use PDF vectors, never the fitted lines.

Run with --sources artifacts after recovery or supply a directory containing
cmu.pdf, uci.pdf and huang.pdf. A normal build uses the saved coordinates.
"""

import argparse
import csv
from pathlib import Path

import numpy as np

from research import captures
from research.recovery import verified_path

HERE = Path(__file__).parents[1]
COORDS = HERE / "data/icm20948.json"
CMU = {
    "title": "Jain, CMU-RI-TR-26-31 (2026), Figure B.20, p. 205",
    "source": "https://publications.ri.cmu.edu/storage/publications/2026/05/ri_thesis_20260505225109.pdf#page=231",
    "sha256": "7ac507b197333233697b01e514c24b52b4ffcb4a6ec2055a19e0091506d08f96",
    "page": 231,
    "sample_hz": 100,
    "record_hours": 66,
    "condition": "Independent 66 h recording at 100 Hz. Anti-alias filtering unknown. The catalog uses 200 Hz and datasheet densities specified at 10 Hz noise bandwidth. Shading in the study gives approximate 95% intervals (Appendix B, Eq. B.76). Only two complete 24 h windows fit.",
    "coordinates": "x, measurement y, lower limit y, upper limit y in PDF points from top left",
    "table": {
        "location": "B.2, p. 204. Ranges across axes, g = 9.81 m/s². No per-axis assignment.",
        "gyro": {
            "white_deg_sqrt_h": [0.34, 0.36],
            "flicker_deg_h": [19, 23],
            "walk_deg_h_sqrt_h": [30, 48],
            "instability_deg_h": [13, 16],
        },
        "accel": {
            "white_m_s_sqrt_h": [0.060, 0.064],
            "flicker_ug": [138, 143],
            "walk_ug_sqrt_h": [216, 421],
            "instability_ug": [95, 98],
        },
    },
}
UCI = {
    "title": "Jao, Wang and Shkel, Prio-IMU (2023), Figure 2, p. 3",
    "source": "https://bpb-us-e2.wpmucdn.com/faculty.sites.uci.edu/dist/e/700/files/2023/04/IEEE_Inertial_2023_Prioritizable_IMU_Array_v3.pdf#page=3",
    "sha256": "0a3d09849af99df483840ae5e88fd1e7d93b56d94dce2e549d0de037b17528bb",
    "page": 3,
    "sample_hz": 1800,
    "record_hours": None,
    "condition": "Prio-IMU prototype at 1800 Hz. Acceleration ±16 g, bandwidth 473 Hz. Angular rate ±2000 °/s, bandwidth 361.4 Hz. Three blue curves per sensor, axis order unidentified.",
    "coordinates": "x, measurement y in PDF points from top left, trace numbers denote PDF paint order only",
}


def source_drawings(path, source):
    import pymupdf

    with pymupdf.open(verified_path(path, source["sha256"])) as pdf:
        return pdf[source["page"] - 1].get_drawings()


def vertices(path):
    line = path["items"]
    if any(i[0] != "l" for i in line) or any(a[2] != b[1] for a, b in zip(line, line[1:])):
        raise ValueError("Expected a single polyline")
    return [[round(float(x), 5), round(float(y), 5)] for x, y in [line[0][1]] + [i[2] for i in line]]


def coordinates(panel, axis):
    samples = np.array(panel["points"][axis])
    result = []
    for j, values in enumerate(samples.T):
        tick0, tick1 = panel["x_ticks" if j == 0 else "y_ticks"]
        result.append(10 ** (tick0[1] + (tick1[1] - tick0[1]) * (values - tick0[0]) / (tick1[0] - tick0[0])))
    return result


def anchors(grid, number, low, high):
    if len(grid) != number or np.ptp(np.diff(grid)) > 0.01:
        raise ValueError(f"Check printed log ticks: {grid}")
    return [[round(grid[0], 5), low], [round(grid[-1], 5), high]]


def jain(paths):
    """Each blue centerline must reproduce the corresponding colored bottom overlay."""
    sensors = {"gyro": {}, "accel": {}}
    frames = [
        d["rect"] for d in paths if d["type"] == "f" and 185 < d["rect"].width < 187 and 69 < d["rect"].height < 70
    ]
    for (sensor, axis), box in zip(((s, a) for a in ["X", "Y", "Z", "summary"] for s in sensors), frames, strict=True):
        group = [d for d in paths if abs(d["rect"].y0 - box.y0) < 0.001 or box.y0 < d["rect"].y0 < box.y1]
        group = [d for d in group if box.x0 <= d["rect"].x0 < box.x1]
        grid = [d["rect"] for d in group if d["color"] and abs(d["color"][0] - 0.69) < 0.01]
        base = 1 if sensor == "gyro" else -3
        panel = dict(
            frame_pt=[round(v, 5) for v in box],
            x_ticks=anchors(sorted(r.x0 for r in grid if r.height > 69), 8, -2, 5),
            y_ticks=anchors(sorted((r.y0 for r in grid if r.width > 185), reverse=True), 3, base, base + 2),
            points={},
        )
        curves = [d for d in group if len(d["items"]) == 94]
        if axis == "summary":
            for label, curve in zip("XYZ", curves, strict=True):
                panel["points"][label] = vertices(curve)
                reference = coordinates(sensors[sensor][label], label)
                for separate, overlaid in zip(reference[:2], coordinates(panel, label), strict=True):
                    np.testing.assert_allclose(separate, overlaid, rtol=0.0001)
            continue
        (stroke,) = [d for d in curves if 0.12 < d["color"][0] < 0.13]
        (band,) = [d for d in group if len(d["items"]) == 190 and abs(d["fill_opacity"] - 0.3) < 0.001]
        ys = {}
        for point in band["items"]:
            x, y = point[1]
            ys.setdefault(round(x, 5), []).append(round(y, 5))
        readings = vertices(stroke)
        if len(ys) != len(readings) or any(len(v) != 2 for v in ys.values()):
            raise ValueError("CI vertices did not pair")
        panel["points"][axis] = [[x, y, max(ys[x]), min(ys[x])] for x, y in readings]
        sensors[sensor][axis] = panel
    return dict(**CMU, panels=sensors)


def jao(paths):
    sensors = {}
    for sensor, left, right in [("accel", 73, 167), ("gyro", 188, 284)]:
        panel = [d for d in paths if d["type"] == "s" and left <= d["rect"].x0 < right and 602 <= d["rect"].y0 < 677]
        grid = [d["rect"] for d in panel if len(d["items"]) == 1]
        xs = sorted(r.x0 for r in grid if r.height > 70)
        ys = sorted((r.y0 for r in grid if r.width > 90), reverse=True)
        strokes = [
            vertices(d) for d in panel if len(d["items"]) == 93 and d["color"][0] == 0 and 0.73 < d["color"][2] < 0.75
        ]
        n = 4 if sensor == "accel" else 5
        start = -2 if sensor == "accel" else -4
        sensors[sensor] = dict(
            x_ticks=anchors(xs, n, start, 4),
            y_ticks=anchors(ys, n, start, 4),
            frame_pt=[
                round(v, 5)
                for v in (
                    min(r.x0 for r in grid if r.width > 90),
                    min(r.y0 for r in grid if r.height > 70),
                    max(r.x1 for r in grid if r.width > 90),
                    max(r.y1 for r in grid if r.height > 70),
                )
            ],
            points=dict(zip(["trace1", "trace2", "trace3"], strokes, strict=True)),
        )
    return dict(**UCI, panels=sensors)


HUANG_PATH = HERE / "data/bmi088.json"

HUANG = {
    "title": "Huang et al. (2023), Figure 9, p. 2701",
    "source": "https://doi.org/10.1109/JSEN.2022.3229475",
    "retrieval_url": "https://imumaster-1257689502.cos.ap-shanghai.myqcloud.com/2023/02/An_Optimal_Fusion_Method_of_Multiple_Inertial_Measurement_Units_Based_on_Measurement_Noise_Variance_Estimation.pdf#page=9",
    "sha256": "757d76f18bf91c7d41fd55c85b25f8f77e34e335eb9bb53d92f27df47b4ad616",
    "page": 9,
    "sample_hz": 100,
    "record_hours": 12,
    "condition": "One BMI088 on a five-IMU board, 12 h static at 100 Hz. Figure 9 shows variance. Table III gives discrete variances from the study. The separate chip profile uses 200 Hz.",
    "coordinates": "Polyline vertices in PDF points from top left. Logarithmic ordinates in (°/s)² and (m/s²)².",
    "table3_white_variance": {
        "gyro_deg_s_squared": [0.0038866, 0.0051568, 0.0035692],
        "accel_m_s2_squared": [0.00048645, 0.00053906, 0.00056213],
    },
    "table3_step_variance": {
        "gyro_deg_s_squared": [1.1854e-11, 3.4589e-12, 4.9890e-12],
        "accel_m_s2_squared": [7.5947e-13, 8.4433e-13, 9.7850e-13],
    },
}


def huang_cell(paths, box):
    """Read a Table III cell from the pinned edition's outlined glyphs.

    The two fonts in this table use distinct counts of straight and cubic
    segments per glyph. The key was checked on the rendered table. Group
    enclosed contours with the outer glyph and skip the axis letter that
    shares the first numeric path. Reject unknown glyphs, including signs.
    """
    font = {
        (0, 11): "0", (8, 6): "1", (8, 8): "2", (2, 19): "3", (14, 0): "4",
        (8, 13): "5", (1, 13): "6", (8, 1): "7", (2, 16): "8", (2, 13): "9",
        (0, 4): ".", (12, 8): "×", (2, 4): "-", (0, 16): "0", (7, 7): "1",
        (8, 11): "2", (2, 20): "3", (16, 6): "4",
    }
    x0, y0, x1, y1 = box
    right = x0
    symbols = []
    for path in paths:
        a, b, c, d = path["rect"]
        if not (x0 < c and a < x1 and y0 <= b <= d <= y1 and path["type"] == "f"):
            continue
        previous, inside = None, False
        for item in path["items"]:
            if item[0] not in ("l", "c"):
                raise ValueError("Unrecognized Table III drawing command")
            start = item[1]
            if start != previous:
                inside = x0 <= start.x <= x1
                if inside and start.x > right:
                    symbols.append([0, 0])
            previous = item[-1]
            if inside:
                right = max(right, start.x, previous.x)
                symbols[-1][int(item[0] == "c")] += 1
    try:
        digits = "".join(font[lines, curves] for lines, curves in symbols)
    except KeyError as error:
        raise ValueError(f"Unrecognized Table III glyph in {box}") from error
    if digits.count("×10-") != 1:
        raise ValueError(f"Missing Table III exponent in {box}")
    return digits.replace("×10-", "e-")


def huang(paths):
    panels = {}
    for sensor, number, low in [("gyro", 48, -7), ("accel", 47, -8)]:
        curves = [d for d in paths if d["type"] == "s" and len(d["items"]) == number and d["rect"].width > 175]
        (box,) = [
            d["rect"]
            for d in paths
            if d["type"] == "f"
            and len(d["items"]) == 1
            and d["rect"].width > 175
            and 138 < d["rect"].height < 140
            and d["rect"].contains(curves[0]["rect"])
        ]
        grids = [
            d["rect"]
            for d in paths
            if d["type"] == "s"
            and len(d["items"]) == 1
            and d["color"]
            and 0.87 < d["color"][0] < 0.88
            and abs(d["rect"].y0 - box.y0) < 0.01
            and d["rect"].height > 138
        ]
        x = anchors(sorted(r.x0 for r in grids), 4, -2, 4)
        points = {}
        for line, axis, color in zip(
            curves, "XYZ", [(0, 0.45, 0.74), (0.85, 0.33, 0.1), (0.93, 0.69, 0.13)], strict=True
        ):
            np.testing.assert_allclose(line["color"], color, atol=0.01)
            points[axis] = vertices(line)
        panels[sensor] = dict(
            frame_pt=[round(v, 5) for v in box],
            x_ticks=x,
            y_ticks=[[round(box.y1, 5), low], [round(box.y0, 5), low + 5]],
            points=points,
        )
    return dict(**HUANG, panels=panels)


def board_study():
    study = captures.read(HUANG_PATH)
    result = {}
    for sensor, panel in study["panels"].items():
        axes = {}
        for axis in panel["points"]:
            t, var = coordinates(panel, axis)
            axes[axis] = dict(tau_s=t.tolist(), values=var.tolist())
        result[sensor] = dict(
            axes=axes,
            unit=captures.PANEL_UNITS["bmi088"][sensor],
            reading_allowance_decades=0.012,
            **{k: study[k] for k in ("title", "source", "sha256", "condition")},
        )
    return result


def component_study():
    study = captures.read(COORDS)["cmu"]
    results = {}
    for sensor, panels in study["panels"].items():
        axes = {}
        for axis, panel in panels.items():
            t, y, lo, hi = coordinates(panel, axis)
            axes[axis] = dict(tau_s=t.tolist(), values=y.tolist(), lower95=lo.tolist(), upper95=hi.tolist())
        # A quarter point on this figure is ~0.0105 log10 decades.
        results[sensor] = dict(
            axes=axes,
            unit=captures.PANEL_UNITS["cmu"][sensor],
            reading_allowance_decades=0.011,
            **{k: study[k] for k in ("title", "source", "sha256", "condition")},
        )
    return results


def secondary_rows():
    """Retain the unassigned prototype traces separately from the named-axis study."""
    from imu_catalog import catalog
    from research.allan.models.growth import components

    profile = catalog["icm_20948"].resolve()
    data = captures.read(COORDS)["uci"]
    for sensor, panel in data["panels"].items():
        cfg = profile.config.gyroscope if sensor == "gyro" else profile.config.accelerometer
        unit = captures.PANEL_UNITS["uci"][sensor]
        factor = np.pi / 180 if sensor == "gyro" else 0.00980665
        for label in panel["points"]:
            times, obs = coordinates(panel, label)
            usable = times >= profile.sample_period_s
            predictions = np.sqrt(sum(components(cfg, times[usable]).values()))
            if not np.all(predictions == predictions[0]):
                raise ValueError("Cannot match unnamed curves to a directional model")
            model = np.full_like(times, np.nan)
            model[usable] = predictions[0]
            for t, v, p in zip(times, obs, model, strict=True):
                yield dict(
                    device="icm_20948",
                    profile="nominal",
                    sensor=sensor,
                    trace=label,
                    tau_s=t,
                    printed_adev=v,
                    unit=unit,
                    observed_si=v * factor,
                    modeled_si=p if np.isfinite(p) else None,
                    observed_over_model=v * factor / p if np.isfinite(p) else None,
                    condition=data["condition"],
                    source=data["source"],
                    sha256=data["sha256"],
                )


def extract(root: Path) -> tuple[dict, dict]:
    """Return separate prototype panels for the ICM-20948 and BMI088 studies."""
    raw = dict(
        cmu=jain(source_drawings(root / "cmu.pdf", CMU)),
        uci=jao(source_drawings(root / "uci.pdf", UCI)),
    )
    board = huang(source_drawings(root / "huang.pdf", HUANG))
    return raw, board


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--output", type=Path, default=Path("artifacts/catalog-scales/prototype.csv"))
    args = parser.parse_args()
    if args.sources:
        raw, board = extract(args.sources)
        captures.propose(HUANG_PATH, board)
        captures.propose(COORDS, raw)
    rows = list(secondary_rows())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
