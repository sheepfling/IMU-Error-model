"""Lossless per-device snapshots of the wide review tables, with separate CSV export."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
import csv
from io import BytesIO, StringIO
from itertools import groupby
import json
from pathlib import Path

from pydantic import Field, JsonValue, TypeAdapter

from .records import Record, Table, decode, manifest

Fields = dict[str, JsonValue]
JSON = TypeAdapter(JsonValue)


class ProfileRows(Record):
    """Consecutive profile IDs with exactly the same ordered channel observations."""

    profiles: list[str] = Field(min_length=1)
    rows: list[Fields] = Field(min_length=1)
####


class DeviceRows(Record):
    """One JSON line. Shared fields apply to this device only, never to related hardware."""

    device: str = Field(min_length=1)
    shared: Fields
    channels: dict[str, Fields]
    groups: list[ProfileRows] = Field(min_length=1)

    def expand(self, table: Table) -> Iterator[Fields]:
        """Yield complete records keyed by the manifest's field names, in original review order."""
        seen: set[str] = set()
        used: set[str] = set()
        for group in self.groups:
            for profile in group.profiles:
                if not profile or profile in seen:
                    raise ValueError(f"{self.device}: duplicate or empty profile {profile}")
                ####
                seen.add(profile)
                channels: set[str] = set()
                for observation in group.rows:
                    channel = observation.get(table.channel)
                    if not isinstance(channel, str) or channel not in self.channels:
                        raise ValueError(f"{self.device}/{profile}: unknown channel {channel}")
                    ####
                    if table.required_channels and channel in channels:
                        raise ValueError(f"{self.device}/{profile}: duplicate channel {channel}")
                    ####
                    channels.add(channel)
                    used.add(channel)
                    row: Fields = {"device": self.device, "profile": profile}
                    for part in (self.shared, self.channels[channel], observation):
                        if row.keys() & part.keys():
                            raise ValueError(f"{self.device}/{profile}: overlapping fields")
                        ####
                        row.update(part)
                    ####
                    check_fields(row, table)
                    yield {key: row[key] for key in table.columns}
                ####
                if table.required_channels and channels != set(table.required_channels):
                    raise ValueError(f"{self.device}/{profile}: incomplete channels")
                ####
            ####
        ####
        if used != self.channels.keys():
            raise ValueError(f"{self.device}: unused channel fields")
        ####
    ####
####


def check_fields(row: Mapping[str, JsonValue], table: Table) -> None:
    """Check a row's column names and value types without coercing nulls, booleans or numbers."""
    if table.columns.keys() != row.keys():
        raise ValueError(f"{table.dataset}: unexpected or missing fields {table.columns.keys() ^ row.keys()}")
    ####
    for key in ("device", "profile", table.channel):
        identity = row[key]
        if not isinstance(identity, str) or not identity.strip():
            raise ValueError(f"{table.dataset}: missing {key}")
        ####
    ####
    kinds = {str: "text", int: "number", float: "number", bool: "flag", list: "array", dict: "object"}
    for name, kind in table.columns.items():
        value = row[name]
        if value is not None and kinds.get(type(value)) != kind:
            raise ValueError(f"{table.dataset}: expected {kind} for {name}, got {type(value).__name__}")
        ####
    ####
####


