"""Read printed traces directly from reviewed bytes. No model inputs or curve fitting.

Run with --sources pointing to the directory containing the named files.
This optional provenance step requires PyMuPDF and Pillow. The regular catalog
build uses the checked-in coordinates, without downloading or storing the sources.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).parents[1]
INPUTS = {
    "karlsruhe.pdf": (
        "3856c2d3f66d39a41fabe6c9821814cd50f2ddb8391ebb9ee73eeee0a69d83be",
        "https://www.h-ka.de/fileadmin/Hochschule_Karlsruhe_HKA/Bilder_FK-IMM/IMM_GEO/GUN/Abschluss/GUN_2203_Zimmermann-Thesis.pdf",
    ),
    "education-05-00026.pdf": (
        "cefa689dfb03731bbe9aa66057b24d37be6174a76c429c89af8f66ee7c8bc698",
        "https://mdpi-res.com/d_attachment/education/education-05-00026/article_deploy/education-05-00026.pdf",
    ),
    "sensors-23-07609.pdf": (
        "a981fad44669cab55213dc3a12bf3001896ab421798d608acd071a7d6019bd2e",
        "https://mdpi-res.com/d_attachment/sensors/sensors-23-07609/article_deploy/sensors-23-07609.pdf",
    ),
    "AV_gyr.png": (
        "3a3c993514fa6607e99de792eb6993433d1e792af2b85b91bc041bfe85b53536",
        "https://support.sbg-systems.com/sc/imu/files/latest/149815355/149815353/1/1774453506049/AV_gyr.png",
    ),
    "AV_acc.png": (
        "f8e257220ce3fc178c4d90d9592ce2232bc309b0a90b0d9eb8c404d441905743",
        "https://support.sbg-systems.com/sc/imu/files/latest/149815355/149815351/1/1774453506083/AV_acc.png",
    ),
}


def series(filename, title, condition, unit, bounds, frame, points, tolerance, **meta):
    """Use calibrated log grid intersections, not the edge of the bitmap."""
    x0, y0, x1, y1 = frame
    left, top, right, bottom = bounds
    axes = {}
    for axis, coordinates in points.items():
        x, y = np.array(coordinates).T
        t = 10 ** (left + (x - x0) * (right - left) / (x1 - x0))
        a = 10 ** (top + (y - y0) * (bottom - top) / (y1 - y0))
        if len(t) < 10 or not np.all(np.diff(t) > 0) or np.any(a <= 0):
            raise ValueError(f"Check {title} {axis}")
        axes[axis] = dict(tau_s=t.tolist(), values=a.tolist(), coordinates=coordinates)
    return dict(
        title=title,
        source=INPUTS[filename][1],
        sha256=INPUTS[filename][0],
        condition=condition,
        unit=unit,
        log10_bounds=bounds,
        grid=frame,
        axes=axes,
        reading_allowance_decades=tolerance,
        **meta,
    )


def niu(folder):
    import pymupdf

    filename = "education-05-00026.pdf"
    result = {}
    with pymupdf.open(folder / filename) as doc:
        paths = doc[5].get_drawings()
    # Keep path vertices closest to quarter decades. The blue, green and
    # red traces are split across two PDF paths each, separate from the key.
    for sensor, panel, unit, frame, bounds in [
        ("accel", "a", "m/s/h", [107.3957, 503.72, 284.97, 636.10], [-2, 2, 6, -1]),
        ("gyro", "b", "°/h", [328.9301, 508.183, 508.361, 635.659], [-2, 3, 6, -1]),
    ]:
        axes = {}
        for axis, color in zip("XYZ", [(0, 0, 1), (0, 1, 0), (1, 0, 0)], strict=True):
            vertices = []
            for path in paths:
                if (
                    path["color"] != color
                    or len(path["items"]) != 127
                    or not frame[0] - 0.1 <= path["rect"].x0 < frame[2]
                ):
                    continue
                for op, start, end in path["items"]:
                    if op != "l":
                        raise ValueError("Unexpected vector command")
                    vertices.extend([list(start), list(end)])
            x = np.array(vertices)[:, 0]
            idx = {int(np.argmin(abs(x - p))) for p in np.linspace(frame[0], max(x), 25)}
            axes[axis] = [[round(v, 4) for v in vertices[j]] for j in sorted(idx)]
        result[sensor] = series(
            filename,
            f"Niu et al. (2015), p. 31, Fig. 2{panel}",
            "Eight hours at 25 °C and 100 Hz. Read as deviation from the rate units and −½ slope. Table 3 units conflict.",
            unit,
            bounds,
            frame,
            axes,
            0.035,
            provisional=True,
            page=6,
            coordinate_unit="PDF pt from top left",
        )
    return result


def capuano(folder):
    from io import BytesIO
    from PIL import Image
    import pymupdf

    filename = "sensors-23-07609.pdf"
    result = {}
    for sensor, page, fig, images, unit, frame, bounds in [
        ("accel", 4, 1, [44, 45], "m/s²", [140, 59.5, 1290.5, 979.5], [-2, 4, 4, -6]),
        ("gyro", 5, 2, [48, 49], "rad/s", [136.5, 49.5, 1248.5, 938.5], [-2, 4, 4, -8]),
    ]:
        with pymupdf.open(folder / filename) as doc:
            tiles = [np.asarray(Image.open(BytesIO(doc.extract_image(i)["image"]))) for i in images]
            rects = [list(doc[page - 1].get_image_rects(i)[0]) for i in images]
        r, g, b = np.vstack(tiles).astype(float).transpose(2, 0, 1)
        # Only the lower part contains the solid blue estimate. Exclude
        # overprinted labels, the legend and all dashed fitted guides.
        y, x = np.where((b > r + 42) & (b > g + 14) & (g > r + 10) & (np.arange(len(r))[:, None] > 500))
        points = []
        for px in range(int(min(x)) + 4, int(max(x)) - 2, 18):
            ys = y[abs(x - px) <= 3]
            if len(ys) >= 7 and np.ptp(ys) <= 8:
                points.append([px, float(np.median(ys))])
        result[sensor] = series(
            filename,
            f"Capuano et al. (2023), p. {page}, Fig. {fig}",
            "Four-hour static study. Y only. SI and seconds inferred from Tables 2, 4 and 5. Same study as the configured coefficients.",
            unit,
            bounds,
            frame,
            {"Y": points},
            0.06,
            provisional=True,
            page=page,
            tiles_pt=rects,
            coordinate_unit="px from top left of stacked embedded images",
        )
    return result


def legacy(folder):
    from PIL import Image

    result = {}
    for sensor, filename, unit, frame, bounds, left, right in [
        ("gyro", "AV_gyr.png", "°/h", [217, 59, 912, 469], [-2, 2, 4, 0], 191, 862),
        ("accel", "AV_acc.png", "µg", [180, 50, 920, 468], [-2, 3, 4, 1], 155, 866),
    ]:
        a = np.asarray(Image.open(folder / filename).convert("RGB"))
        y, x = np.where(a.max(axis=2) < 35)
        points = []
        for px in range(left, right, 19):
            # Estimate the solid center trace across multiple dash periods.
            # Ignore the legend at upper right. The spread is not an error bar.
            ys = y[(abs(x - px) <= 8) & ((x < 815) | (y > 150))]
            if len(ys) < 25:
                raise ValueError("Missing center trace")
            points.append([px, float(np.median(ys))])
        result[sensor] = series(
            filename,
            "SBG Systems, legacy Pulse-40 V1, typical performance",
            "Mean across 32 sensors. Axis unspecified. Heading says variance but units and slope suggest deviation. Provisional reading only.",
            unit,
            bounds,
            frame,
            {"unspecified": points},
            0.045,
            coordinate_unit="px from top left",
            provisional=True,
            page_url="https://support.sbg-systems.com/sc/imu/latest/legacy-pulse-40-v1/performance-specifications",
        )
    return result


def zimmermann(folder):
    """BMI088 acceleration X, the green trace in the poster's sole Allan plot."""
    from io import BytesIO
    import pymupdf
    from PIL import Image

    filename = "karlsruhe.pdf"
    with pymupdf.open(folder / filename) as doc:
        image = Image.open(BytesIO(doc.extract_image(347)["image"]))
        rect = list(doc[0].get_image_rects(347)[0])
    if image.size != (560, 420):
        raise ValueError("Check BMI088 source image dimensions")
    r, g, b = np.asarray(image).astype(float).transpose(2, 0, 1)
    # Exclude the green legend stroke at y=68. Use the center of the
    # original stroke, omitting columns obscured by the blue MTi trace.
    y, x = np.where((g - np.maximum(r, b) > 35) & (np.arange(len(r))[:, None] > 69))
    columns = [*range(117, 455, 10), 455]
    data = [[col, float(np.median(y[x == col]))] for col in columns if np.any(x == col)]
    return {
        "accel": series(
            filename,
            "Zimmermann (2022), Hochschule Karlsruhe, p. 1, accelerometer X",
            "BMI088 component, X acceleration only. Record duration, filter settings and uncertainty are unreported. No transfer to assembled LiDAR units.",
            "µg",
            [-4, 4, 6, 0],
            [73, 31, 506, 373],
            {"X": data},
            0.04,
            page=1,
            tiles_pt=[rect],
            coordinate_unit="px from top left of embedded image 347",
        )
    }


def extract(folder):
    for filename, (digest, _) in INPUTS.items():
        if sha256((folder / filename).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Review changed source {filename}")
    return {
        "bmi088": zimmermann(folder),
        "iphone_4": niu(folder),
        "iphone_xr": capuano(folder),
        "sbg_pulse_40": legacy(folder),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, required=True)
    result = extract(parser.parse_args().sources)
    (HERE / "data/supplement.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
