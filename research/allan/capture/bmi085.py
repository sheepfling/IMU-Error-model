"""Reconstruct BMI085 wavelet plots from stored numeric strokes.

The two editions and the training example are cross-checks, not additional
recordings. Re-extraction needs the two original PDFs and PyMuPDF. Normal
replay uses the saved coordinates and requires neither.
"""

from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from research.allan.models.growth import solve

HERE = Path(__file__).parents[1]
FILE = HERE / "data/bmi085.json"
EARLY = "2889e72eadad1e899aa5290985d9b2eede5c027c068dac37a4994e1601127155"
LATE = "cfabdb1e58fcb32a88cf60f1789b38e4e9933c746366e7db401d48ae933ffb68"
SOURCES = {
    EARLY: ("https://scaillet.ch/pdfs/MS_GMWM.pdf", "Bakalli et al. 2021, Figures 2 and 7"),
    LATE: ("https://www.unige.ch/gfri/application/files/8216/7947/7781/MS_GMWM.pdf",
           "Bakalli et al. 2023, Figures 1 and 6"),
    "4a8baf19607beff5801b0c91d588cd92d3a4883a2be9a0a909b3684cc130f91e": (
        "https://smac-group.github.io/computing/2016/05/23/process-to-haar-wavelet-variance-formulae.html",
        "SMAC, Process to Haar Wavelet Variance Formulae, May 2016",
    ),
    "314c2bab3c3ef0156da6c958226a053fea66a1ed136336305497aa3253b7a9db": (
        "https://www.bosch-sensortec.com/media/boschsensortec/downloads/product_flyer/bst-bmi085-fl000.pdf",
        "Bosch BST-BMI085-FL0000, preliminary, January 2018",
    ),
}

# Each drawing uses two labelled ticks per axis, (path index, base-10 exponent).
# PDF page, printed page, figure, sensor, first central stroke, replicates,
# x ticks, y ticks. The 2021 abscissae cannot be taken literally.
PANELS = {
    EARLY: [
        (3, 3, 2, "accel", 29, 8, ((2, 1), (7, 6)), ((9, -6), (13, -2))),
        (3, 3, 2, "gyro", 255, 8, ((230, 1), (235, 6)), ((236, -10), (239, -4))),
        (12, 12, 7, "accel", 21, 1, ((1, 1), (7, 7)), ((8, -9), (12, -5))),
        (12, 12, 7, "gyro", 170, 1, ((135, 1), (141, 7)), ((142, -11), (146, -7))),
    ],
    LATE: [
        (2, 3, 1, "accel", 30, 8, ((1, -2), (7, 4)), ((9, -6), (13, -2))),
        (2, 3, 1, "gyro", 257, 8, ((230, -2), (236, 4)), ((237, -10), (240, -4))),
        (9, 10, 6, "accel", 309, 1, ((289, -2), (295, 4)), ((296, -9), (300, -5))),
        (9, 10, 6, "gyro", 458, 1, ((423, -2), (429, 4)), ((430, -11), (434, -7))),
    ],
}


def extract(cache: Path) -> dict:
    """Return sources, labelled grids, central paths and original shaded polygon vertices."""
    import pymupdf

    panels = []
    for digest, definitions in PANELS.items():
        raw = (cache / f"{digest}.pdf").read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError("Wrong edition of wavelet study")
        with pymupdf.open(stream=raw, filetype="pdf") as pdf:
            for page, printed, figure, sensor, first, count, x_ticks, y_ticks in definitions:
                paths = pdf[page - 1].get_drawings()

                def grid(key, ticks):
                    return [[round(getattr(paths[j]["rect"], key), 5), e] for j, e in ticks]

                traces = []
                for i in range(first, first + 25*count, 25):
                    line, band = paths[i]["items"], paths[i-1]["items"]
                    if len(line) != 22 or len(band) != 46 or any(s[0] != "l" for s in line + band):
                        raise ValueError("Unexpected PDF stroke")
                    mid = [line[0][1]] + [item[2] for item in line]
                    boundary = [item[1] for item in band]
                    pts = []
                    for j, p in enumerate(mid):
                        lower, upper = boundary[j], boundary[-1-j]
                        if abs(lower.x-p.x) > .001 or abs(upper.x-p.x) > .001 or lower.y < p.y or upper.y > p.y:
                            raise ValueError("Confidence polygon and data do not align")
                        pts.append([round(v, 5) for v in (p.x, p.y, lower.y, upper.y)])
                    traces.append(dict(path=i, points=pts))
                panels.append(dict(sha256=digest, pdf_page=page, printed_page=printed, figure=figure,
                                   channel=sensor, axis="X", x_grid=grid("x0", x_ticks), y_grid=grid("y0", y_ticks),
                                   unit="(rad/s)²" if sensor == "gyro" else "(m/s²)²", traces=traces))
    return dict(
        sources={key: dict(url=url, edition=title) for key, (url, title) in SOURCES.items()},
        coordinates="PDF points from upper left. Each grid pair gives position and log10 value.",
        columns=["x", "wavelet_variance_y", "plotted_lower_y", "plotted_upper_y"],
        condition="BMI085 X, static at 20 °C, 200 Hz. Eight 12 h training replicates of 16 reported. "
                  "Trace order follows PDF painting order. The separate training example is not a ninth trial.",
        limitation="All abscissae labelled seconds. Only use the 2023 time grid. "
                   "Absolute variance scales disagree. Use within-trace shape only. "
                   "Plotted 95% interval vertices are archived without reinterpreting or pooling confidence.",
        panels=panels,
        flyer_cells=[
            dict(page=1, box_pt=[113.25, 494.7, 129.45, 504.73], metric="gyro instability", relation="<",
                 value=2, unit="°/h", note="No averaging time or normalization stated. Do not treat as equality."),
            dict(page=1, box_pt=[461.58, 483.35, 489.38, 493.39], metric="typical accel density",
                 value=120, unit="µg/√Hz", note="Preliminary, no axis assignment. Keep later split specification."),
            dict(page=1, box_pt=[462.60, 496.38, 485.13, 506.41], metric="typical gyro density",
                 value=.014, unit="°/s/√Hz"),
        ],
    )


