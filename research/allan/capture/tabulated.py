"""Read the published coefficients separately from digitized figures or proposed models.

Numerical tokens and PDF boxes are retained together. Blank cells remain null.
Run with --sources to compare with the exact papers named by the source ledger.
"""
from __future__ import annotations

import argparse
from collections.abc import Iterator
from hashlib import sha256
import json
from pathlib import Path
import re

from examples.catalog.family_studies import HOU, YI
from research.allan.capture.replication import ADIS

PATH = (Path(__file__).parents[1] / "data/coefficients.json")
SOURCES = {
    "Hou": ("hou.pdf", HOU, "https://www.ucalgary.ca/engo_webdocs/NES/04.20201.HaiyingHou.pdf", "HG1700"),
    "Yi": ("osu.pdf", YI, "https://earthsciences.osu.edu/sites/earthsciences.osu.edu/files/report-484.pdf", "HG1700"),
    "Lethander": ("leth.pdf", ADIS["sha256"], ADIS["source"], "ADIS16470"),
}
AXES = tuple(s + a for s in ("accel_", "gyro_") for a in "XYZ")
FIELDS = ("Q", "N", "B", "K", "R")
METHODS = ("GMWM", "CGMWM", "CGMWM chi-square")


def table(document, name, page, crop, rows, columns, x, y, count, **notes):
    """Map cells to the printed left edges and baselines, in PDF points from top left."""
    words = [w for w in document[page-1].get_text("words")
             if crop[0] <= w[0] < crop[2] and crop[1] <= w[1] < crop[3]]
    data = {r: dict.fromkeys(columns) for r in rows}
    numbers = 0
    for i, word in enumerate(words):
        token = word[4]
        if token == name.split("-")[1] or not re.fullmatch(r"\d+\.\d+(?:±\d+\.\d+|%)?", token):
            continue
        col = min(range(len(x)), key=lambda j: abs(word[0]-x[j]))
        row = min(range(len(y)), key=lambda j: abs(word[1]-y[j]))
        if abs(word[0]-x[col]) > 1 or abs(word[1]-y[row]) > 1 or data[rows[row]][columns[col]]:
            raise ValueError(f"Recheck {name} at {word}")
        box = word[:4]
        item = {}
        if name == "Lethander-5":
            suffix = words[i+1:i+3]
            power = suffix[1][4]
            if suffix[0][4] != "×" or not re.fullmatch("10−[3-6]", power):
                raise ValueError("Expected printed exponent in Table 5")
            item["value"] = float(token+"e-"+power[-1])
            token += " × "+power
            box = [word[0], min(w[1] for w in [word,*suffix]), suffix[1][2], max(w[3] for w in [word,*suffix])]
        else:
            pieces = token.strip("%").split("±")
            item["value"] = float(pieces[0])
            if len(pieces) == 2:
                item["plus_minus"] = float(pieces[1])
        data[rows[row]][columns[col]] = dict(token=token, box_pt=[round(u, 4) for u in box], **item)
        numbers += 1
    if numbers != count:
        raise ValueError(f"Expected {count} printed cells in {name}, found {numbers}")
    return dict(source=name.split("-")[0], table=name.split("-")[1], pdf_page=page,
                crop_pt=crop, row_order=list(rows), column_order=list(columns), cells=data, **notes)


