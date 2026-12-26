"""Extract signed mean bias paths from reviewed ADI figures. Run with python -m research.evidence.bias_trace."""

import json
from pathlib import Path

from .trace import ROOT, trace

# Page, figure, frame, mean stroke, ordinate limit, unit, suffix or sweep.
GYRO_165 = [(11, 10, 289, 294, 0.5, "°/s", 1), (11, 11, 314, 313, 1, "°/s", 2), (11, 12, 337, 342, 0.5, "°/s", 3)]
SOURCES = {
    "ADIS16470 Rev C": [(10, 9, 93, 114, 1, "°/s", None), (10, 12, 225, 246, 5, "mg", None)],
    "ADIS16475 Rev D": [
        (11, 15, 48, 69, 0.5, "°/s", 1),
        (11, 16, 79, 100, 0.5, "°/s", 2),
        (11, 17, 109, 130, 0.5, "°/s", 3),
    ],
    "ADIS16477 Rev E": [
        (12, 15, 147, 271, 0.5, "°/s", 1),
        (12, 16, 285, 409, 0.5, "°/s", 2),
        (12, 17, 422, 546, 0.5, "°/s", 3),
    ],
    "ADIS16500 Rev A": [
        (11, 8, 110, 115, 0.5, "°/s", None),
        (13, 16, 94, 113, 40, "mm/s²", "Cold to hot"),
        (13, 17, 116, 135, 40, "mm/s²", "Hot to cold"),
    ],
    "ADIS16501 Rev B": [(11, 8, 259, 258, 1, "°/s", None), (13, 16, 227, 270, 40, "mm/s²", None)],
    "ADIS16505 Rev C": [*GYRO_165, (14, 24, (110, 102), 111, 40, "mm/s²", None)],
    "ADIS16507 Rev A": [
        *GYRO_165,
        (14, 24, 93, 112, 40, "mm/s²", "Cold to hot"),
        (14, 25, 115, 134, 40, "mm/s²", "Hot to cold"),
    ],
}


def recover():
    editions = json.loads((ROOT / "examples/imu_profiles/archive_checks.json").read_text())
    records = []
    for title, entries in SOURCES.items():
        family = title.split()[0]
        url, doc = next((k, v) for k, v in editions.items() if v["edition"] == title)
        for page, fig, frame, stroke, limit, unit, kind in entries:
            bounds = [-60, 100, -limit, limit]
            temperature = "Ambient" if family.startswith("ADIS164") else "Temperature"
            if family == "ADIS16470":
                # The right frame edge is unlabeled. Use the -10 and +70 ticks.
                left, last, right = (76.02, 243.72, 256.02) if fig == 9 else (354.6, 522.18, 534.48)
                bounds[:2] = [-10, -10 + 80 * (right - left) / (last - left)]
                temperature = "Case"
            ####
            row = trace(doc["sha256"], url, page, fig, frame, {"Mean": [stroke]}, bounds)
            row.update(
                edition=title,
                device=family + (f"-{kind}" if isinstance(kind, int) else ""),
                temperature=temperature,
                channel="Gyroscope" if unit == "°/s" else "Accelerometer",
                x_unit="°C",
                unit=unit,
                sweep=kind if isinstance(kind, str) else None,
            )
            records.append(row)
        ####
    ####
    return records
####




if __name__ == "__main__":
    (Path(__file__).parent / "data/bias_traces.json").write_text(
        json.dumps(recover(), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )
####
