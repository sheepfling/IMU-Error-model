"""Preserve independent iPhone 4 and BMI085 figure readings and the coordinate transforms.

Use --phone and --oxford only to repeat extraction. The numerical evidence
is sufficient for ordinary builds and offline validation without a PDF.
"""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).parents[1]
PHONE = HERE / "data/iphone4_kos.json"
OXFORD = HERE / "data/bmi085_oxford.json"
KOS = "851ac2db46ab30de5c4fd2623a48d6b21e65fb03d086033c040d94b2a792525b"
BUCHANAN_PREFIX_BYTES = 46_349_618
BUCHANAN = "34620053bc1e7948f5cdc44949fec3a0a65e2eb399416af27584b5ed95a5ed74"
KOS_URL = "https://mdpi-res.com/d_attachment/sensors/sensors-16-00301/article_deploy/sensors-16-00301.pdf"
OX_URL = "https://ora.ox.ac.uk/objects/uuid:cc933f71-fbac-41a4-8166-04eed1283d80/files/dxd07gt363"


def verified(path: Path, digest: str) -> bytes:
    """Reproduce exactly the bytes read. Never authenticate the rest of a partial source."""
    with path.open("rb") as stream:
        raw = stream.read(BUCHANAN_PREFIX_BYTES if digest == BUCHANAN else -1)
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Use the recorded source edition for this extraction")
    return raw


def phone(path: Path) -> dict:
    """Extract colored marker bounds in original image pixels, omitting dashed guides and legend."""
    import pymupdf

    panels = {}
    with pymupdf.open(stream=verified(path, KOS), filetype="pdf") as doc:
        page = doc[9]
        for sensor, xref, left, right, top, bottom, exponent, levels in [
            ("accel", 420, 135, 727, 33, 857, 1, [.26, .26, .36]),
            ("gyro", 421, 108, 710, 34, 860, 3, [23, 20, 26]),
        ]:
            image = pymupdf.Pixmap(doc, xref)
            pixels = np.frombuffer(image.samples, np.uint8).reshape(image.height, image.width, 3)
            groups = {}
            for axis, color in zip("XYZ", [(192, 0, 0), (0, 176, 80), (31, 73, 125)], strict=True):
                y, x = np.where(np.all(pixels == color, axis=2))
                bounds = []
                for col in np.linspace(left, right, 16):
                    match = (abs(x-col) <= 13) & ((x < 495) | (y > 312))
                    xx, yy = x[match], y[match]
                    if len(xx) < 25 or np.ptp(yy) > 22 or np.ptp(yy) < 14:
                        raise ValueError("Ambiguous marker")
                    bounds.append([int(v) for v in (xx.min(), yy.min(), xx.max(), yy.max())])
                groups[axis] = dict(rgb=color, marker_boxes_px=bounds)
            panels[sensor] = dict(
                pdf_object=xref, page_box_pt=[round(v, 4) for v in page.get_image_rects(xref)[0]],
                size_px=[image.width, image.height], unit="mg₀" if sensor == "accel" else "mdeg/s",
                printed_at_one_second_xyz=levels, x_grid_log2=[[left, -6], [right, 9]],
                y_grid_log10=[[top, exponent], [bottom, exponent-3]], axes=groups,
            )
    return dict(
        sha256=KOS, url=KOS_URL, doi="10.3390/s16030301", title="Kos, Tomažič & Umek (2016), p. 10, Fig. 4",
        page=10, panels=panels, frame="xyxy, top left. PDF in points, embedded image in pixels inclusive.",
        condition="Single iPhone 4, stationary at room temperature and low power. Use the printed dyadic ticks "
                  "and ordinate marked root AV. The text instead describes one sample per decade at 0.1–1,000 s. "
                  "The exact acquisition rate and internal temperature are unresolved.",
        reported_duration_s=10000,
        group_summary=dict(page=11, phones=6, mean_vrw_mg0_sqrt_hz=.25, mean_arw_mdeg_s_sqrt_hz=28),
        reading_allowance_decades=.015,
        allowance="Four vertical pixels rounded up. Allow for overlap of the red and green markers. "
                  "This is a digitization perturbation, separate from finite-record uncertainty.",
    )


def oxford_paths(path: Path) -> tuple[int, list[dict]]:
    """Read the intact page in an incomplete Wayback response. Never store the repaired PDF."""
    import pymupdf

    raw = verified(path, BUCHANAN)
    with pymupdf.open(stream=raw, filetype="pdf") as partial:
        # The response ends during an unrelated image and lacks the final
        # page tree. Only reattach existing page dictionaries, in memory.
        ids = [i for i in range(1, partial.xref_length()) if partial.xref_get_key(i, "Type")[1] == "/Page"]
        if ids[30] != 860:
            raise ValueError("Unexpected page tree")
        catalog, pages = partial.get_new_xref(), partial.get_new_xref()
        partial.update_object(catalog, f"<< /Type /Catalog /Pages {pages} 0 R >>")
        refs = " ".join(f"{i} 0 R" for i in ids)
        partial.update_object(pages, f"<< /Type /Pages /Count {len(ids)} /Kids [{refs}] >>")
        partial.xref_set_key(-1, "Root", f"{catalog} 0 R")
        for i in ids:
            partial.xref_set_key(i, "Parent", f"{pages} 0 R")
        with pymupdf.open(stream=partial.tobytes(garbage=1), filetype="pdf") as recovered:
            page = recovered[30]
            if "Figure 2.5:" not in page.get_text() or "BMI085" not in page.get_text():
                raise ValueError("Missing the figure caption")
            plots = page.get_drawings()
    return len(raw), plots


