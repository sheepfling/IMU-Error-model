"""Trace external modeling assumptions separately from instrument characterizations.

Use --sources with arl.pdf and flare.pdf to re-read the printed tables. No
PDF is needed for the catalog, the case generator or the comparisons.
"""
from __future__ import annotations

import argparse
from collections.abc import Iterator
from hashlib import sha256
import json
from pathlib import Path

from imu_error_model import AxisConfig, catalog

PATH = (Path(__file__).parents[1] / "data/simulation_inputs.json")
BRODY = "Brody"
FLARE = "Sequeira"
DOCUMENTS = {
    BRODY: {
        "title": "Sources of Error in GPS-Denied Odometry",
        "edition": "Brody et al., ARL-TR-9798, September 2023",
        "url": "https://arl.devcom.army.mil/wp-content/uploads/sites/3/ARL-TR-9798.pdf",
        "sha256": "310e72823d6a7cf4233f7a4f948243464b6192365d3827c8f6cfa9e5d9220c17",
        "file": "arl.pdf",
        "role": "Exemplar models. The authors selected a common time constant based on a one-hour simulation. "
                "No measured autocorrelation or Allan figure. Use only the HG9900 timing hypothesis.",
        "identities": ["hg9900", "hg1930", "bmi088"],
    },
    FLARE: {
        "title": "Flight Tested Results & Performance Analysis of a Machine Learning Software-Enhanced Inertial Navigation System",
        "edition": "Sequeira et al., Flare Bright white paper 2023, updated PDF",
        "url": "https://www.flarebright.com/wp-content/uploads/2024/12/GPS-FreeCapabilityAssessment_UPDATED.pdf",
        "sha256": "a9bc00e95a1fe50a252b987d891e642e04d5b625a58d096d62a2a7900937c1f7",
        "file": "flare.pdf",
        "role": "Virtual IMUs. A constant bias is drawn per flight. ICM20948 settings use in-house tests. "
                "No primary stationary characterization. The HG1700 suffix and Pulse generation are unidentified. "
                "HG9900 entries with # are copied from HG1700. None of these rows sets a profile.",
        "identities": ["icm_20948", "hg1700", "sbg_pulse", "hg9900"],
    },
}


