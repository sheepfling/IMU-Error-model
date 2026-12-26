"""Offline research storage, schema and exact reconstruction of source observations."""

import csv
from io import StringIO
import json
from pathlib import Path

import pytest

from research import captures
from imu_error_model.qualification import load_ledger
from research.allan.capture.figure_paths import Polyline, Segment, compact, expand, load_paths, path_bytes
from research.records import Manifest, decode, diagnostic_bytes, manifest
from research.tables import DeviceRows, csv_export, location, read_table, serialize


def test_manifest_accounts_for_every_data_file_and_ledger_input() -> None:
    registry = manifest()
    registry.check_files()
    assert {f"research/{d.path}" for d in registry.datasets.values() if d.ledger} == {
        name for name in load_ledger().inputs if name.startswith("research/")
    }
    layout = registry.model_dump()
    layout["datasets"]["shadow"] = next(iter(layout["datasets"].values()))
    with pytest.raises(ValueError, match="Duplicate dataset path"):
        Manifest.model_validate(layout)
    ####
    layout = registry.model_dump()
    layout["tables"].pop("horizons")
    with pytest.raises(ValueError, match="Missing layouts"):
        Manifest.model_validate(layout)
    ####
    with pytest.raises(ValueError, match="Duplicate JSON member"):
        decode('{"x":{"value":0,"value":null}}')
    ####
####


def test_capture_schema_preserves_native_observations(tmp_path: Path) -> None:
    for source in captures.DATA.glob("*.json"):
        record = captures.book(source)
        assert captures.encode(record.dataset, record.extract()) == source.read_bytes().replace(b"\r\n", b"\n")
    ####
    images = captures.book(captures.DATA / "clips.json")
    unassigned = [r for r in images.records if r.observation["devices"] == ["HG4930 (grade unspecified)"]]
    assert len(unassigned) == 2 and not any(r.devices for r in unassigned)
    assert {row.extent for row in captures.book(captures.DATA / "bmi085_oxford.json").records} == {"prefix"}
    sample = captures.book(captures.DATA / "pulse_points.json")
    modified = tmp_path / "pulse_points.json"
    altered = sample.records[0].model_copy(update={"unit": "incorrect"})
    modified.write_text(sample.model_copy(update={"records": (altered, *sample.records[1:])}).model_dump_json())
    with pytest.raises(ValueError, match="inconsistent observation index"):
        captures.book(modified)
    ####
####


@pytest.mark.parametrize("name", manifest().tables)
def test_grouped_records_are_lossless_and_readable_as_a_spreadsheet(name: str) -> None:
    rows = list(read_table(name))
    assert serialize(name, rows) == location(name).read_bytes().replace(b"\r\n", b"\n")
    assert len({str(r["device"]) for r in rows}) == len(location(name).read_bytes().splitlines())
    selected = "ADIS16470"
    assert [r for r in rows if r["device"] == selected] == list(read_table(name, device=selected))
    csv_rows = list(csv.DictReader(StringIO(csv_export(name).decode())))
    assert list(csv_rows[0]) == list(manifest().tables[name].columns)
    assert [(r["device"], r["profile"]) for r in rows] == [(r["device"], r["profile"]) for r in csv_rows]
####


def test_grouping_keeps_absence_explicit_and_never_combines_devices(tmp_path: Path) -> None:
    pair = list(read_table("horizons", device="ideal"))[:2]
    rows = [
        dict(r, device=device, profile=profile, correlation_s=None if r["sensor"] == "gyro" else 0.0)
        for device in ("a", "b")
        for profile in ("first", "second")
        for r in pair
    ]
    path = tmp_path / "horizons.jsonl"
    path.write_bytes(serialize("horizons", rows))
    first, second = [DeviceRows.model_validate_json(line) for line in path.read_bytes().splitlines()]
    assert (first.device, second.device) == ("a", "b")
    assert first.groups[0].profiles == ["first", "second"]
    assert first.channels["gyro"]["correlation_s"] is None
    assert first.channels["accel"]["correlation_s"] == 0.0
    assert list(read_table("horizons", file=path)) == rows
    path.write_bytes(path.read_bytes() * 2)
    with pytest.raises(ValueError, match="horizons.jsonl:3: Duplicate device"):
        list(read_table("horizons", file=path))
    ####
    with pytest.raises(ValueError, match="Non-contiguous"):
        serialize("horizons", rows + rows[:2])
    ####
####


def test_invalid_research_observations_are_rejected() -> None:
    rows = list(read_table("horizons", device="ideal"))[:2]
    with pytest.raises(ValueError, match="duplicate channel"):
        serialize("horizons", [rows[0], rows[0]])
    ####
    with pytest.raises(ValueError, match="incomplete channels"):
        serialize("horizons", rows[:1])
    ####
    with pytest.raises(ValueError, match="expected number"):
        serialize("horizons", [dict(rows[0], rate_hz=True)])
    ####
    with pytest.raises(ValueError, match="missing profile"):
        serialize("horizons", [dict(rows[0], profile=None)])
    ####
    with pytest.raises(ValueError, match="missing fields"):
        serialize("horizons", [dict(rows[0], unreviewed=0)])
    ####
    spec = manifest().tables["horizons"]
    block = DeviceRows.model_validate_json(serialize("horizons", rows))
    block.shared["device"] = "another"
    with pytest.raises(ValueError, match="overlapping"):
        list(block.expand(spec))
    ####
    block.shared.pop("device")
    block.channels["other"] = {}
    with pytest.raises(ValueError, match="unused channel"):
        list(block.expand(spec))
    ####
    block.channels.pop("gyro")
    with pytest.raises(ValueError, match="unknown channel"):
        list(block.expand(spec))
    ####
####


def test_compact_paths_preserve_discontinuities_and_source_precision(tmp_path: Path) -> None:
    a, b, c, d = (0.0, 0.0), (0.12345678901234567, 2.0), (2.0, 3.0), (4.0, 4.0)
    stroke: list[Segment] = [
        ("l", a, b),
        ("l", b, c),
        ("l", c, c),
        ("l", d, a),
        ("qu", a, b, c, d),
        ("c", a, b, c, d),
        ("l", d, a),
    ]
    packed = list(compact(stroke))
    assert len(packed) == 5 and isinstance(packed[0], Polyline)
    assert packed[0].polyline == [a, b, c, c]
    assert list(expand(packed)) == stroke
    old = load_paths()[0].model_dump(mode="json")
    file = tmp_path / "adis_paths.json"
    file.write_bytes(diagnostic_bytes([old]))
    assert json.loads(file.read_bytes()) == [old]
    file.write_bytes(captures.encode("adis_paths", [old]))
    file.write_bytes(path_bytes(load_paths(file)))
    assert load_paths(file)[0].model_dump(mode="json") == old
####
