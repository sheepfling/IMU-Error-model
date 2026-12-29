"""Replay published calibration files and HG1700 image coordinates without fetching sources.

The reviewed samples work offline. Full source replay needs the original files
from research.recovery. Neither path runs code from a source repository.
"""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from io import BytesIO
from math import exp, log
from pathlib import Path

import numpy as np

from research import captures
from research.recovery import local_files

STREAMS = ("adis", "alphasense", "cpt7", "livox")
FILES = ("boxi", "boxi_sources", "nassar", "stellar")
# Log-spaced row numbers, before looking at the ordinates. Include both endpoints.
ROWS = tuple(sorted({round(10 ** (i / 20)) for i in range(80)} | {9999}))
EVENT_TIMES = tuple(range(100, 1000))


def observations(name: str) -> list[dict]:
    """Read native panels and require their routing fields to match the capture index."""
    return captures.read(captures.DATA / f"{name}.json")
####




def _moments(x: np.ndarray, y: np.ndarray) -> list[float]:
    """Centered log-line sufficient statistics, in order x mean, y mean, xx sum, xy sum."""
    u, v = np.log(x), np.log(y)
    return [
        float(u.mean()),
        float(v.mean()),
        float((u - u.mean()) @ (u - u.mean())),
        float((u - u.mean()) @ (v - v.mean())),
    ]
####




def support_chains(tau: np.ndarray, deviation: np.ndarray) -> tuple[list[int], list[int]]:
    """Indices of the original readings on the lower and upper edges of (τ², τ σ²), respectively.

    A white-plus-diffusion prediction is a line in these coordinates.
    Any fixed multiplicative test against it needs just the two convex
    chains. Verify that they enclose every row before retaining vertices.
    Do not use these selected points for fitting or estimating residual RMS.
    """
    x, y = tau**2, tau * deviation**2
    if (
        len(x) < 2
        or tau[0] <= 0
        or not np.all(np.diff(x) > 0)
        or not np.all(np.isfinite(y) & (deviation > 0) & (y > 0))
    ):
        raise ValueError("Expected increasing positive times and finite squared readings")
    ####
    chains = []
    coords = list(zip(x.tolist(), y.tolist(), strict=True))
    for sign in (1, -1):
        chain: list[int] = []
        for i, (c, v) in enumerate(coords):
            while len(chain) >= 2:
                a, u = coords[chain[-2]]
                b, w = coords[chain[-1]]
                if sign * ((b - a) * (v - u) - (w - u) * (c - a)) > 0:
                    break
                ####
                chain.pop()
            ####
            chain.append(i)
        ####
        edge = np.interp(x, x[chain], y[chain])
        if np.any(sign * (edge - y) > 1e-12 * y):
            raise ValueError("A source row lies outside the retained support")
        ####
        chains.append(chain)
    ####
    return chains[0], chains[1]
####




def sample(data: bytes) -> dict[tuple[str, str], dict]:
    """Map (channel, axis) to actual Allan readings and statistics for the two published regressions."""
    values = np.loadtxt(BytesIO(data))
    if values.shape != (9999, 7) or not np.isfinite(values).all() or np.any(values <= 0):
        raise ValueError("Expected 9,999 rows of positive deviations for six channels")
    ####
    tau = values[:, 0]
    if not np.array_equal(tau, np.arange(1, 10000) * 0.1):
        raise ValueError("Unexpected Boxi averaging grid")
    ####
    rows = np.array(ROWS) - 1
    result = {}
    for i, column in enumerate(values[:, 1:].T):
        key = ("accel" if i < 3 else "gyro", "XYZ"[i % 3])
        lower, upper = support_chains(tau, column)
        support = np.union1d(lower, upper)
        result[key] = dict(
            tau_s=tau[rows].tolist(),
            values=column[rows].tolist(),
            white_log_stats=_moments(tau[:99], column[:99]),
            drive_log_stats=_moments(tau, column),
            white_walk_rows=(support + 1).tolist(),
            white_walk_values=column[support].tolist(),
        )
        # A log-spaced preview aliases the ADIS ripple. Retain the same bins in the controls.
        result[key]["whole_seconds_100_to_999"] = column[np.array(EVENT_TIMES) * 10 - 1].tolist()
    ####
    return result
####




def intercept(stats: list[float], slope: float, seconds: float) -> float:
    """Reproduce the cited tool's bounded regression in log space without a nonlinear optimizer."""
    x, y, xx, xy = stats
    if xx <= 0 or not np.isfinite(stats).all():
        raise ValueError("Invalid log moments")
    ####
    m = max(slope, min(slope + 0.001, xy / xx))
    return exp(y + m * (log(seconds) - x))
####




def blue_pixels(image: np.ndarray, frame: list[int]) -> list[list[int]]:
    """Keep the top and bottom blue pixel at each column, including negative lags and values."""
    left, top, right, bottom = frame
    red, green, blue = image.astype(int).transpose(2, 0, 1)
    mask = (blue > 115) & (blue - red > 64) & (blue - green > 64)
    pixels = []
    for x in range(left, right + 1):
        y = top + np.flatnonzero(mask[top : bottom + 1, x])
        if y.size:
            pixels.append([x, int(y[0]), int(y[-1])])
        ####
    ####
    return pixels
####




def _image(pdf: Path, row: dict) -> list[list[int]]:
    """Re-read the embedded, unresampled image. PyMuPDF is optional outside source replay."""
    import pymupdf

    with pymupdf.open(pdf) as doc:
        xref = row["xref"]
        (bounds,) = doc[row["page"] - 1].get_image_rects(xref)
        raw = doc.extract_image(xref)["image"]
        if sha256(raw).hexdigest() != row["jpeg_sha256"] or not np.allclose(bounds, row["crop_pt"], atol=0.01, rtol=0):
            raise ValueError("Changed HG1700 panel")
        ####
        pix = pymupdf.Pixmap(raw)
        return blue_pixels(np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n), row["frame_px"])
    ####
