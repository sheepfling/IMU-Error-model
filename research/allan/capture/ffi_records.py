"""Validate the two unassigned HG1930 figures before selecting Allan ordinates."""

from collections.abc import Sequence
from typing import Annotated, Final, Literal, NamedTuple, Self, TypeAlias

import numpy as np
from pydantic import ConfigDict, Field, StrictBool, StrictFloat, StrictInt, model_validator

from research.records import Record

__all__ = ["FFI", "Figure", "Reading", "channels"]

FFI: Final = "010b9ed039595733f15427d76fdb3c329cef03c31613b26a5c1be0bdd7553ddb"
_Positive: TypeAlias = Annotated[StrictFloat, Field(gt=0)]
_Path: TypeAlias = Annotated[tuple[tuple[_Positive, _Positive], ...], Field(min_length=1)]


class Reading(NamedTuple):
    """An archived row. The zero-based index identifies an observed point on the printed axis."""

    quarter_decade: int
    axis: str
    point_index: int
    tau_s: float
    deviation_si: float
####


class _Series(Record):
    """Immutable source coordinates. Paths can double back, so retain their original order."""

    X: _Path = Field(description="X axis, in the figure's time and deviation units")
    Y: _Path = Field(description="Y axis, in the figure's time and deviation units")
    Z: _Path = Field(description="Z axis, in the figure's time and deviation units")
####


class Figure(Record):
    """Project the shared trace archive into the fields used by the FFI calculation."""

    # Rendering metadata (path IDs, frame, stroke widths) stays in the original trace.
    model_config = ConfigDict(extra="ignore", validate_default=True)
    device: Literal["hg1930"] = Field(description="Family under test, with no identified suffix")
    edition: Literal["FFI 2014/01970"] = Field(description="Source edition")
    url: str = Field(min_length=1, description="Original report URL")
    sha256: str = Field(description="Digest of the reviewed edition")
    figure: str = Field(description="Printed figure number")
    pdf_page: StrictInt = Field(description="One-based PDF page")
    channel: Literal["Gyroscope", "Accelerometer"] = Field(description="Sensor on this figure")
    pre_sum_s: StrictFloat = Field(description="Source pre-summing period in seconds")
    log_axes: StrictBool = Field(description="Both plotted axes use logarithmic scales")
    x_unit: str = Field(description="Printed averaging time unit")
    unit: str = Field(description="Printed deviation unit")
    series: _Series = Field(description="Deviation readings, by source axis")

    @model_validator(mode="after")
    def check_source(self) -> Self:
        """Reject a changed source, time base or scale before numerical conversion."""
        if self.sha256 != FFI or self.pre_sum_s != 1 or not self.log_axes:
            raise ValueError("Unexpected FFI edition, pre-summing or plot scale")
        ####
        expected = ("3.156", 119, "h", "°/h") if self.channel == "Gyroscope" else ("3.143", 111, "s", "m/s²")
        if (self.figure, self.pdf_page, self.x_unit, self.unit) != expected:
            raise ValueError("FFI figure or units do not match this sensor")
        ####
        return self
    ####

    def selected(self) -> tuple[Reading, ...]:
        """Return one actual point per occupied quarter decade and axis, sorted by bin then axis.

        Convert printed gyro hours and degrees per hour to seconds and radians per second.
        Acceleration is already in SI units. Break ties by source index, without interpolation.
        """
        readings: list[Reading] = []
        for axis, path in (("X", self.series.X), ("Y", self.series.Y), ("Z", self.series.Z)):
            times, values = np.array(path).T
            if self.channel == "Gyroscope":
                times *= 3600
                values = np.deg2rad(values) / 3600
            ####
            log_time = np.log10(times)
            for i in range(15):
                ids = np.flatnonzero((log_time >= i / 4) & (log_time < (i + 1) / 4))
                if len(ids):
                    j = int(ids[np.argmin(abs(log_time[ids] - (i + 0.5) / 4))])
                    readings.append(Reading(i, axis, j, float(times[j]), float(values[j])))
                ####
            ####
        ####
        return tuple(sorted(readings))
    ####
####


def channels(figures: Sequence[object]) -> dict[str, Figure]:
    """Map the two lowercase channel names to validated figures, preserving source order."""
    panels = [Figure.model_validate(raw) for raw in figures]
    by_name = {p.channel.lower(): p for p in panels}
    if len(panels) != 2 or set(by_name) != {"gyroscope", "accelerometer"}:
        raise ValueError("Expected one FFI figure per sensor")
    ####
    return by_name
####
