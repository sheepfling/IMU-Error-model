"""Import research notes separately from runtime hardware and profile definitions."""

import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZipFile

from imu_error_model import catalog

HERE = Path(__file__).resolve().parent
SHARED = {
    "source_url": "url",
    "revision": "revision",
    "locator": "locator",
    "source_sha256": "sha256",
    "archive_url": "archive_url",
    "archive_replay_verified": "archive_replay_verified",
}
ALIASES = {
    "Pulse-20": "sbg_pulse_20",
    "Pulse-40 V1": "sbg_pulse_40",
    "Pulse-40 V2": "sbg_pulse_40_v2",
    "Pulse-80": "sbg_pulse_80",
    "Pulse-80 OEM": "sbg_pulse_80_oem",
    "GS510": "trimble_gs510",
    "GS520": "trimble_gs520",
    "EC520": "trimble_ec520",
}


def match(label: str) -> str | None:
    key = ALIASES.get(label, label)
    if label.startswith("Cat "):
        key = "cat_" + label[4:].replace("-", "")
    elif label.startswith("HG"):
        key = label.lower()
    return key if key in catalog else None


def normalize(raw: bytes) -> dict:
    data = json.loads(raw)
    data["input_sha256"] = hashlib.sha256(raw).hexdigest()
    sources = {}
    for src in data.pop("sources"):
        if src["id"] in sources:
            raise ValueError("Duplicate source")
        src.pop("search_reference", None)
        sources[src.pop("id")] = src
    devices = {}
    for row in data.pop("parameters"):
        label = row.pop("device")
        source = sources[row["source_id"]] if row["source_id"] else {"archive_replay_verified": False}
        for field, key in SHARED.items():
            if row.pop(field) != source.get(key):
                raise ValueError(f"Conflicting {field} for {label}")
        devices.setdefault(label, []).append(row)
    matches = {label: match(label) for label in devices}
    mapped = [v for v in matches.values() if v]
    if len(mapped) != len(set(mapped)):
        raise ValueError("Ambiguous hardware mapping")
    return dict(**data, sources=sources, matches=matches, devices=devices)


if __name__ == "__main__":
    with ZipFile(sys.argv[1]) as package:
        result = normalize(package.read("imu_research_evidence.json"))
    from research.records import diagnostic_bytes, proposal

    proposal("register.json").write_bytes(diagnostic_bytes(result))
