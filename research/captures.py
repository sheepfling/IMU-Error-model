"""One offline record format for digitized inputs, independent of the extraction tool.

Source-specific readers still own pixel grids, table structure and PDF strokes.
The shared fields index those observations without converting a unit or assigning
a family study to individual parts. The same writer handles new extractions.
"""

from collections.abc import Iterator
from functools import lru_cache
import json
from pathlib import Path
from typing import Any, Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, JsonValue, NonNegativeFloat, PositiveFloat, TypeAdapter, model_validator

from .records import ROOT, Record, decode, diagnostic_bytes, manifest, proposal

DATA = ROOT / "allan/data"
Sensor = Literal["gyro", "accel"]
Method = Literal["crop", "path", "pixels", "table", "guide", "trace", "published_model"]
Key = tuple[str | int, ...]

# Printed ordinates of the board and prototype panels, before any SI conversion.
PANEL_UNITS = {
    "bmi088": {"gyro": "(°/s)²", "accel": "(m/s²)²"},
    "cmu": {"gyro": "°/h", "accel": "m/s²"},
    "uci": {"gyro": "°/s", "accel": "mg"},
}


class Observation(Record):
    """One located reading. Empty devices means no exact catalog assignment.

    The key identifies the panel, series or table within the extractor output.
    The observation retains native fields, including gaps and literal cell text.
    Mixed or unspecified channels and units have a null index field.
    """

    key: Key
    method: Method
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    extent: Literal["document", "prefix"]
    devices: tuple[str, ...]
    sensor: Sensor | None
    unit: str | None
    page: int | None = Field(gt=0)
    figure: int | str | None
    observation: dict[str, JsonValue] = Field(min_length=1)
####


def check_reading(reading: Observation) -> None:
    """Check standalone transcriptions before a specialist has assigned a fit or a model."""
    body = reading.observation
    for field in ("url", "edition", "condition", "locator", "quantity", "axes"):
        text = body.get(field)
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"Missing {field} in reading {reading.key}")
        ####
    ####
    link = urlsplit(str(body["url"]))
    if link.scheme not in ("http", "https") or not link.hostname or link.username or link.password:
        raise ValueError(f"Expected a public source link in reading {reading.key}")
    ####
    if not reading.devices and not str(body.get("family") or "").strip():
        raise ValueError(f"Identify the device or unassigned family for reading {reading.key}")
    ####
    if not reading.sensor or not reading.unit:
        raise ValueError(f"Missing channel or unit in reading {reading.key}")
    ####
    if reading.method == "table":
        token = body.get("printed")
        if not isinstance(token, str) or not token.strip():
            raise ValueError("Keep the printed table value as text")
        ####
    elif reading.method == "trace":
        times = TypeAdapter(list[PositiveFloat]).validate_python(body.get("tau_s"), strict=True)
        values = TypeAdapter(list[NonNegativeFloat | None]).validate_python(body.get("values"), strict=True)
        if (
            len(times) != len(values)
            or any(a >= b for a, b in zip(times, times[1:]))
            or not any(v is not None for v in values)
        ):
            raise ValueError("Provide increasing Allan times, paired readings and nulls for gaps")
        ####
    elif not body.get("pixels" if reading.method == "pixels" else "strokes"):
        raise ValueError(f"Missing original coordinates for reading {reading.key}")
    ####
####


def contextual_sources() -> Iterator[tuple[str, str, str]]:
    """Yield device or unassigned family, URL and digest for independently filed observations."""
    for descriptor in manifest().datasets.values():
        if descriptor.owner == "research.captures":
            for row in book(descriptor.file).records:
                for identity in row.devices or (f"Unassigned family ({row.observation['family']})",):
                    yield identity, str(row.observation["url"]), row.sha256
                ####
            ####
        ####
    ####
####


