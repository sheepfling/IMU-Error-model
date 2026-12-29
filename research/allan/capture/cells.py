"""Verify selected profile inputs against individual source cells and conversions.

Rebuild without PDFs using the frozen register. To check original documents,
supply one or more local directories containing the indicated source bytes.
Each PDF record stores the original numeric span and its rectangle in PDF points.
Conditions, grade mapping, units and exponents were reviewed separately.
"""

import argparse
from collections import Counter
from collections.abc import Iterator
from hashlib import sha256
import json
from pathlib import Path
import re

import numpy as np
from pydantic import Field

from imu_catalog import catalog
from imu_catalog.qualification import figure_comparison, profile_scope
from research.records import ROOT, Record
from research.units import AXES, SI, xyz

FILE = ROOT.parent / "packages/imu-catalog/src/imu_catalog/qualification/source_cells.json"


def numbers(page):
    """Extract printed numbers, without attaching a superscript from a different span."""
    for block in page.get_text("rawdict", flags=0)["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                glyphs = span["chars"]
                string = "".join(g["c"] for g in glyphs)
                for match in re.finditer(r"\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", string):
                    boxes = [g["bbox"] for g in glyphs[match.start() : match.end()]]
                    yield [
                        match.group(),
                        page.number + 1,
                        round(min(b[0] for b in boxes), 2),
                        round(min(b[1] for b in boxes), 2),
                        round(max(b[2] for b in boxes), 2),
                        round(max(b[3] for b in boxes), 2),
                    ]


# SI multiplier by printed quantity. One-hour walk coefficients use 60 √s.
# Stability is kept in rate units, never converted into a new stochastic process.
def records(register):
    """Key by exact hardware and selection. The register is independent of the model coefficients."""
    result = {}
    for row in register["rows"]:
        for device in row["devices"]:
            for profile in row["profiles"]:
                key = (device, profile)
                if key in result:
                    raise ValueError(f"Duplicate table assignment for {key}")
                result[key] = row
    return result


class WebLocation(Record):
    """One number in the pinned HTML. The byte offset is zero-based, tables and rows are one-based."""

    location: str = Field(min_length=1)
    offset: int = Field(ge=0, strict=True)
    unit: str = Field(min_length=1)


def web_locations(register: dict, directories: list[Path] | None = None) -> dict[tuple[str, str], WebLocation]:
    """Index HTML locations by (source digest, field), optionally replaying every literal against the archive."""
    pages = {}
    if directories is not None:
        for directory in directories:
            for path in directory.glob("*.html"):
                pages[sha256(path.read_bytes()).hexdigest()] = path
    found = {}
    for row in register["rows"]:
        doc = register["sources"][row["source"]]
        if doc["access"] != "Product table":
            continue
        digest = doc["sha256"]
        locations = doc.get("web", {})
        if locations.keys() != SI.keys() & row.keys():
            raise ValueError(f"Incomplete HTML locators for {doc['title']}")
        if directories is not None and digest not in pages:
            raise ValueError(f"Missing pinned HTML for {doc['title']} ({digest})")
        data = pages[digest].read_bytes() if directories is not None else None
        for field, detail in locations.items():
            locator = WebLocation.model_validate(detail)
            if (digest, field) in found and found[digest, field] != locator:
                raise ValueError(f"Ambiguous HTML location for {field} in {doc['title']}")
            found[digest, field] = locator
            if data is not None:
                _, (token,) = row[field]
                start = locator.offset
                end = start + len(token)
                if (data[start:end] != token.encode("ascii") or
                        data[start - 1:start] not in (b">", b" ", b"\\n") or
                        data[end:end + 1] not in (b"<", b" ", b"\\n")):
                    raise ValueError(f"Changed {field} at {locator.location} in {doc['title']}")
    return found


def verify(register, directories):
    """Verify each PDF number by digest, page and text or outline coordinates. No OCR or network."""
    import pymupdf
    from research.allan.capture.component_studies import HUANG, huang_cell

    paths = {sha256(p.read_bytes()).hexdigest(): p for root in directories for p in root.glob("*.pdf")}
    numbers_found = set()
    for key, doc in register["sources"].items():
        if doc["access"] not in ("PDF", "PDF outlines"):
            continue
        path = paths.get(doc["sha256"])
        if not path:
            raise ValueError(f"Missing {doc['title']} ({doc['sha256']})")
        with pymupdf.open(path) as source:
            checked_pages = {}
            for row in register["rows"]:
                if row["source"] != key:
                    continue
                for field in SI.keys() & row.keys():
                    for cell in row[field][1:]:
                        literal, page, *box = cell
                        if doc["access"] == "PDF outlines":
                            if doc["sha256"] != HUANG["sha256"] or page != HUANG["page"]:
                                raise ValueError(f"Unrecognized outline table in {doc['title']}")
                            if page not in checked_pages:
                                checked_pages[page] = source[page - 1].get_drawings()
                            if huang_cell(checked_pages[page], box) != literal:
                                raise ValueError(f"Changed {field} {cell} on {doc['title']}")
                            numbers_found.add((key, *cell))
                            continue
                        if page not in checked_pages:
                            checked_pages[page] = list(numbers(source[page - 1]))
                        if not any(
                            entry[0] == literal
                            and len(box) == 4
                            and max(abs(v - w) for v, w in zip(entry[2:], box, strict=True)) <= 0.1
                            for entry in checked_pages[page]
                        ):
                            raise ValueError(f"Missing {field} {cell} on {doc['title']}")
                        numbers_found.add((key, *cell))
    print(len(numbers_found), "distinct PDF numbers from", len({v[0] for v in numbers_found}), "editions")


def author_file(register, path):
    """Check XYZ data only, preserving the distinction from the average-axis rows."""
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != register["sources"]["M3DGR"]["sha256"]:
        raise ValueError("Wrong edition of M3DGR calibration")
    lines = raw.decode().splitlines()
    count = 0
    for row in register["rows"]:
        if row["source"] != "M3DGR":
            continue
        for field in ("gyro_density", "accel_density", "gyro_k", "accel_k"):
            key = ("gyr" if field.startswith("gyro") else "acc") + ("_w" if field.endswith("_k") else "_n")
            for axis, (token, number) in zip("xyz", row[field][1:], strict=True):
                label = lines[number - (3 if key.endswith("_w") else 2)].strip()
                if label != axis + "-axis:" or lines[number - 1].split() != [key + ":", token]:
                    raise ValueError(f"Check M3DGR line {number}")
                count += 1
    print(count, "XYZ calibration numbers checked against the named commit")


def convert(field, row):
    unit, *cells = row[field]
    labels = AXES.get(len(cells), ())
    values = [(label, cell[0]) for label, cell in zip(labels, cells, strict=True)]
    return np.array(xyz(field, unit, values, variance_period_s=row.get("sample_period_s")))


def checks(register: dict) -> Iterator[dict]:
    rows = records(register)
    seen = set()
    for entry in catalog.offerings():
        device, profile = entry.device, entry.profile
        seed = 117 if entry.requires_seed else None
        use = profile_scope(device, profile, seed=seed)
        cfg = catalog[device].resolve(profile, seed=seed).config
        proxy = use.noise_input == "component_proxy"
        no_source = use.noise_input in ("zero", "assumption", "scenario_proxy")
        origin = device
        if proxy:
            (origin,) = (rel.target for rel in catalog[device].identity.relationships if rel.kind == "uses_estimate")
        key = (origin, "nominal" if proxy else profile)
        row = rows.get(key)
        if (row is None) != no_source:
            raise ValueError(f"Unreviewed or unexpected assignment {key}")
        if row:
            seen.add(key)
            if "sample_period_s" in row and row["sample_period_s"] != use.sample_period_s:
                raise ValueError(f"Study variance uses a different sample period for {key}")
        doc = register["sources"][row["source"]] if row else {}
        evidence = use.source_inputs
        if row and (
            not evidence
            or evidence.source_device != origin
            or evidence.component_proxy != proxy
            or evidence.url != doc["url"]
        ):
            raise ValueError(f"Evidence missing or borrowed from the wrong device for {key}")
        if not row and evidence:
            raise ValueError(f"Undocumented inputs incorrectly attributed for {key}")
        for sensor, ch, model, walk in (
            ("gyro", use.gyro, cfg.gyroscope, "arw"),
            ("accel", use.accel, cfg.accelerometer, "vrw"),
        ):
            field = walk if use.noise_input == "walk" else sensor + "_density"
            values = [("White input", field, ch.density_si)]
            if np.any(model.bias_random_walk_density):
                values.append(("Bias diffusion", sensor + "_k", model.bias_random_walk_density))
            if ch.stability:
                # Preserve the original scalar or axis assignment, even in noise-only cases.
                field = sensor + "_stability"
                values.append(("Reported stability", field, np.array(ch.stability.xyz) * SI[field][ch.stability.unit]))
            elif row and not proxy and sensor + "_stability" in row:
                raise ValueError(f"Missing reported stability for {device} {sensor}")
            for quantity, field, value in values:
                if row:
                    source = convert(field, row)
                    cells = [cell for cell in evidence.cells if cell.field == field]
                    if [cell.printed for cell in cells] != [cell[0] for cell in row[field][1:]]:
                        raise ValueError(f"Different readings in the exported source cells for {key}")
                    np.testing.assert_allclose(value, source, rtol=1e-7, atol=0, err_msg=f"{key} {field}")
                else:
                    source = None
                yield dict(
                    device=device,
                    profile=profile,
                    sensor=sensor,
                    quantity=quantity,
                    source_device=origin if row else None,
                    proxy=proxy,
                    draw_seed=seed,
                    status=doc.get("access", "No external coefficient"),
                    input_type=field if row else None,
                    interpreted_unit=row[field][0] if row else None,
                    variance_period_s=row.get("sample_period_s") if row else None,
                    si_unit=(
                        ("rad/s" if sensor == "gyro" else "m/s²")
                        + {"White input": "/√Hz", "Bias diffusion": "/√s", "Reported stability": ""}[quantity]
                    ),
                    printed_and_locations=row[field][1:] if row else None,
                    source_xyz_si=source.tolist() if source is not None else None,
                    catalog_xyz_si=np.broadcast_to(value, 3).tolist(),
                    source_condition=row["condition"] if row else None,
                    scope=use.restriction,
                    title=doc.get("title"),
                    url=doc.get("url"),
                    sha256=doc.get("sha256"),
                )
    if rows.keys() != seen:
        raise ValueError(f"Unassigned rows {rows.keys() - seen}")


def minimum_checks() -> Iterator[dict]:
    """Compare the same observable only when the source explicitly defines it.

    A finite grid cannot identify the true minimum. Preserve the individual
    printed data points and compare both models at those exact coordinates.
    """
    for item in catalog.offerings():
        seed = 117 if item.requires_seed else None
        use = profile_scope(item.device, item.profile, seed=seed)
        for sensor, ch in (("gyro", use.gyro), ("accel", use.accel)):
            crossing = ch.white_below_minimum_s()
            if crossing is None:
                continue
            study = figure_comparison(item.device, item.profile, sensor=sensor)
            if not study or set(study.axes) != set("XYZ") or not ch.stability:
                raise ValueError(f"Check minimum evidence for {item.device}")
            for i, letter in enumerate("XYZ"):
                curve = study.axes[letter]
                j = int(np.argmin(curve.observed_si))
                yield dict(
                    device=item.device,
                    profile=item.profile,
                    sensor=sensor,
                    axis=letter,
                    typical_minimum=ch.stability.xyz[i],
                    unit=ch.stability.unit,
                    table=ch.stability.source,
                    white_crossing_s=crossing[i],
                    figure=study.title,
                    figure_url=study.url,
                    source_sha256=study.source_sha256,
                    shared_devices=study.shared_devices,
                    conditions=study.condition,
                    time_of_lowest_reading_s=curve.tau_s[j],
                    lowest_reading=curve.observed_si[j] / SI[sensor + "_stability"][ch.stability.unit],
                    at_trace_boundary=j in (0, len(curve.tau_s) - 1),
                    model_at_same_time=curve.predicted_si[j] / SI[sensor + "_stability"][ch.stability.unit],
                    scope="Typical statistic and discrete figure readings only. No elapsed duration inferred.",
                )


def main():
    from research.allan.horizons import OUT, write

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, nargs="+")
    parser.add_argument("--html", type=Path, nargs="+", help="directories of digest-matched archived HTML pages")
    parser.add_argument("--m3dgr", type=Path)
    args = parser.parse_args()
    register = json.loads(FILE.read_bytes())
    data = list(checks(register))
    if args.sources:
        verify(register, args.sources)
    if args.html:
        print(len(web_locations(register, args.html)), "archived HTML numbers verified")
    if args.m3dgr:
        author_file(register, args.m3dgr)
    OUT.mkdir(exist_ok=True, parents=True)
    write(data, OUT / "source_checks.csv")
    write(list(minimum_checks()), OUT / "gyro_minima.csv")
    for field in ("White input", "Bias diffusion", "Reported stability"):
        print(field, Counter(r["status"] for r in data if r["quantity"] == field and r["sensor"] == "gyro"))
    print(len(data), "source and scope rows")


if __name__ == "__main__":
    main()