def oxford(path: Path) -> dict:
    """Extract measured curves without including fitted guide lines or symbols."""
    length, plots = oxford_paths(path)
    axes = {}
    for j, axis in enumerate("XYZ"):
        line = plots[88+j]["items"]
        if any(seg[0] != "l" for seg in line) or any(a[2] != b[1] for a, b in zip(line, line[1:])):
            raise ValueError("Unexpected discontinuity")
        vertices = [[round(v, 5) for v in point] for point in [line[0][1], *(seg[2] for seg in line)]]
        axes[axis] = dict(path=88+j, xy_pt=vertices)
    return dict(
        sha256=BUCHANAN, url=OX_URL, title="R. Buchanan (2023), Oxford thesis, p. 22, Fig. 2.5",
        pdf_page=31, printed_page=22, page_object=860, size_bytes=length, complete_pdf=False,
        condition="BMI085 accelerometer example, 3 h at 100 Hz. Incomplete archive, intact figure and caption. "
                  "The 200 Hz catalog setting differs. No gyro measurements or host assembly identified here.",
        frame="Absolute points from upper left. Solid paths only. Exclude guides, stars and circles.",
        x_grid_log10=[[round(plots[n]["rect"].x0, 5), e] for n, e in [(0, -1), (4, 3)]],
        y_grid_log10=[[round(plots[n]["rect"].y0, 5), e] for n, e in [(40, -5), (51, -3)]],
        unit="m/s²", reading_allowance_decades=.025,
        allowance="One point on each axis and local log slope of 0.5 give 0.0223 decades. Rounded up.",
        axes=axes,
    )


def decode(grid: list, values: np.ndarray) -> np.ndarray:
    (a, u), (b, v) = grid
    return 10.**(u + (values-a)*(v-u)/(b-a))


def additional() -> dict:
    """One panel per axis for independent comparison, never an additional baseline truth set."""
    book = {}
    kos = json.loads(PHONE.read_bytes())
    ox = json.loads(OXFORD.read_bytes())
    if (kos["sha256"], ox["sha256"]) != (KOS, BUCHANAN):
        raise ValueError("Unknown figure editions")

    def record(study, device, name, sensor, axis, unit, times, values, hz, duration, indices=None):
        book.setdefault(device, {})[name] = dict(
            title=study["title"], source=study["url"]+"#page="+str(study.get("pdf_page", study.get("page"))),
            sha256=study["sha256"], sensor=sensor, axis=axis, condition=study["condition"],
            sample_hz=hz, record_hours=duration/3600, printed_statistic="deviation", printed_unit=unit,
            reading_allowance_decades=study["reading_allowance_decades"],
            samples=dict(tau_s=times.tolist(), values=values.tolist(), vertex_indices=indices),
        )

    for sensor, panel in kos["panels"].items():
        for axis, data in panel["axes"].items():
            boxes = np.array(data["marker_boxes_px"])
            (x0, e0), (x1, e1) = panel["x_grid_log2"]
            t = np.arange(e0, e1+1)
            if np.max(abs(boxes[:, [0, 2]].mean(1) - np.linspace(x0, x1, len(t)))) > 1:
                raise ValueError("Unmatched dyadic tick")
            y = decode(panel["y_grid_log10"], boxes[:, [1, 3]].mean(1))
            name = f"Kos {sensor} {axis}"
            record(kos, "iphone_4", name, sensor, axis, panel["unit"], 2.**t, y, None, kos["reported_duration_s"])
    for axis, data in ox["axes"].items():
        x, y = np.array(data["xy_pt"]).T
        times = decode(ox["x_grid_log10"], x)
        values = decode(ox["y_grid_log10"], y)
        # Select real vertices rather than interpolating a first-decade gap.
        # Do not count dense path fluctuations as independent observations.
        selected = sorted({int(np.argmin(abs(np.log10(times) - a))) for a in np.arange(-1., 3.01, .125)})
        if not np.all(np.diff(times[selected]) > 0):
            raise ValueError("Check figure sampling")
        record(ox, "bmi085", f"Oxford accel {axis}", "accel", axis, ox["unit"],
               times[selected], values[selected], 100, 10800, selected)
    return book


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--phone", type=Path)
    parser.add_argument("--oxford", type=Path)
    args = parser.parse_args()
    if args.phone:
        PHONE.write_text(json.dumps(phone(args.phone), indent=2, ensure_ascii=False) + "\n")
    if args.oxford:
        OXFORD.write_text(json.dumps(oxford(args.oxford), separators=(",", ":"), ensure_ascii=False) + "\n")
    for d, studies in additional().items():
        print(d, sum(len(r["samples"]["values"]) for r in studies.values()), "selected readings")