####




def _check_crop(doc, page: int, bounds: list, *anchors: str) -> None:
    """Check short printed anchors against a one-based page and its stored rectangle in points."""
    content = "".join(doc[page - 1].get_text(clip=bounds).split())
    if any("".join(anchor.split()) not in content for anchor in anchors):
        raise ValueError(f"Check the study conditions on PDF page {page} at {bounds}")
    ####
####




def _context(records: dict, found: dict[str, Path]) -> None:
    """Bind the lag estimates, system metric and stream identities to their original PDF contexts."""
    import pymupdf

    by_sensor = {row["sensor"]: row for row in records["nassar"]}
    ordered = [by_sensor["accel"], by_sensor["gyro"]]
    for r in ordered:
        with pymupdf.open(found[r["sha256"]]) as doc:
            _check_crop(
                doc,
                r["processing_page"],
                r["processing_crop_pt"],
                "HG1700",
                f"{r['record_h']:g} hours of static data",
                "wavelet decomposition",
            )
            _check_crop(
                doc,
                r["estimate_page"],
                r["estimate_crop_pt"],
                "4/5, " + ", ".join(x["correlation_h_printed"] for x in ordered) + ", 7/4",
                "44%, " + ", ".join(x["approximate_error_printed"] for x in ordered) + ", 66%",
            )
        ####
    ####
    (study,) = records["stellar"]
    with pymupdf.open(found[study["sha256"]]) as doc:
        crops = study["crops_pt"]
        _check_crop(doc, 2, crops["2"], "HG9900", "QA2000")
        _check_crop(doc, 5, crops["5"], "gyroscopes were not used")
        _check_crop(
            doc,
            6,
            crops["6"],
            "two outdoor",
            f"{study['imu_rate_hz']} Hz from the IMU",
            f"{study['tracker_rate_hz']} Hz from the star tracker",
        )
        _check_crop(doc, 7, crops["7"], "one hour", "four different orientations", "fifteen minutes")
        _check_crop(doc, 8, crops["8"], study["figure"], " ".join(f"{v}m" for v in study["system_error_m"]))
    ####
    for r in records["boxi_sources"]:
        if "crops_pt" in r:
            with pymupdf.open(found[r["sha256"]]) as doc:
                crops = r["crops_pt"]
                if "stream_devices" in r:
                    _check_crop(
                        doc,
                        15,
                        crops["15"],
                        "HG4930, " + r["printed"],
                        "ADIS16475-2, 200 Hz",
                        "BMI085, 200 Hz",
                        "ICM40609, 200 Hz",
                        "Livox Mid360",
                    )
                else:
                    _check_crop(doc, 4, crops["4"], "ADIS16475-2", "BMI085", "ICM40609")
                    _check_crop(doc, 14, crops["14"], "static data", r["printed"], "Allan variances")
                ####
            ####
        ####
    ####
####




def replay(directories: list[Path]) -> int:
    """Check original file digests, resample CSVs, check literal YAML fields and retrace the source pixels."""
    records = {k: observations(k) for k in FILES}
    needed = {r["sha256"] for rows in records.values() for r in rows}
    found = local_files(directories, needed)
    if missing := needed - found.keys():
        raise ValueError(f"Missing source editions: {sorted(missing)}")
    ####
    _context(records, found)
    for row in records["nassar"]:
        if _image(found[row["sha256"]], row) != row["pixels"]:
            raise ValueError("Changed digitization of Figure 2.10")
        ####
    ####
    for stream in STREAMS:
        panels = [r for r in records["boxi"] if r["stream"] == stream]
        expected = sample(found[panels[0]["sha256"]].read_bytes())
        for panel in panels:
            for key, values in expected.pop((panel["sensor"], panel["axes"])).items():
                if key.endswith("_stats"):
                    np.testing.assert_allclose(values, panel[key], atol=1e-10, rtol=1e-12)
                elif values != panel[key]:
                    raise ValueError(f"Changed {key} for {stream}")
                ####
            ####
        ####
        if expected:
            raise ValueError(f"Missing axes for {stream}")
        ####
    ####
    for row in records["boxi_sources"]:
        if "comment" in row:
            record = json.loads(found[row["sha256"]].read_bytes())
            if (
                record["html_url"] != row["comment"]
                or record["updated_at"] != row["updated_at"]
                or sha256(record["body"].encode()).hexdigest() != row["body_sha256"]
                or row["printed"] not in record["body"]
            ):
                raise ValueError(f"Changed comment for {row['edition']}")
            ####
        ####
        if "software" in row and row["printed"] not in found[row["sha256"]].read_text():
            raise ValueError(f"Changed implementation for {row['edition']}")
        ####
        if row.get("software") == "calc" and any(
            line not in found[row["sha256"]].read_text() for line in row["count_rules"]
        ):
            raise ValueError("Changed overlap, final bin or adjacent-difference convention")
        ####
        if row.get("stream") or row.get("topic") == "coefficients":
            text = found[row["sha256"]].read_text()
            lines = (json.loads(text)["body"] if "comment" in row else text).splitlines()
            fields = {
                line.split(":")[0]: line.split(":", 1)[1].split("#")[0].strip().strip("\"'")
                for line in lines
                if ":" in line
            }
            if any(fields[key] != value for key, value in row["fields"].items()):
                raise ValueError(f"Changed calibration fields for {row['edition']}")
            ####
        ####
    ####
    return len(found)
####




if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path, nargs="+", help="Directories containing original files")
    print(f"Verified {replay(parser.parse_args().sources)} source files")
####