class CaptureBook(Record):
    """Shared document context followed by the observations in source order."""

    schema_version: Literal[1]
    dataset: str
    context: dict[str, JsonValue]
    records: tuple[Observation, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def unique(self) -> Self:
        if len({r.key for r in self.records}) != len(self.records):
            raise ValueError("Duplicate observation key")
        ####
        return self
    ####


    def extract(self) -> Any:
        """Project the original numerical inputs for the existing specialist readers."""
        if not self.records[0].key:
            if len(self.records) != 1 or self.context:
                raise ValueError("A whole-document observation cannot have siblings")
            ####
            return self.records[0].observation
        ####
        root: Any = [] if isinstance(self.records[0].key[0], int) else json.loads(json.dumps(self.context))
        for row in self.records:
            node = root
            for pos, key in enumerate(row.key):
                last = pos + 1 == len(row.key)
                if isinstance(node, list) and isinstance(key, int):
                    if key != len(node) or not last:
                        raise ValueError("Expected consecutive source observations")
                    ####
                    node.append(row.observation)
                elif isinstance(node, dict) and isinstance(key, str):
                    if last:
                        if key in node:
                            raise ValueError("Overlapping source observations")
                        ####
                        node[key] = row.observation
                    else:
                        node = node.setdefault(key, [] if isinstance(row.key[pos + 1], int) else {})
                    ####
                else:
                    raise ValueError("Incorrect observation path")
                ####
            ####
        ####
        return root
    ####
####


@lru_cache(maxsize=1)
def _images() -> dict[str, dict[str, Any]]:
    """Index original Pulse images by digest, never by a similar device name."""
    return {row["source"]: row for row in read(DATA / "clips.json")["clips"] if row.get("log_ticks")}
####


def _collect(name: str, raw: Any, header: dict[str, Any]) -> Iterator[Observation]:
    """Separate shared context from panels, table cells and repeat runs."""
    dataset = manifest().datasets[f"allan.{name}"]
    devices = dataset.context_for

    def item(
        key: Key, method: Method, values: dict[str, Any], *, parent: dict[str, Any] | None = None, **overrides: Any
    ) -> Observation:
        fields = (parent or {}) | values | overrides
        unit = fields.get("unit", fields.get("printed_unit"))
        ids = fields.get("devices", devices)
        # This study names the family only. Keep the literal label in the source reading.
        if ids == ["HG4930 (grade unspecified)"]:
            ids = ()
        ####
        return Observation(
            key=key,
            method=method,
            sha256=fields["sha256"],
            devices=tuple(ids),
            sensor=fields.get("sensor", fields.get("channel")),
            unit=unit if isinstance(unit, str) else None,
            page=fields.get("pdf_page", fields.get("page")),
            figure=fields.get("figure"),
            extent="prefix" if fields.get("complete_pdf") is False else "document",
            observation=values,
        )
    ####


    if dataset.panel_method:
        if not isinstance(raw, list):
            raise ValueError(f"Expected a list of readings for {name}")
        ####
        for i, panel in enumerate(raw):
            reading = item((i,), dataset.panel_method, panel)
            if dataset.owner == "research.captures":
                check_reading(reading)
            ####
            yield reading
        ####
    elif name == "clips":
        for i, crop in enumerate(header.pop("clips")):
            yield item(("clips", i), "crop", crop, sha256=crop["source"])
        ####
    elif name in ("supplement", "replication"):
        header.clear()
        for device, series in raw.items():
            for key, row in series.items():
                sensor = key if name == "supplement" else row["sensor"]
                yield item((device, key), "trace", row, devices=(device,), sensor=sensor)
            ####
        ####
    elif name in ("pulse_axes", "pulse_columns"):
        if name == "pulse_axes":
            header.clear()
        ####
        for digest, row in (raw if name == "pulse_axes" else header.pop("panels")).items():
            path = (digest,) if name == "pulse_axes" else ("panels", digest)
            yield item(path, "pixels", row, parent=_images()[digest], sha256=digest)
        ####
    elif name == "pulse_checks":
        header.clear()
        yield item((), "pixels", raw, parent=_images()[raw["sha256"]])
    elif name in ("pulse_interleaved", "bmi085_oxford"):
        for axis, row in header.pop("axes").items():
            if name == "pulse_interleaved":
                yield item(("axes", axis), "pixels", row, parent=raw, sensor=_images()[raw["sha256"]]["sensor"])
            else:
                yield item(("axes", axis), "path", row, parent=raw, sensor="accel")
            ####
        ####
    elif name == "bmi085_guides":
        for i, row in enumerate(header.pop("markers")):
            yield item(("markers", i), "guide", row, parent=raw, sha256=raw["source_prefix_sha256"], sensor="accel")
        ####
    elif name == "bmi085":
        for i, panel in enumerate(header.pop("panels")):
            yield item(("panels", i), "trace", panel)
        ####
        (flyer,) = (digest for digest, doc in raw["sources"].items() if doc["edition"].startswith("Bosch "))
        for i, cell in enumerate(header.pop("flyer_cells")):
            yield item(("flyer_cells", i), "table", cell, sha256=flyer)
        ####
    elif name in ("bmi088", "iphone4_kos", "icm20948"):
        studies = raw.items() if name == "icm20948" else [(None, raw)]
        for study, doc in studies:
            if study:
                header[study] = {k: v for k, v in doc.items() if k != "panels"}
            else:
                del header["panels"]
            ####
            for sensor, panel in doc["panels"].items():
                key = (study, "panels", sensor) if study else ("panels", sensor)
                unit = PANEL_UNITS[study or name][sensor] if study or name == "bmi088" else panel["unit"]
                yield item(key, "trace", panel, parent=doc, sensor=sensor, unit=unit)
            ####
        ####
    elif name == "coefficients":
        for key, table in header.pop("tables").items():
            yield item(("tables", key), "table", table, parent=raw["sources"][table["source"]])
        ####
    elif name == "simulation_inputs":
        for i, cell in enumerate(header.pop("cells")):
            yield item(("cells", i), "published_model", cell, parent=raw["sources"][cell["study"]])
        ####
    else:
        raise ValueError(f"Unknown capture dataset {name}")
    ####
####


def capture(name: str, raw: Any) -> CaptureBook:
    """Build a common index from the native observations without editing the input."""
    header = dict(raw) if isinstance(raw, dict) else {}
    records = tuple(_collect(name, raw, header))
    return CaptureBook(schema_version=1, dataset=name, context=header, records=records)
####


def from_bytes(name: str, data: bytes) -> CaptureBook:
    """Validate embedded routing fields against the readings before exposing them to a model."""
    result = CaptureBook.model_validate(decode(data))
    if name != result.dataset or result != capture(name, result.extract()):
        raise ValueError(f"{name}.json: inconsistent observation index")
    ####
    return result
####


def book(path: Path) -> CaptureBook:
    """Read one reviewed observation collection from disk."""
    return from_bytes(path.stem, path.read_bytes())
####


def read(path: Path) -> Any:
    """Supply the exact inputs to a specialist reader, after validation."""
    return book(path).extract()
####


def encode(name: str, raw: Any) -> bytes:
    """Serialize reviewed readings without changing their original precision or keys."""
    native = json.loads(json.dumps(raw, allow_nan=False))
    result = capture(name, native)
    if result.extract() != native:
        raise ValueError(f"{name}: source observation changed")
    ####
    return diagnostic_bytes(result.model_dump(mode="json"))
####


def write(path: Path, raw: Any) -> None:
    """Write a new extraction only at the caller's explicit request."""
    path.write_bytes(encode(path.stem, raw))
####


def propose(target: Path, raw: Any) -> Path:
    """Write a fresh extraction beside the other proposals. Never change the approved input."""
    candidate = proposal(target.name)
    write(candidate, raw)
    print(f"Proposed {candidate} for review against {target}")
    return candidate
####
