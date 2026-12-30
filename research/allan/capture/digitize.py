"""Re-extract original Analog Devices strokes at the reviewed PDF panel coordinates."""

import argparse
from importlib import import_module
from pathlib import Path
import json
from typing import Any

from research.allan.capture.figure_paths import FigurePath, PATHS, path_bytes, load_paths
from research.records import destination, diagnostic_bytes, proposal
from research.recovery import verified_path


def read_panel(panel: FigurePath, drawings: list[dict[str, Any]]) -> FigurePath:
    """Reuse the reviewed calibration and axis convention. Read the frame and every stroke independently."""
    corner = panel.frame_pt
    # Select the printed frame by its upper left corner. PDF coordinates increase downwards.
    (box,) = [
        d["rect"]
        for d in drawings
        if abs(d["rect"].x0 - corner[0]) < 3
        and abs(d["rect"].y0 - corner[1]) < 3
        and 168 < d["rect"].width < 185
        and 135 < d["rect"].height < 150
    ]
    strokes = {}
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
        if set(panel.strokes) == {"unspecified"}:
            if max(color) > 0:
                continue
            ####
            axis = "unspecified"
        else:
            if max(color) == min(color):
                continue
            ####
            axis = "XYZ"[color.index(max(color))]
        ####
        segments = []
        for kind, *values in stroke["items"]:
            vertices = values[0] if kind == "qu" else values
            segments.append((kind, *(tuple(point) for point in vertices)))
        ####
        strokes.setdefault(axis, []).append(segments)
    ####

    metadata = panel.model_dump(exclude={"frame_pt", "strokes"})
    return FigurePath(**metadata, frame_pt=tuple(box), strokes=strokes)
####


def extract(cache: Path) -> list[FigurePath]:
    """Replay each paper by full digest, in the same order as the accepted panels."""
    pymupdf = import_module("pymupdf")
    result = []
    for panel in load_paths():
        path = verified_path(cache / f"{panel.sha256}.pdf", panel.sha256)
        with pymupdf.open(path) as pdf:
            result.append(read_panel(panel, pdf[panel.page - 1].get_drawings()))
        ####
    ####
    return result
####


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--edges", action="store_true", help="Record visible ends without changing the historical fit grid"
    )
    parser.add_argument("--paths", action="store_true", help="Save fresh paths for comparison with reviewed evidence")
    args = parser.parse_args()
    paths = extract(Path("artifacts/source-pdfs"))
    if args.paths:
        target = proposal(PATHS.name)
        target.write_bytes(path_bytes(paths))
        if json.loads(target.read_bytes()) != json.loads(PATHS.read_bytes()):
            raise ValueError("Source strokes changed. Inspect the proposal before replacing the reviewed capture.")
        ####
    else:
        if paths != load_paths():
            raise ValueError("Source strokes changed. Review the proposal from --paths before generating any grids.")
        ####
        target = destination("allan.adis_edges" if args.edges else "allan.points")
        values = [panel.grids()[int(args.edges)] for panel in paths]
        target.write_bytes(diagnostic_bytes(values))
    ####
    print(target)
####
