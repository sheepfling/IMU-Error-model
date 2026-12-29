"""Replay source-based checks offline. Keep all approved and proposed readings untouched."""

import argparse
from collections.abc import Iterator
import json
from pathlib import Path

from research import captures
from research.allan.capture import (
    additional_figures as figures,
    bmi085,
    bmi085_guides,
    cells,
    component_studies,
    digitize,
    figure_paths,
    independent,
    pulse,
    pulse_visibility,
    related,
    replication,
    simulation_sources,
    supplement,
    tabulated,
)
from research.allan.models import endpoint
from research.allan.validation import check_conditions
from research.evidence import ipnt
from research.lidar import xsens_curves
from research.recovery import CACHE, verified_path


def readings(cache: Path, oxford: Path | None) -> Iterator[tuple[Path, object]]:
    """Pair each replayable observation file with a fresh extraction in its original units and axes."""
    pdfs = cache / CACHE["pdf"]
    images = cache / CACHE["png"]
    yield tabulated.PATH, tabulated.extract(cache)
    yield simulation_sources.PATH, simulation_sources.extract(cache).model_dump(mode="json")
    yield related.DATA, related.extract(cache)
    yield bmi085.FILE, bmi085.extract(pdfs)
    chip, board = component_studies.extract(cache)
    yield component_studies.COORDS, chip
    yield component_studies.HUANG_PATH, board
    yield replication.SOURCE, replication.extract(cache)
    yield figures.PHONE, figures.phone(verified_path(cache / "kos.pdf", figures.KOS))
    yield captures.DATA / "supplement.json", supplement.extract(cache)
    yield captures.DATA / "pulse_points.json", pulse.joint_samples(images)
    yield captures.DATA / "pulse_axes.json", pulse.independent(images)
    yield pulse_visibility.DATA, pulse_visibility.extract(images).model_dump(mode="json")
    yield endpoint.EXTRA, endpoint.extract(images)
    if oxford is not None:
        yield figures.OXFORD, figures.oxford(oxford)
        yield bmi085_guides.GUIDES, bmi085_guides.extract(oxford)
    ####
####


def verify(cache: Path, oxford: Path | None = None) -> None:
    """Check the saved transcription against the available source geometry, before normalization or fitting."""
    cached = cache / CACHE["part"] / f"{figures.BUCHANAN}.part"
    if oxford is None and cached.is_file():
        oxford = cached
    ####
    pdfs = cache / CACHE["pdf"]
    check_conditions.verify([pdfs])
    register = json.loads(cells.FILE.read_bytes())
    cells.verify(register, [pdfs])
    literal_count = len(cells.web_locations(register, [cache / CACHE["html"]]))
    print(literal_count, "archived HTML numbers checked")
    cells.author_file(register, verified_path(cache / "M3DGR.txt", register["sources"]["M3DGR"]["sha256"]))
    ipnt.verify(verified_path(cache / "yu.pdf", ipnt.IPNT_SHA))
    print(independent.replay([pdfs, cache / CACHE["txt"]]), "independent study sources checked")
    panels = digitize.extract(pdfs)
    if panels != figure_paths.load_paths():
        raise ValueError("Analog Devices figure paths changed. Inspect the output from digitize --paths.")
    ####
    print(len(panels), "Analog Devices panels checked against original strokes")
    guides = json.loads(json.dumps(xsens_curves.extract(cache / CACHE["png"]), allow_nan=False))
    if guides != json.loads(xsens_curves.FILES.read_bytes()):
        raise ValueError("Xsens figure guides changed")
    ####
    for target, raw in readings(cache, oxford):
        if json.loads(captures.encode(target.stem, raw)) != json.loads(target.read_bytes()):
            raise ValueError(f"New extraction differs from {target.name}. Review the source and extraction recipe.")
        ####
        print("Matched", target.name)
    ####
    if oxford is None:
        print("Skipped Oxford traces and guides. Use python -m research.recovery --prefixes --fetch to check them.")
    ####
    print(
        "Verification covers reproducible extractions. Units, grade assignments and hand readings still need editorial review."
    )
####


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache", type=Path, default=Path("artifacts"), help="cache root populated by python -m research.recovery"
    )
    parser.add_argument(
        "--oxford", type=Path, help="optional Buchanan thesis file, checked only through the recorded prefix"
    )
    args = parser.parse_args()
    try:
        verify(args.cache, args.oxford)
    except ImportError as exc:
        parser.error(f"{exc}. Replay requires PyMuPDF and Pillow.")
    except (OSError, KeyError) as exc:
        parser.error(f"{exc}. Check the source cache with python -m research.recovery")
    except ValueError as exc:
        parser.error(str(exc))
    ####
####
