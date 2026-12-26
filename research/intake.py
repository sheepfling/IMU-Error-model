"""Read the research registers through one source and parameter contract.

Adapters only choose a record's explicit hardware identity. Register rows are
contextual evidence. The independent input review chooses the model values.
"""

from collections import defaultdict
from typing import Annotated, Self

from pydantic import Field, JsonValue, TypeAdapter, model_validator

from imu_error_model import catalog
from imu_error_model.qualification import ArchiveCapture, load_ledger
from .records import Record, decode, manifest
from .units import NormalizedParameters, Reading, normalize

Text = Annotated[str, Field(min_length=1)]
Url = Annotated[str, Field(pattern=r"^https://[^\s]+$")]
Archive = Annotated[str, Field(pattern=r"^https://web\.archive\.org/[^\s]+$")]
Digest = Annotated[str, Field(pattern="^[0-9a-f]{64}$")]


class FamilyResearch(Record):
    """A family brief and the exact identities it covers. No evidence transfers by membership."""

    family: Text
    purpose: Text = Field(max_length=180)
    devices: tuple[Text, ...] = Field(min_length=1)
####


class EditionKey(Record):
    """A canonical URL and edition digest, independent of later consumers and profile decisions."""

    url: Url
    sha256: Digest
####


class SourceRecord(Record):
    """A citation or edition. A register's replay flag is separate from a checked byte match."""

    url: Url
    title: str | None = None
    revision: str | None = None
    locator: str | None = None
    sha256: Digest | None = None
    archive_url: Archive | None = None
    archive_replay_verified: bool = False
    catalog_capture: ArchiveCapture | None = None
    attributes: dict[str, JsonValue] = Field(default_factory=dict)

    @classmethod
    def read(cls, record: dict) -> Self:
        source = record.copy()
        if "source_sha256" in source:
            if "sha256" in source and source["sha256"] != source["source_sha256"]:
                raise ValueError("Conflicting source digests")
            ####
            source["sha256"] = source.pop("source_sha256")
        ####
        values = {k: source.pop(k) for k in cls.model_fields if k in source and k != "attributes"}
        return cls.model_validate(dict(**values, attributes=source))
    ####


    @model_validator(mode="after")
    def verify_archive(self) -> Self:
        if self.archive_replay_verified and not self.archive_url:
            raise ValueError("Missing replay URL")
        ####
        if self.catalog_capture and self.catalog_capture.url != self.archive_url:
            raise ValueError("Capture does not match the register replay URL")
        ####
        return self
    ####
####


_READING = TypeAdapter(Reading)


class EvidenceObservation(Record):
    """One original register observation. Unknown, false and zero are distinct readings."""

    parameter: Text
    value: Reading
    unit: Text
    axis: Text
    condition: str
    evidence: Text
    qualification: Text
    source_id: Text | None
    notes: str
    locator: str | None = None
    statistic: str | None = None
    entity_scope: str | None = None
    # Retain the state recorded on a source row even after the archive register changes.
    device: str | None = None
    source_url: Url | None = None
    revision: str | None = None
    source_sha256: Digest | None = None
    archive_url: Archive | None = None
    archive_replay_verified: bool | None = None

    normalized: NormalizedParameters

    @model_validator(mode="after")
    def check_reading(self) -> Self:
        if self.value is not None and not self.source_id:
            raise ValueError(f"Unattributed reading for {self.parameter}")
        ####
        if self.value == () or self.normalized != normalize(self.parameter, self.value, self.unit):
            raise ValueError(f"Invalid normalization for {self.parameter}")
        ####
        return self
    ####


    @classmethod
    def read(cls, row: dict) -> Self:
        value = _READING.validate_python(row["value"])
        return cls(**row, normalized=normalize(row["parameter"], value, row["unit"]))
    ####
####