def extract(directory: Path) -> dict:
    """Read the source tokens, including punctuation that distinguishes borrowed inputs."""
    import pymupdf

    cells = []

    def append(book, page, table, crop, hardware, field, unit, word, component=None):
        token = word[4]
        value = float(token.strip("[]*,#"))
        origin = "simulation input"
        if book == FLARE:
            if token.endswith("#"):
                origin = "copied from HG1700"
            elif hardware == "ICM20948":
                origin = "in-house basis for simulation"
        if table is None:
            origin = "prior model cited in discussion"
        cells.append(dict(study=book, pdf_page=page, table=table, hardware=hardware,
                          field=field, component=component, unit=unit, token=token, value=value,
                          role=origin, box_pt=[round(v, 4) for v in word[:4]], crop_pt=crop))

    for study, entry in DOCUMENTS.items():
        source = (directory / entry["file"]).read_bytes()
        if sha256(source).hexdigest() != entry["sha256"]:
            raise ValueError(f"Check the edition of {study}")
        with pymupdf.open(stream=source, filetype="pdf") as doc:
            if study == BRODY:
                crop = [110, 530, 530, 665]
                words = doc[16].get_text("words", clip=crop)
                for key, top in [("Scorpion", 590), ("GNSS-INS-SIM", 607)]:
                    value, = (w for w in words if abs(w[1]-top) < 1 and w[4].isdigit())
                    append(study, 17, None, crop, "HG9900", key+" correlation time", "s", value)
                for table, ys, sensor, rate, density in [
                    (2, (171, 182, 194), "accel", "m/s²", "m/s^(3/2)"),
                    (3, (289, 301, 313), "gyro", "°/s", "°/√s"),
                ]:
                    crop = [145, min(ys)-3, 470, max(ys)+14]
                    words = doc[17].get_text("words", clip=crop)
                    for hardware, y in zip(("HG9900", "HG1930", "BMI088"), ys, strict=True):
                        row = sorted((w for w in words if abs(w[1]-y)<1), key=lambda w: w[0])
                        length = 7 if (sensor, hardware) == ("gyro", "HG1930") else 5
                        if len(row) != length or row[1][4] != hardware:
                            raise ValueError(f"Recheck table {table} {hardware}")
                        for i, (term, unit) in enumerate([("bias std", rate), ("correlation time", "s")]):
                            append(study, 18, table, crop, hardware, sensor+" "+term, unit, row[i+2])
                        # Keep vector order without inferring body-axis names from the brackets.
                        for j, word in enumerate(row[4:], 1):
                            append(study, 18, table, crop, hardware, sensor+" white", density, word,
                                   j if length == 7 else None)
            else:
                crop = [49, 366, 564, 452]
                words = doc[3].get_text("words", clip=crop)
                fields = [("gyro bias", "°/h"), ("ARW", "°/√h"), ("gyro bandwidth", "Hz"),
                          ("accel bias", "mG"), ("VRW", "m/s/√h"), ("accel bandwidth", "Hz"),
                          ("frequency", "Hz")]
                for hardware, y in [("ICM20948", 372), ("HG1700", 399), ("SBG Pulse-40", 426), ("HG9900", 439)]:
                    row = sorted((w for w in words if abs(w[1]-y) < 1), key=lambda w: w[0])
                    if " ".join(w[4] for w in row[:-8]) != hardware:
                        raise ValueError(f"Recheck the Flare Bright row for {hardware}")
                    for (term, unit), word in zip(fields, row[-7:], strict=True):
                        append(study, 4, 1, crop, hardware, term, unit, word)
    return dict(schema_version=1, sources=DOCUMENTS, cells=cells,
                coordinates="PDF points from upper left. Pages start at one. Row crops exclude headers.",
                scope="External simulation decisions. Keep distinct from manufacturer inputs and observed data.")


def rows() -> Iterator[dict]:
    """Yield the printed model inputs and cited alternatives with direct PDF references."""
    record = json.loads(PATH.read_bytes())
    if record["schema_version"] != 1 or record["sources"] != DOCUMENTS:
        raise ValueError("Unrecognized secondary study editions")
    for row in record["cells"]:
        source = DOCUMENTS[row["study"]]
        if float(row["token"].strip("[]*,#")) != row["value"]:
            raise ValueError("Printed token mismatch")
        yield dict(**row, url=source["url"]+"#page="+str(row["pdf_page"]), sha256=source["sha256"])


def hg9900_timing(device, profile) -> dict[str, AxisConfig]:
    """Hold the selected HG9900 amplitudes and sample grid fixed, changing only persistence."""
    from research.allan.models.run_scenarios import check_technology

    if device != "hg9900" or profile != catalog["hg9900"].resolve():
        raise ValueError("Timing comparison requires the reviewed nominal HG9900")
    check_technology("hg9900", profile.metadata.tags)
    times = {r["field"]: r["value"] for r in rows()
             if r["study"] == BRODY and r["hardware"] == "HG9900" and r["field"].endswith("correlation time")}
    target = times["GNSS-INS-SIM correlation time"]
    result = {}
    for name, channel in [("gyroscope", "gyro"), ("accelerometer", "accel")]:
        base = getattr(profile.config, name)
        if (base.bias_correlation_time != times["Scorpion correlation time"]
                or times[channel+" correlation time"] != target or target <= 0 or target == base.bias_correlation_time):
            raise ValueError("Recheck the HG9900 correlation times")
        result[name] = AxisConfig.model_validate(base.model_dump() | {"bias_correlation_time": target})
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if args.write and not args.sources:
        parser.error("Use exact publications to save inputs")
    if args.sources:
        captured = extract(args.sources)
        if args.write:
            PATH.write_text(json.dumps(captured, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")
        elif captured != json.loads(PATH.read_bytes()):
            raise ValueError("Study table or page positions changed")
    print(len(list(rows())), "model inputs or cited timings. No fitted hardware values.")