def decode(panel: dict) -> tuple[np.ndarray, np.ndarray]:
    """Printed scales by point and WV by trace, point and ordinate (central, lower, upper)."""
    def logarithmic(grid, coord):
        (u, a), (v, b) = grid
        return 10.**(a + (coord-u)*(b-a)/(v-u))

    data = np.array([t["points"] for t in panel["traces"]])
    if data.shape[1:] != (23, 4) or not np.allclose(data[:, :, 0], data[0, :, 0]):
        raise ValueError("Invalid wavelet figure")
    scales = logarithmic(panel["x_grid"], data[0, :, 0])
    wavelet = logarithmic(panel["y_grid"], data[:, :, 1:])
    if np.any(wavelet[:, :, 1] > wavelet[:, :, 0]) or np.any(wavelet[:, :, 0] > wavelet[:, :, 2]):
        raise ValueError("Invalid wavelet intervals")
    return scales, wavelet


def replicated(sensor: str) -> tuple[np.ndarray, np.ndarray, dict]:
    """Return averaging seconds, normalized deviations and edition comparisons for X only."""
    data = json.loads(FILE.read_bytes())
    panels = [p for p in data["panels"] if p["channel"] == sensor]
    if [(p["sha256"], p["figure"], p["axis"]) for p in panels] != [
        (EARLY, 2, "X"), (EARLY, 7, "X"), (LATE, 1, "X"), (LATE, 6, "X")
    ]:
        raise ValueError("Recheck BMI085 panels")
    levels = 2.**np.arange(1, 24)
    tau = levels / (2*200)
    ordinates = []
    for panel, multiplier in zip(panels, [1., 5., .005, .005], strict=True):
        x, wv = decode(panel)
        if not np.allclose(x, levels * multiplier, rtol=.001):
            raise ValueError("Unexpected dyadic wavelet scale")
        ordinates.append(wv[:, :, 0])
    a, b, c, d = ordinates
    if not np.allclose(a, c, rtol=.002) or not np.allclose(b, d, rtol=.002):
        raise ValueError("Recheck edition correspondence")
    # SMAC Haar MODWT convention. Within-trace normalization cancels the
    # unknown ordinate factor. No absolute level is treated as measured ADEV.
    short = (.1 <= tau) & (tau <= 1.)
    relative = np.sqrt(c)
    relative /= np.exp(np.mean(np.log(relative[:, short] * np.sqrt(tau[short])), axis=1))[:, None]
    ratio = (c[0] / d[0])
    return tau, relative, dict(
        input="Bakalli et al., Fig. 1, 2023, X only. Wavelet scale = twice the Allan averaging interval.",
        plotted_first_stroke_over_example=[float(ratio.min()), float(ratio.max())],
        first_stroke_label="PDF order only. No replicate ID is printed.",
        assumed_xyz=True, normalizing_times_s=tau[short].tolist(),
    )


def screening(sensor: str) -> dict:
    """Test a scale-free slow response on each left-out trace of the later Fig. 1.

    Normalize each replicate on its own white region before splitting. This
    tests conditional shape only. The partial records in the later scales
    are retained separately and cannot determine the fit or the selection.
    """
    tau, z, audit = replicated(sensor)
    fit = (tau >= 1.) & (tau <= 43200 / 10)
    tail = tau > 43200 / 10
    if z.shape != (8, 23) or fit.sum() != 12 or tail.sum() != 3:
        raise ValueError("Review the scale split")
    scores = {}
    for code in ("W", "F", "R", "FR"):
        def estimate(values):
            return solve(tau, np.ones_like(values) / tau, values, fit, code)

        result = estimate(z)
        hold = [estimate(np.delete(z, i, axis=0)) for i in range(len(z))]
        errors = np.log10(np.stack([r["prediction"][0] for r in hold]) / z)

        def score(mask):
            return float(np.sqrt(np.mean(errors[:, mask]**2)))

        scores[code] = dict(
            relative_amplitudes=result["amplitudes"],
            fitted_relative_deviation=result["prediction"][0].tolist(),
            omitted_trace_amplitudes=[r["amplitudes"] for r in hold],
            held_out_rms=score(fit), sparse_tail_rms=score(tail),
            per_trace_rms=np.sqrt(np.mean(errors[:, fit]**2, axis=1)).tolist(),
        )
    # There is no evidence of sustained growth across the replicates.
    # Prefer one stationary term unless an extra walk materially improves
    # held-out RMS on the T/10 grid. A changed result requires a fresh review.
    f = scores["F"]["held_out_rms"]
    if f >= min(scores[c]["held_out_rms"] for c in ("W", "R")) or scores["FR"]["held_out_rms"] < .8 * f:
        raise ValueError("Revisit the wavelet shape choice")
    return dict(
        **audit, source_sha256=LATE, tau_s=tau.tolist(), relative_deviation=z.tolist(),
        train_s=tau[fit].tolist(), sparse_s=tau[tail].tolist(), models=scores, model="F",
        units="Normalize to N=1. F/N in 1/√s, R/N in 1/s. RMS in log10 deviation.",
    )


if __name__ == "__main__":
    import sys

    output = extract(Path(sys.argv[1]))
    FILE.write_text(json.dumps(output, ensure_ascii=False, allow_nan=False, indent=2) + "\n")
