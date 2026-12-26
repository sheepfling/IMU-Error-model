"""Compatibility exports. New code can import imu_error_model.catalogs.presentation."""

from .catalogs.presentation import (
    DevicePresentation,
    DocumentFigure,
    ReaderNote,
    PresentationGroup as PresentationGroup,
    packaged_presentations as packaged_presentations,
)

__all__ = [
    "DevicePresentation",
    "DocumentFigure",
    "ReaderNote",
]
