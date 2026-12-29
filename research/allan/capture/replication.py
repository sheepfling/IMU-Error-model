"""Independent repeats and unit comparisons. Regenerate source vertices with --sources DIR.

A plotted run, an unidentified axis and a different chip never become extra
XYZ axes of the manufacturer's reference trace. No inverse modeling here.
"""

import argparse
from pathlib import Path

import numpy as np

from research import captures
from research.recovery import verified_path
from research.allan.capture.additional_figures import additional
from research.allan.capture.component_studies import COORDS, coordinates, source_drawings
from research.allan.models.growth import components

SOURCE = (Path(__file__).parents[1] / "data/replication.json")
ADIS = {
    "title": "Lethander & Taylor (2023)",
    "source": "https://navi.ion.org/content/navi/70/3/navi.563.full.pdf",
    "sha256": "10210fd8f0d0b79e5fc0dbf04e22e0b59c60d02c6e939462644e3f2a99525b0b",
    "doi": "10.33012/navi.563",
    "license": "CC BY 4.0",
    "coordinates": "PDF points from top left. Solid vertices only. Clipped boundary intersections removed.",
    "printed_unit": "(°/s)²",
    "printed_statistic": "variance",
    "sensor": "gyro",
    "sample_hz": None,
    "reading_allowance_decades": 0.012,
}
ICM = {
    "title": "Zhu et al. (2026), Figure 2 and Table 3, p. 13",
    "source": "https://mdpi-res.com/d_attachment/micromachines/micromachines-17-00969/article_deploy/micromachines-17-00969.pdf#page=13",
    "sha256": "18434f64ac279e692ea4c8aa8901c331a674779305fb122582c3d392f49f3197",
    "doi": "10.3390/mi17080969",
    "license": "CC BY 4.0",
    "page": 13,
    "image_pt": [166.089, 276.917, 492.129, 441.797],
    "size_px": [1955, 988],
    "coordinates": "Embedded RGB image pixels, from top left. Each plotted line sampled separately. Skip hidden or ambiguous marks.",
    "printed_unit": "°/s",
    "printed_statistic": "deviation",
    "sensor": "gyro",
    "axis": "unspecified",
    "sample_hz": 200,
    "record_hours": 8,
    "reading_allowance_decades": 0.025,
    "condition": "Eight single-axis gyros from a stationary array at 200 Hz for 8 h. The paper omits axis identity. Only the common gyro prediction can be compared.",
    "table3_stability_deg_h": [3.26, 3.13, 3.20, 3.09, 1.35, 2.22, 3.09, 4.35],
}


def repetitions(directory):
    """Read the gyro variances of one ADIS16470 across runs and of different units."""
    results = {}
    for page, axes, count in [(17, "XYZ", 20), (18, "X", 12)]:
        drawings = source_drawings(directory / "leth.pdf", dict(ADIS, page=page))
        boxes = [
            item["rect"]
            for item in drawings
            if item["type"] == "f"
            and len(item["items"]) == 1
            and 200 < item["rect"].width < 220
            and 150 < item["rect"].height < 162
        ]
        for axis, box in zip(axes, boxes, strict=True):
            traces = {}
            for d in drawings:
                if d["type"] != "s" or len(d["items"]) not in (17, 18) or d["dashes"] != "[] 0":
                    continue
                if not box.contains(d["items"][0][1]):
                    continue
                points = []
                for segment in d["items"]:
                    for pt in segment[1:]:
                        point = [round(pt.x, 5), round(pt.y, 5)]
                        # Three Y paths meet the plot edge. The intersections are
                        # not samples and parts of the curves are absent.
                        if box.y0 + 0.02 < pt.y < box.y1 - 0.02 and (not points or points[-1] != point):
                            points.append(point)
                traces[f"line{len(traces) + 1}"] = points
            if len(traces) != count:
                raise ValueError("Check the number of solid traces")
            name = "runs" if page == 17 else "devices"
            note = (
                "One stationary unit, 20 runs of five hours each. Lines identify runs only within this panel."
                if page == 17
                else "Twelve different units, X gyro only. Record lengths are not identified for this panel."
            )
            results[name + "_" + axis] = dict(
                ADIS,
                axis=axis,
                page=page,
                frame_pt=[round(v, 5) for v in box],
                title=ADIS["title"] + f", Figure {page - 7}, p. {page}",
                source=ADIS["source"] + f"#page={page}",
                condition=note + " The paper plots variance. Comparisons use its square root.",
                record_hours=5 if page == 17 else None,
                x_ticks=[[round(box.x0, 5), -2], [round(box.x1, 5), 4]],
                y_ticks=[[round(box.y1, 5), -6], [round(box.y0, 5), -3]],
                points=traces,
            )
    return results


