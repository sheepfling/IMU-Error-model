"""Check the six fitted markers in Buchanan Fig. 2.5 separately from the measured response.

These plots show a 100 Hz accelerometer example. They cannot establish a
gyroscope model, another sample rate or the behavior of a LiDAR assembly.
"""

import argparse
from collections.abc import Iterator
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from imu_error_model import AxisConfig
from research.allan.capture.additional_figures import BUCHANAN, OXFORD, additional, decode, oxford, oxford_paths
from research.allan.models.growth import components

GUIDES = OXFORD.with_name("bmi085_guides.json")


def extract(path: Path) -> dict:
    """Read the author’s circles and stars, verifying axis color, guide and time alignment."""
    source = json.loads(OXFORD.read_bytes())
    if oxford(path) != source:
        raise ValueError("Recheck Oxford page and measured paths")
    _, plots = oxford_paths(path)
    markers = []
    for i, symbol in enumerate(("circle", "star")):
        guide = plots[151+i]["rect"].x0
        for j, axis in enumerate("XYZ"):
            index = 97 + 3*i+j
            marker = plots[index]
            line = plots[index-6]
            items = marker["items"]
            if (len(items) != (8, 10)[i] or marker["fill"] != plots[88+j]["color"]
                    or not all(s[0] == ("c", "l")[i] for s in items)
                    or line["color"] != plots[164+i]["color"]):
                raise ValueError("Unexpected axis, guide color or marker shape")
            markers.append(dict(
                axis=axis, symbol=symbol, path=index, rgb=list(marker["fill"]),
                starts_pt=[[round(v, 5) for v in s[1]] for s in items],
                guide_path=index-6, line_pt=[[round(v, 5) for v in p] for p in line["items"][0][1:]],
                vertical_path=151+i, vertical_x_pt=round(guide, 5),
            ))
    return dict(
        version=1, source_prefix_sha256=BUCHANAN, source_prefix_bytes=source["size_bytes"],
        complete_pdf=False, url=source["url"]+"#page=31", title=source["title"],
        panel_sha256=sha256(OXFORD.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        location="Page object 860. PDF points from upper left. Use x_grid_log10 and y_grid_log10 in bmi085_oxford.json.",
        reading="Mean of successive marker segment starting points. The bounding box of a five-point star is asymmetric.",
        interpretation="Circles at 1 s on the white guides and stars at 3 s on the rising guides. "
                       "These give effective N and K under the model convention. They are separate from the measured curves.",
        scope="Acceleration only, 100 Hz and three hours. Plot readings, no raw IMU record. "
              "No transfer to a catalog device or an assembly. The thesis also discusses using the worst axis.",
        markers=markers,
    )


def coefficients() -> Iterator[dict]:
    """Return six original source locations and the corresponding decoded guide intercepts."""
    book = json.loads(GUIDES.read_bytes())
    source = json.loads(OXFORD.read_bytes())
    if (book["version"] != 1 or book["source_prefix_sha256"] != BUCHANAN or book["complete_pdf"]
            or book["panel_sha256"] != sha256(OXFORD.read_bytes().replace(b"\r\n", b"\n")).hexdigest()):
        raise ValueError("Changed guide source")
    expected = {(a, s) for a in "XYZ" for s in ("circle", "star")}
    if len(book["markers"]) != 6 or {(m["axis"], m["symbol"]) for m in book["markers"]} != expected:
        raise ValueError("Expected two markers per axis")
    for mark in book["markers"]:
        axis = mark["axis"]
        white = mark["symbol"] == "circle"
        tau, slope = (1., -.5) if white else (3., .5)
        x, y = np.mean(mark["starts_pt"], axis=0)
        gx, gy = np.array(mark["line_pt"]).T
        line_time = decode(source["x_grid_log10"], gx)
        line_value = decode(source["y_grid_log10"], gy)
        t = float(decode(source["x_grid_log10"], x))
        coefficient = float(decode(source["y_grid_log10"], y))
        check_slope = float(np.diff(np.log10(line_value))[0]/np.diff(np.log10(line_time))[0])
        vertical_error = float(y-np.interp(x, gx, gy))
        if (abs(t-tau) > .001 or abs(x-mark["vertical_x_pt"]) > .01
                or abs(check_slope-slope) > .002 or abs(vertical_error) > .01
                or np.argmax(mark["rgb"]) != "XYZ".index(axis)):
            raise ValueError("Recheck the fitted guide intercept")
        yield dict(
            source_prefix_sha256=BUCHANAN, axis=axis, symbol=mark["symbol"], marker_path=mark["path"],
            center_x_pt=float(x), center_y_pt=float(y), decoded_time_s=t, caption_time_s=tau,
            guide_slope=check_slope, marker_minus_guide_pt=vertical_error, parameter="N" if white else "K",
            value=coefficient, unit="m/s²/√Hz" if white else "(m/s²)/√s",
        )


def comparison() -> Iterator[dict]:
    """Compare the six reported intercepts to the 93 retained vertices without refitting the traces."""
    coefs = list(coefficients())
    levels = {(p["axis"], p["parameter"]): p["value"] for p in coefs}
    noise = np.array([levels[(label, "N")] for label in "XYZ"])
    walk = np.array([levels[(label, "K")] for label in "XYZ"])
    cases = {
        "individual": (noise, walk),
        "largest": (np.repeat(noise.max(), 3), np.repeat(walk.max(), 3)),
    }
    study = additional()["bmi085"]
    for name, (n, q) in cases.items():
        cfg = AxisConfig(noise_covariance=np.diag(n**2).tolist(), bias_random_walk_density=tuple(q))
        for j, axis in enumerate("XYZ"):
            points = study["Oxford accel "+axis]["samples"]
            t, y = np.array(points["tau_s"]), np.array(points["values"])
            terms = components(cfg, t)
            white = np.sqrt(terms["W"][j])
            rising = np.sqrt(terms["R"][j])
            total = np.sqrt(sum(terms.values()))[j]
            for k, ix in enumerate(points["vertex_indices"]):
                yield dict(axis=axis, basis=name, path_vertex=ix, averaging_s=t[k], measured_path_m_s2=y[k],
                           white_m_s2=white[k], bias_walk_m_s2=rising[k], combined_m_s2=total[k],
                           modeled_over_reading=total[k]/y[k], log_error_decades=np.log10(total[k]/y[k]),
                           continuous_crossing_s=float(np.sqrt(3)*n[j]/q[j]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if args.write and not args.pdf:
        parser.error("Provide an Oxford source file")
    if args.pdf:
        result = extract(args.pdf)
        if args.write:
            GUIDES.write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False)+"\n", encoding="utf-8")
        elif result != json.loads(GUIDES.read_bytes()):
            raise ValueError("Guide markers differ from retained coordinates")
    print(len(list(coefficients())), "fitted markers,", len(list(comparison())), "response comparisons")
