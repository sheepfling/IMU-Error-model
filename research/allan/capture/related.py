"""Recover family-level Honeywell observations without assigning a test to an ordering suffix.

Only the optional extraction requires PyMuPDF and locally supplied publications.
No observations from this module are inputs to profile fitting or time eligibility.
"""

import argparse
from collections.abc import Iterator
from hashlib import sha256
import json
from math import radians
from pathlib import Path

import numpy as np

from examples.catalog.family_studies import DATA, HOU, YI, calibration_readings, family_data, related_coefficients
from research.allan.horizons import OUT, write
from research.allan.capture.tabulated import cell_rows
from research.allan.capture.simulation_sources import rows as simulation_rows
from research.allan.capture.pulse_visibility import readings as pulse_readings


def bitmap(doc, xrefs):
    import pymupdf

    arrays = []
    for index in xrefs:
        pix = pymupdf.Pixmap(doc, index)
        arrays.append(np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3))
    return np.vstack(arrays)


def read_series(pixels, rgb, frame, bounds, legend):
    """Sample actual colored strokes at quarter decades, omitting covered or ambiguous sections."""
    left, top, right, bottom = frame
    x0, x1, y0, y1 = bounds
    same = np.all(pixels == rgb, axis=-1)
    same[:top] = same[bottom + 1 :] = False
    x, y, w, h = legend
    same[y:h, x:w] = False
    columns = [left + (right - left) * (i - x0) / (x1 - x0) for i in np.arange(-2, x1 + 0.01, 0.25)]
    samples = []
    for target in columns:
        for col in sorted(
            range(max(round(target) - 2, left), min(round(target) + 2, right) + 1), key=lambda i: abs(i - target)
        ):
            rows = np.flatnonzero(same[:, col])
            if not rows.size or np.ptp(rows) > 6:
                continue
            samples.append([col, float(np.median(rows))])
            break
    if len(samples) < 6:
        raise ValueError("Too few visible readings to identify the axis")
    return samples


def coordinates(name, directory, digest):
    import pymupdf

    path = directory / name
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected edition of {name}")
    return pymupdf.open(path)


def extract(directory):
    records = []
    with coordinates("hou.pdf", directory, HOU) as doc:
        for page, xref, number, left, unit, y0, legend in [
            (128, 562, "5.7", 61, "°/h", -1, [500, 430, 655, 516]),
            (130, 575, "5.8", 60, "m/s/h", -2, [395, 430, 624, 509]),
        ]:
            image = bitmap(doc, [xref])
            frame = [left, 50, left + 595, 520]
            bounds = [-3, 4, y0, 3]  # bitmap is vertically reversed in the printed PDF
            for label, rgb in zip("XYZ", [[0, 0, 255], [0, 127, 0], [255, 0, 0]], strict=True):
                points = read_series(image, rgb, frame, bounds, legend)
                records.append(
                    dict(
                        study="Hou",
                        sha256=HOU,
                        page=page,
                        figure=number,
                        axis=label,
                        sensor="gyro" if number == "5.7" else "accel",
                        unit=unit,
                        xrefs=[xref],
                        crop_pt=[list(doc[page - 1].get_image_info()[0]["bbox"])],
                        frame_px=frame,
                        log10_bounds=bounds,
                        rgb=rgb,
                        excluded_legend_px=legend,
                        points_px=points,
                    )
                )
    with coordinates("osu.pdf", directory, YI) as doc:
        for j, (page, first) in enumerate([(171, 600), (171, 602), (172, 607), (172, 609), (173, 614), (173, 616)]):
            # The two embedded image strips have complementary heights.
            image = bitmap(doc, [first, first + 1])
            black = image.max(axis=-1) < 40
            left, right = np.flatnonzero(black.sum(axis=0) > 600)
            top, bottom = np.flatnonzero(black.sum(axis=1) > 800)
            frame = [int(left), int(top), int(right), int(bottom)]
            accel = j < 3
            # B.24, B.25 and B.26 use three distinct ordinate grids.
            y0, y1 = (-1, -8) if accel else [(-3, -7), (-3, -8), (-2, -7)][j - 3]
            bounds = [-2, 4, y0, y1]
            rgb = [191, 0, 191] if accel else [0, 128, 0]  # observed traces only, excluding the guides
            legend = [783, 71, 1086, 247 if accel else 165]
            pics = doc[page - 1].get_image_info(xrefs=True)
            crops = [list(pic["bbox"]) for pic in pics if pic["xref"] in (first, first + 1)]
            if len(crops) != 2:
                raise ValueError("Missing image strip")
            points = read_series(image, rgb, frame, bounds, legend)
            records.append(
                dict(
                    study="Yi",
                    sha256=YI,
                    page=page,
                    figure="B." + str(21 + j),
                    axis="XYZ"[j % 3],
                    sensor="accel" if accel else "gyro",
                    unit="m/s²" if accel else "rad/s",
                    xrefs=[first, first + 1],
                    crop_pt=crops,
                    frame_px=frame,
                    log10_bounds=bounds,
                    rgb=rgb,
                    excluded_legend_px=legend,
                    points_px=points,
                )
            )
    return records


def archive_rows(studies: list[dict]) -> Iterator[dict]:
    factor = {"°/h": radians(1.0) / 3600, "rad/s": 1, "m/s²": 1, "m/s/h": 1 / 3600}
    for study in studies:
        for item in study["figures"]:
            for label, values in item["series"].items():
                origin = item.get("axes", {}).get(label, item)
                for x, y in values:
                    yield dict(
                        study=study["label"],
                        family=study["family"],
                        tested_suffix=None,
                        use="Family context only",
                        condition=study["description"],
                        channel=item["channel"],
                        axis=label,
                        figure=origin["figure"],
                        pdf_page=origin["pdf_page"],
                        url=item["url"].split("#")[0] + "#page=" + str(origin["pdf_page"]),
                        sha256=item["sha256"],
                        printed_x=x,
                        x_unit=item["x_unit"],
                        printed_adev=y,
                        unit=item["unit"],
                        averaging_s=x * (3600 if item["x_unit"] == "h" else 1),
                        adev_si=y * factor[item["unit"]],
                    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, help="Directory containing hou.pdf and osu.pdf")
    parser.add_argument("--write", action="store_true", help="Update cropped coordinate register")
    args = parser.parse_args()
    if args.write and not args.sources:
        parser.error("Supply the exact publications to update coordinates")
    if args.sources:
        readings = extract(args.sources)
        if args.write:
            DATA.write_text(json.dumps(readings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        elif readings != json.loads(DATA.read_bytes()):
            raise ValueError("Coordinate register changed")
    OUT.mkdir(exist_ok=True, parents=True)
    results = list(archive_rows(family_data()))
    write(results, OUT / "family_readings.csv")
    write(list(related_coefficients()), OUT / "family_coefficients.csv")
    write(list(cell_rows()), OUT / "printed_cells.csv")
    write(list(simulation_rows()), OUT / "simulation_inputs.csv")
    write(list(pulse_readings()), OUT / "pulse_short.csv")
    write(list(calibration_readings()), OUT / "thermal_markers.csv")
    print(len(results), "family-only readings, two coefficient rows, zero grade assignments")
