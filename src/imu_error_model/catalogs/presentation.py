"""Optional reader-facing information shared by catalog providers."""

from functools import lru_cache
from importlib.resources import files
from typing import Literal

from pydantic import Field, HttpUrl, PositiveInt, TypeAdapter

from ..quantities import Specification

__all__ = ["DevicePresentation", "DocumentFigure", "ReaderNote"]


class ReaderNote(Specification):
    """Plain text, optionally linked to a document and restricted to named profiles."""

    section: Literal["intro", "context", "plot_intro", "model", "source", "specification", "calibration", "family", "gallery", "gyro_fit"]
    text: str = Field(min_length=1)
    title: str | None = None
    url: HttpUrl | None = None
    profiles: tuple[str, ...] = ()
####


class DocumentFigure(Specification):
    """A page in a specific inspected edition, never an arbitrary matching URL."""

    edition: str = Field(min_length=1)
    page: PositiveInt
    label: str = "Package drawing"
####


class DevicePresentation(Specification):
    """Editorial metadata only. Numerical specifications stay on the device."""

    display_name: str | None = None
    family_name: str | None = None
    profile_labels: dict[str, str] = Field(default_factory=dict)
    notes: tuple[ReaderNote, ...] = ()
    figures: tuple[DocumentFigure, ...] = ()
    proxy_name: str | None = None
    family_warning: str | None = None
    family_comparison: str | None = None

    def check_profiles(self, name: str, profiles: tuple[str, ...]) -> None:
        targets = set(self.profile_labels)
        if self.family_comparison:
            targets.add(self.family_comparison)
        ####
        for note in self.notes:
            if note.profiles and note.section not in ("intro", "context", "plot_intro", "model", "calibration", "specification"):
                raise ValueError(f"{name}: cannot restrict a shared {note.section} note to a profile")
            ####
            targets.update(note.profiles)
        ####
        if targets.difference(profiles):
            raise ValueError(f"{name}: unknown presentation profiles {sorted(targets.difference(profiles))}")
        ####
    ####
####


class PresentationGroup(Specification):
    devices: tuple[str, ...] = Field(min_length=1)
    content: DevicePresentation
####


@lru_cache(maxsize=1)
def packaged_presentations() -> dict[str, DevicePresentation]:
    """Share notes across explicitly reviewed variants. Reject conflicting overrides."""
    file = files("imu_error_model.data.example_profiles").joinpath("presentation.json")
    groups = TypeAdapter(list[PresentationGroup]).validate_json(file.read_bytes())
    combined: dict[str, dict] = {}
    for group in groups:
        for name in group.devices:
            fields = combined.setdefault(name, {})
            for key, value in group.content.model_dump(exclude_unset=True).items():
                if key in ("notes", "figures"):
                    fields.setdefault(key, []).extend(value)
                elif key in fields:
                    raise ValueError(f"{name}: duplicate presentation field {key}")
                else:
                    fields[key] = value
                ####
            ####
        ####
    ####
    return {name: DevicePresentation.model_validate(fields) for name, fields in combined.items()}
####