class Register(Record):
    """Source keys are local to a dataset. Labels with no match stay available for research."""

    dataset: Text
    date: str
    matches: dict[str, str | None]
    sources: dict[str, SourceRecord]
    devices: dict[str, tuple[EvidenceObservation, ...]]
    assemblies: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_links(self) -> Self:
        identities = [d for d in self.matches.values() if d is not None]
        if len(identities) != len(set(identities)) or set(identities) - set(catalog):
            raise ValueError(f"Invalid or duplicated hardware mapping in {self.dataset}")
        ####
        if self.matches.keys() != self.devices.keys():
            raise ValueError(f"Register identity mismatch in {self.dataset}")
        ####
        for label, rows in self.devices.items():
            for row in rows:
                if row.device and row.device != label:
                    raise ValueError(f"Incorrect device on {label}")
                ####
                if row.source_id:
                    source = self.sources.get(row.source_id)
                    if source is None or (row.source_url and row.source_url != source.url):
                        raise ValueError(f"Unknown source for {label} {row.parameter}")
                    ####
                    if row.source_sha256 and source.sha256 and row.source_sha256 != source.sha256:
                        raise ValueError(f"Edition mismatch for {label} {row.parameter}")
                    ####
                ####
            ####
        ####
        return self
    ####


    def presentation(self, *, catalog_ids: bool = False) -> dict:
        """Return source rows keyed by their exact labels or only by matched catalog IDs."""
        rows = {}
        for label, group in self.devices.items():
            target = self.matches[label] if catalog_ids else label
            if target:
                rows[target] = [r.model_dump(mode="json", exclude_unset=True) for r in group]
            ####
        ####
        keys = {row["source_id"] for group in rows.values() for row in group} if catalog_ids else self.sources.keys()
        sources = {k: s.model_dump(exclude={"attributes"}) | s.attributes for k, s in self.sources.items() if k in keys}
        return dict(
            as_of=self.date,
            devices=rows,
            sources=sources,
            assemblies=self.assemblies,
            models={k: v for k, v in self.matches.items() if v is not None},
        )
    ####
####


def family_briefs() -> dict[str, FamilyResearch]:
    """Read named research targets before their models are added to the catalog."""
    path = manifest().datasets["evidence.families"].file
    grouped = TypeAdapter(dict[str, FamilyResearch]).validate_python(decode(path.read_bytes()))
    seen: set[str] = set()
    for key, family in grouped.items():
        if key != family.family or not family.purpose.strip() or len(set(family.devices) - seen) != len(family.devices):
            raise ValueError(f"Check research and variants for {key}")
        ####
        seen.update(family.devices)
    ####
    return grouped
####


def families() -> dict[str, FamilyResearch]:
    """Index each family by its ID and require complete, explicit variant membership."""
    grouped = family_briefs()
    expected: dict[str, list[str]] = defaultdict(list)
    for dev in catalog.devices():
        expected[dev.identity.family].append(dev.name)
    ####
    if expected.keys() != grouped.keys():
        raise ValueError("Research and catalog families differ")
    ####
    for key, family in grouped.items():
        if sorted(family.devices) != sorted(expected[key]):
            raise ValueError(f"Check research and variants for {key}")
        ####
    ####
    return grouped
####


def read_register(dataset: str, archives: tuple[ArchiveCapture, ...] | None = None) -> Register:
    entry = manifest().datasets[dataset]
    field = entry.register_by
    data = decode(entry.file.read_bytes())
    if not field or not isinstance(data, dict):
        raise ValueError(f"Missing register mapping for {dataset}")
    ####
    labels: dict[str, str | None] = dict.fromkeys(data["devices"], None)
    if field == "aliases":
        for name in catalog:
            for alias in catalog[name].identity.aliases:
                if alias in labels:
                    if labels[alias] not in (None, name):
                        raise ValueError(f"Ambiguous alias {alias}")
                    ####
                    labels[alias] = name
                ####
            ####
        ####
    else:
        labels.update(data[field])
    ####
    # Keep the original replay flag and digest even when a later check found another edition.
    captures = {c.url: c for c in (load_ledger().captures if archives is None else archives)}
    sources = {}
    for key, record in data["sources"].items():
        capture = captures.get(record.get("archive_url"))
        sources[key] = SourceRecord.read({**record, "catalog_capture": capture})
    ####
    return Register(
        dataset=dataset,
        date=data["as_of"],
        matches=labels,
        assemblies=data.get("assemblies", []),
        sources=sources,
        devices={
            label: tuple(EvidenceObservation.read(row) for row in rows) for label, rows in data["devices"].items()
        },
    )
####


def registers(archives: tuple[ArchiveCapture, ...] | None = None) -> dict[str, Register]:
    """Return registers by manifest ID, keeping source IDs in their own namespace."""
    return {k: read_register(k, archives) for k, v in manifest().datasets.items() if v.register_by}
####