def array_study(directory):
    """Sparse readings from the eight individual traces, omitting the fusion results."""
    import pymupdf

    path = verified_path(directory / "mic.pdf", ICM["sha256"])
    with pymupdf.open(path) as doc:
        page = doc[ICM["page"] - 1]
        (img,) = page.get_images()
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.Pixmap(doc, img[0]))
        np.testing.assert_allclose(page.get_image_rects(img[0])[0], ICM["image_pt"], atol=0.001)
        assert [pix.width, pix.height] == ICM["size_px"]
        rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3).astype(float)
    results = {}
    for j, (x0, x3, y0, y4, xend) in enumerate([(128, 815, 70, 797, 894), (1164, 1824, 75, 792, 1901)]):
        traces = {}
        for i, color in enumerate([(0, 114, 189), (239, 176, 32), (117, 171, 48), (163, 18, 49)]):
            points = []
            for x in [round(x0 + (x3 - x0) * n / 20) for n in range(1, 23)] + [xend - 2]:
                # Keep the readout only when it is unambiguous at this x.
                samples = rgb[245:y4, x - 1 : x + 2, :]
                hit = np.linalg.norm(samples - color, axis=2) < 53
                ys = np.flatnonzero(hit.any(axis=1)) + 245
                if len(ys) >= 2 and np.ptp(ys) <= 8:
                    points.append([x, float(np.median(ys))])
            if len(points) < 8:
                raise ValueError("Too few visible readings")
            traces["IMU" + str(j * 4 + i + 1)] = points
        results[f"group{j + 1}"] = dict(ICM, x_ticks=[[x0, -1], [x3, 3]], y_ticks=[[y0, 0], [y4, -4]], points=traces)
    return results


def read_studies():
    data = captures.read(SOURCE)
    prototype = captures.read(COORDS)["uci"]
    panels = prototype.pop("panels")
    data["icm_20948"] = {
        s: dict(
            prototype,
            **panel,
            sensor=s,
            axis="unspecified",
            printed_statistic="deviation",
            printed_unit="°/s" if s == "gyro" else "mg",
            reading_allowance_decades=0.015,
        )
        for s, panel in panels.items()
    }
    poster = captures.read(SOURCE.with_name("supplement.json"))["bmi088"]["accel"]
    data["bmi088"] = {
        "poster": dict(
            poster,
            axis="X",
            sensor="accel",
            sample_hz=None,
            record_hours=None,
            printed_unit=poster["unit"],
            printed_statistic="deviation",
        )
    }
    for name, studies in additional().items():
        if name in data:
            raise ValueError("Study would overwrite an existing comparison")
        data[name] = studies
    return data


def source_traces(panel):
    if "samples" in panel:
        samples = panel["samples"]
        factor = {"mdeg/s": np.pi/180000, "mg₀": .00980665, "m/s²": 1}[panel["printed_unit"]]
        y = np.array(samples["values"])
        yield panel["axis"], np.array(samples["tau_s"]), y, y * factor
        return
    if panel["printed_unit"] == "µg":
        trace = panel["axes"]["X"]
        printed = np.array(trace["values"])
        yield "X", np.array(trace["tau_s"]), printed, printed * 9.80665e-6
        return
    factor = 0.00980665 if panel["printed_unit"] == "mg" else np.pi / 180
    for label in panel["points"]:
        times, printed = coordinates(panel, label)
        observed = np.sqrt(printed) if panel["printed_statistic"] == "variance" else printed
        yield label, times, printed, observed * factor


def compile_repeats(studies, profiles):
    """No comparison below an offering's sampling interval or across unequal axes."""
    summaries = []
    for group, panel in studies.items():
        sensor, axis = panel["sensor"], panel["axis"]
        records = {}
        for label, times, printed, y in source_traces(panel):
            predictions = {}
            for key, p in profiles.items():
                cfg = p.config.gyroscope if sensor == "gyro" else p.config.accelerometer
                if (times < p.sample_period_s).all():
                    continue
                usable = times >= p.sample_period_s
                predicted = np.sqrt(sum(components(cfg, times[usable]).values()))
                if axis == "unspecified" and not np.all(predicted == predicted[0]):
                    continue
                j = 0 if axis == "unspecified" else "XYZ".index(axis)
                predictions[key] = predicted[j].tolist()
            # Store the union of usable observations once. Each prediction is
            # aligned to the suffix starting at that profile's native interval.
            if not np.all(np.diff(times) > 0):
                raise ValueError("Expected strictly increasing averaging times")
            use = times >= min(p.sample_period_s for p in profiles.values())
            records[label] = dict(
                tau_s=times[use].tolist(),
                observed_si=y[use].tolist(),
                printed_values=printed[use].tolist(),
                predictions=predictions,
            )
        keys = (
            "title",
            "source",
            "sha256",
            "condition",
            "axis",
            "sensor",
            "reading_allowance_decades",
            "printed_unit",
            "printed_statistic",
            "sample_hz",
            "record_hours",
        )
        summaries.append(dict(group=group, **{k: panel[k] for k in keys}, traces=records))
    return summaries


def extract(root: Path) -> dict:
    """Read separate studies from their original documents, keyed by the identified product."""
    return {"ADIS16470": repetitions(root), "ICM-42688-P": array_study(root)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, required=True)
    args = parser.parse_args()
    data = extract(args.sources)
    captures.propose(SOURCE, data)
    for key, study in read_studies().items():
        for group, panel in study.items():
            print(key, group, sum(len(t[1]) for t in source_traces(panel)))