def _encoded(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
####


def _shared(rows: list[Fields], fixed: set[str]) -> Fields:
    """Pull out identical columns, retaining all values including explicit zero and null."""
    # Compare serialized forms. Python equality would merge 0, 0.0 and False.
    return {
        key: value
        for key, value in rows[0].items()
        if key not in fixed and all(_encoded(r[key]) == _encoded(value) for r in rows[1:])
    }
####


def _group(device: str, rows: list[Fields], table: Table) -> DeviceRows:
    """Preserve device, profile and channel boundaries while factoring shared fields."""
    fixed = {"device", "profile", table.channel}
    shared = _shared(rows, fixed)
    channels: dict[str, Fields] = {}
    for key in dict.fromkeys(str(row[table.channel]) for row in rows):
        series = [row for row in rows if row[table.channel] == key]
        channels[key] = _shared(series, fixed | shared.keys()) if len(series) > 1 else {}
    ####
    groups: list[ProfileRows] = []
    for profile, entries in groupby(rows, key=lambda r: str(r["profile"])):
        parts = []
        for row in entries:
            channel = str(row[table.channel])
            parts.append(
                {
                    k: v
                    for k, v in row.items()
                    if k not in ("device", "profile") and k not in shared and k not in channels[channel]
                }
            )
        ####
        if groups and _encoded(groups[-1].rows) == _encoded(parts):
            groups[-1].profiles.append(profile)
        else:
            groups.append(ProfileRows(profiles=[profile], rows=parts))
        ####
    ####
    return DeviceRows(device=device, shared=shared, channels=channels, groups=groups)
####


def location(name: str) -> Path:
    """Resolve a generated table, never a checked-in input."""
    registry = manifest()
    return registry.exports[registry.tables[name].dataset].file
####


def snapshot(name: str) -> bytes:
    """Regenerate one JSONL table in memory, independently of any leftover build outputs."""
    if name == "coverage":
        from .allan.audit import audit, fields

        return serialize(name, (fields(row) for row in audit()))
    ####
    if name == "calibration":
        from examples.studies.calibration import calibration_records

        return serialize(name, calibration_records())
    ####
    if name == "horizons":
        from .allan.horizons import inventory

        return serialize(name, inventory(reviewed=True))
    ####
    raise KeyError(name)
####


def serialize(name: str, rows: Iterable[Mapping[str, object]]) -> bytes:
    """Pack contiguous input records, checking a lossless round trip before any file write."""
    table = manifest().tables[name]
    seen: set[str] = set()
    lines = []
    for device, values in groupby(rows, key=lambda row: str(row["device"])):
        if device in seen:
            raise ValueError(f"Non-contiguous records for {device}")
        ####
        seen.add(device)
        normalized: list[Fields] = json.loads(_encoded(list(values)))
        for row in normalized:
            check_fields(row, table)
        ####
        block = _group(device, normalized, table)
        if _encoded(list(block.expand(table))) != _encoded(normalized):
            raise ValueError(f"{device}: changed values or column order")
        ####
        lines.append(_encoded(block.model_dump()))
    ####
    if not lines:
        raise ValueError(f"Empty {name} snapshot")
    ####
    return ("\n".join(lines) + "\n").encode()
####


def read_table(name: str, *, device: str | None = None, file: Path | None = None) -> Iterator[Fields]:
    """Yield named fields in review order, optionally for one exact catalog device ID."""
    table = manifest().tables[name]
    seen: set[str] = set()
    path = file or location(name)
    with path.open("rb") if file is not None else BytesIO(snapshot(name)) as stream:
        for number, line in enumerate(stream, 1):
            try:
                block = DeviceRows.model_validate(decode(line))
                if block.device in seen:
                    raise ValueError(f"Duplicate device {block.device}")
                ####
                seen.add(block.device)
                if device is None or block.device == device:
                    yield from block.expand(table)
                ####
            except ValueError as exc:
                raise ValueError(f"{path.name}:{number}: {exc}") from exc
            ####
        ####
    ####
    if not seen:
        raise ValueError(f"Empty {name} snapshot")
    ####
####


def _cell(name: str, field: str, value: JsonValue) -> object:
    """Keep the established spreadsheet conventions for nested cells."""
    if name == "coverage":
        if field == "sources" and isinstance(value, list):
            return " | ".join(map(str, value))
        ####
        if field == "source_inputs" and isinstance(value, dict) and value.keys() == {"stability"}:
            return json.dumps(value)
        ####
        if field in ("inputs_si", "source_inputs") and value is not None:
            return JSON.dump_json(value).decode()
        ####
    elif isinstance(value, (list, dict)):
        return json.dumps(value, allow_nan=False, separators=(",", ":"))
    ####
    return value
####


def csv_export(name: str, rows: Iterable[Mapping[str, JsonValue]] | None = None) -> bytes:
    """Reconstruct the original spreadsheet in UTF-8 with stable headers and line endings."""
    output = StringIO()
    columns = manifest().tables[name].columns
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(columns)
    for row in read_table(name) if rows is None else rows:
        writer.writerow([_cell(name, field, row[field]) for field in columns])
    ####
    return output.getvalue().encode()
####
