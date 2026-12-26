"""Location and ownership of the offline research records. No network or writes on read."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "manifest.json"


def _members(items: list[tuple[str, object]]) -> dict[str, object]:
    """Map JSON member names to their original values, rejecting silent overwrites."""
    result = dict(items)
    if len(items) != len(result):
        raise ValueError("Duplicate JSON member")
    ####
    return result
####


def decode(text: str | bytes) -> object:
    """Use the same full-precision number parser as the source readers."""
    return json.loads(text, object_pairs_hook=_members)
####


def diagnostic_bytes(data: object) -> bytes:
    """Keep numeric vectors and short diagnostic records together without rounding their values."""

    def compact(value: object) -> str:
        return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    ####


    def render(value: JsonValue, indent: str) -> str:
        line = compact(value)
        if len(line) <= 360 or not isinstance(value, (dict, list)):
            return line
        ####
        child = indent + "  "
        if isinstance(value, dict):
            lines = [compact(k) + ": " + render(v, child) for k, v in value.items()]
        elif all(isinstance(row, list) and all(isinstance(n, (int, float)) for n in row) for row in value):
            # Keep source-coordinate pairs together. Split long paths at row
            # boundaries so individual points and discontinuities remain reviewable.
            lines = []
            for row in value:
                pair = compact(row)
                if lines and len(lines[-1]) + len(pair) < 700:
                    lines[-1] += "," + pair
                else:
                    lines.append(pair)
                ####
            ####
        elif any(isinstance(item, (dict, list)) for item in value):
            lines = [render(v, child) for v in value]
        else:
            return line
        ####
        return line[0] + "\n" + child + (",\n" + child).join(lines) + "\n" + indent + line[-1]
    ####


    # Normalize tuples, integer keys and NumPy scalar values as in the numerical generators.
    return (render(json.loads(compact(data)), "") + "\n").encode()
####


Stage = Literal["research", "capture", "digitization", "qualification"]

LongOption = Literal[
    "isolation",
    "reference",
    "comparison",
    "configured",
    "bounded_only",
    "bounded_and_stress",
    "stress_only",
    "open",
]


class Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
####


class Dataset(Record):
    """A durable observation or reviewed decision and the module that checks it."""

    path: str = Field(pattern=r"^[a-z_]+/(data|reviewed)/[a-z0-9_]+\.(jsonl?|csv)$")
    owner: str = Field(pattern=r"^(research|examples)(\.[A-Za-z_][a-z0-9_]*)+$")
    ledger: bool
    stage: Stage = "capture"
    register_by: Literal["matches", "models", "aliases"] | None = None
    panel_method: Literal["table", "trace", "path", "pixels"] | None = None
    context_for: tuple[str, ...] = ()

    @property
    def file(self) -> Path:
        return ROOT / self.path
    ####
####


class Export(Record):
    """Reproducible output in the ignored build directory. Never a ledger input."""

    path: str = Field(pattern=r"^[a-z_]+/[a-z0-9_]+\.(jsonl?|csv)$")
    owner: str = Field(pattern=r"^(research|examples)(\.[A-Za-z_][a-z0-9_]*)+$")

    @property
    def file(self) -> Path:
        return Path("artifacts/research") / self.path
    ####
####


class Table(Record):
    """Column names in CSV order and their non-null JSON types."""

    dataset: str
    channel: str
    required_channels: tuple[str, ...] = ()
    columns: dict[str, Literal["text", "number", "flag", "array", "object"]]
####


class Manifest(Record):
    """Dataset IDs identify files. Each grouped table name identifies its layout."""

    version: Literal[2]
    datasets: dict[str, Dataset]
    exports: dict[str, Export]
    tables: dict[str, Table]

    @model_validator(mode="after")
    def validate_layout(self) -> Self:
        files = [entry.path for entry in self.datasets.values()]
        if len(files) != len(set(files)):
            raise ValueError("Duplicate dataset path")
        ####
        for key, dataset in self.datasets.items():
            if "/reviewed/" in dataset.path and dataset.ledger and dataset.stage != "qualification":
                raise ValueError(f"Reviewed model outputs belong to qualification for {key}")
            ####
            if dataset.register_by and (not dataset.ledger or dataset.panel_method):
                raise ValueError(f"A parameter register must be a distinct reviewed input for {key}")
            ####
            if dataset.owner == "research.captures" and dataset.panel_method is None:
                raise ValueError(f"Specify how the source was transcribed for {key}")
            ####
            if dataset.panel_method and (
                not dataset.ledger
                or dataset.path != f"allan/data/{key.removeprefix('allan.')}.json"
                or not key.startswith("allan.")
            ):
                raise ValueError(f"Panel list requires a pinned Allan observation file for {key}")
            ####
        ####
        if self.datasets.keys() & self.exports.keys() or len({x.path for x in self.exports.values()}) != len(
            self.exports
        ):
            raise ValueError("Duplicate research export")
        ####
        grouped = {key for key, entry in self.exports.items() if entry.path.endswith(".jsonl")}
        for name, table in self.tables.items():
            if table.dataset not in grouped:
                raise ValueError(f"Missing or repeated grouped dataset for {name}")
            ####
            grouped.remove(table.dataset)
            if any(table.columns.get(key) != "text" for key in ("device", "profile", table.channel)):
                raise ValueError(f"Missing identity column in {name}")
            ####
            if table.channel in ("device", "profile") or len(set(table.required_channels)) != len(
                table.required_channels
            ):
                raise ValueError(f"Invalid channel layout in {name}")
            ####
        ####
        if grouped:
            raise ValueError(f"Missing layouts for {sorted(grouped)}")
        ####
        return self
    ####


    def check_files(self) -> None:
        """Require an owner and a single manifest entry for each research data file."""
        declared = {entry.file for entry in self.datasets.values()}
        found = {p for ext in ("csv", "json", "jsonl") for p in ROOT.rglob(f"*.{ext}") if p != MANIFEST}
        if declared != found:
            raise ValueError(f"Check research inventory: {sorted(declared ^ found)}")
        ####
        for entry in (*self.datasets.values(), *self.exports.values()):
            module = ROOT.parent.joinpath(*entry.owner.split(".")).with_suffix(".py")
            if not module.is_file() or (isinstance(entry, Dataset) and entry.file.is_symlink()):
                raise ValueError(f"Check dataset and owner for {entry.path}")
            ####
        ####
    ####
####


@lru_cache
def manifest() -> Manifest:
    """Read the reviewed layout without importing or running any referenced module."""
    return Manifest.model_validate(decode(MANIFEST.read_bytes()))
####


def destination(name: str) -> Path:
    """Prepare a report location only on explicit export."""
    path = manifest().exports[name].file
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
####


def proposal(name: str) -> Path:
    """Prepare a proposed replacement while leaving reviewed inputs untouched."""
    if Path(name).name != name or name in {"", ".", ".."}:
        raise ValueError("Supply the proposed filename only")
    ####
    path = Path("artifacts/research/proposed") / name
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
####