def extract(directory: Path) -> dict:
    import pymupdf

    sources = {}
    books = {}
    for key, (filename, digest, url, family) in SOURCES.items():
        data = (directory/filename).read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"Retrieve exact {key} source")
        sources[key] = dict(sha256=digest, url=url, family=family)
        books[key] = pymupdf.open(stream=data, filetype="pdf")
    hou, yi, adis = books["Hou"], books["Yi"], books["Lethander"]
    tables = {}
    def read(src, key, *args, **kwargs):
        tables[key] = table(src, key, *args, **kwargs)
    read(hou, "Hou-5.3", 129, [103, 95, 537, 342], [f"day{i}" for i in range(1,8)]+["STD"],
         "XYZ", [248,349,449], [166,187,208,230,251,273,295,316], 24,
         unit="arcsec", quantity="gyro Q", note="Seven daily estimates. No continuous seven-day trace.")
    read(hou, "Hou-5.4", 130, [95, 102, 546, 252], "XYZ", ["gyro_Q", "gyro_N", "accel_Q", "accel_K"],
         [158,240,373,453], [191,212,233], 12, unit=["arcsec", "°/√h", "m/h", "(m/s/h)/√h"],
         note="Two-hour record. Retain printed error estimates without interpreting them as standard deviations.")
    read(yi, "Yi-B.7", 170, [96, 65, 536, 315], AXES, FIELDS, [186,262,342,409,468],
         [216,232,248,264,280,296], 15, note="Allan estimates. Gyro N throughout. At long times the "
         "temperature-corrected record may include correlated errors or estimator variation.",
         accel_intervals_s={"Q_upper_xyz":[2,2,3],"N_lower_xyz":[2,2,3],"N_upper":20,
                            "B":[20,40],"K":[40,200]})
    read(yi, "Yi-B.12", 192, [98,377,531,624], AXES, FIELDS, [184,255,333,409,477],
         [528,543,559,575,590,606], 15, note="PSD fits. Red gyro Q entries are not adopted.",
         intervals_hz={"accel_N_xyz":[[.01,.6],[.02,.7],[.01,.7]],"gyro_N_upper":25})
    read(yi, "Yi-B.14", 197, [100,483,538,551], ["accel_AVAR", "accel_PSD", "gyro_AVAR", "gyro_PSD"],
         FIELDS, [234,296,359,421,487], [490,505,521,537], 10, note="Only HG1700 rows. Axis summaries.")
    read(yi, "Yi-B.15", 198, [94,254,537,291], ["accel", "gyro"], FIELDS, [277,374,472],
         [262,277], 4, note="HG1700 adopted model. Drops K, takes B from Allan analysis and averages N.")
    names = ["datasheet"] + [m+" "+s for m in METHODS for s in ("mean", "sd")]
    read(adis, "Lethander-5", 18, [76,484,540,724], [a+"_"+p for a in "XYZ" for p in "NBK"], names,
         [186,232,280,328,376,424,472], [584,599,613,628,642,657,671,686,700], 60,
         unit=dict(N="°/√s",B="°/s",K="°/s^(3/2)"), note="Gyro coefficients. 20 runs of one sensor.")
    read(adis, "Lethander-6", 19, [115,56,491,147], "XYZ", [METHODS[0],METHODS[2]], [240,356],
         [100,115,129], 6, unit="%", note="Reported percentages for per-run coefficients, not their averages.")
    return dict(
        schema_version=1, sources=sources, coordinates="PDF points from upper left. Pages start at one.",
        legend="Q endpoint error, N white coefficient, B instability, K bias walk, R ramp. Empty cells are null.",
        yi_units="SI. Multiply angular rate in rad/s or acceleration in m/s² by s for Q, √s for N, 1 for B, "
                 "1/√s for K and 1/s for R (p. 170, also equation 4.5).",
        scope="HG1700 study suffixes are unidentified. Keep estimates from each method and study separate.",
        tables=tables,
    )


def load() -> dict:
    """Return the original tables keyed by study and printed number with all unreported cells intact."""
    record = json.loads(PATH.read_bytes())
    for key, (_, digest, url, family) in SOURCES.items():
        if record["sources"][key] != dict(sha256=digest, url=url, family=family):
            raise ValueError(f"Source mismatch for {key}")
    if record["schema_version"] != 1:
        raise ValueError("Unrecognized coefficient register")
    # JSON object order is not part of the contract. Keep XYZ, QNBKR and
    # method columns intact even if a reader reserializes with sorted keys.
    for key, table in record["tables"].items():
        columns, rows = table["column_order"], table["row_order"]
        cells = table["cells"]
        if (set(rows) != set(cells) or len(rows) != len(cells) or len(set(columns)) != len(columns)
                or any(set(row) != set(columns) for row in cells.values())):
            raise ValueError(f"Corrupt table layout for {key}")
        table["cells"] = {r: {c: cells[r][c] for c in columns} for r in rows}
    return record["tables"]


def values(table: str, column: str) -> tuple[float | None, ...]:
    """One column in printed order. Missing cells stay absent."""
    return tuple(r[column]["value"] if r[column] else None for r in load()[table]["cells"].values())


def cell_rows() -> Iterator[dict]:
    """One row per printed cell, including blanks. Values and ± entries stay in the printed units."""
    for key, t in load().items():
        _, digest, url, family = SOURCES[t["source"]]
        for row, cells in t["cells"].items():
            for i, (col, reading) in enumerate(cells.items()):
                unit = t.get("unit")
                if t["source"] == "Yi":
                    rate = "m/s²" if row.startswith("accel") else "rad/s"
                    unit = {"Q": "m/s" if rate == "m/s²" else "rad", "N": rate+"⋅√s", "B": rate,
                            "K": "("+rate+")/√s", "R": "("+rate+")/s"}[col]
                elif isinstance(unit, dict):
                    unit = unit[row.split("_")[-1]]
                elif isinstance(unit, list):
                    unit = unit[i]
                original = reading or {}
                yield dict(
                    study_table=key, hardware=family, row=row, column=col,
                    reported=reading is not None, token=original.get("token"), value=original.get("value"),
                    printed_plus_minus=original.get("plus_minus"), unit=unit, cell_box_pt=original.get("box_pt"),
                    table_crop_pt=t["crop_pt"], pdf_page=t["pdf_page"],
                    url=url+"#page="+str(t["pdf_page"]), sha256=digest, note=t["note"],
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if args.write and not args.sources:
        parser.error("Use exact original sources to write the record")
    if args.sources:
        captured = extract(args.sources)
        if args.write:
            PATH.write_text(json.dumps(captured, ensure_ascii=False, indent=2, allow_nan=False)+"\n")
        elif captured != json.loads(PATH.read_bytes()):
            raise ValueError("Changed source cells or locations")
    for name, part in load().items():
        print(name, sum(c is not None for r in part["cells"].values() for c in r.values()), "cells")
