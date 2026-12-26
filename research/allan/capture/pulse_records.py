"""Source coordinates shared by the Pulse readers, visibility check and fitting workflow."""

from typing import NamedTuple

from pydantic import BaseModel, ConfigDict


class CalibrationTick(NamedTuple):
    """One published coordinate and the corresponding time or deviation."""

    pixel: int
    value: int | float
####


class LogTicks(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    x_px_seconds: tuple[CalibrationTick, CalibrationTick]
    y_px_value: tuple[CalibrationTick, CalibrationTick]
    reading_tolerance_px: int
####


class JointReading(NamedTuple):
    """The three mean-curve ordinates visible at one source column."""

    column: int
    x_mean: float
    y_mean: float
    z_mean: float
####


class PulseFigure(BaseModel):
    model_config = ConfigDict(extra="forbid")
    devices: list[str]
    sensor: str
    sha256: str
    tau_s: list[float]
    values: dict[str, list[float]]

    condition: str
    unit: str

    image_url: str
    edition: str
    log_ticks: LogTicks
    pixels: list[JointReading]
####


class Frame(NamedTuple):
    """Original image coordinates measured from the upper left."""

    left: int
    top: int
    right: int
    bottom: int
####


class Clip(BaseModel):
    """Read just the geometric and provenance fields from the shared clip register."""

    source: str
    file: str
    unit: str
    devices: list[str]
    sensor: str
    frame_px: Frame
    log_ticks: LogTicks
####


class Pixel(NamedTuple):
    column: int
    ordinate: float
####


class Endpoint(NamedTuple):
    column: int
    ordinate: float | None
    score: int
####


class EndpointAxis(BaseModel):
    samples: list[Endpoint]
####


class EndpointCheck(BaseModel):
    sha256: str
    axes: dict[str, EndpointAxis]
####


class JointCheck(BaseModel):
    sha256: str
    pixels: list[JointReading]
####
