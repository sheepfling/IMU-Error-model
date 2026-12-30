"""Normalized observations from stationary field studies, retaining the original source labels."""

from math import isclose
from typing import Annotated, Literal, Self, TypeAlias, get_args

from pydantic import ConfigDict, Field, JsonValue, PositiveFloat, PositiveInt, model_validator

from research.records import Record
from .independent import EVENT_TIMES, ROWS, STREAMS

__all__ = [
    "Calibration", "CalibrationFiles", "Coefficient", "EventPanel", "FieldData", "LagPanel", "Stream",
    "Support", "SystemResult", "coefficient_unit",
]

Coefficient: TypeAlias = Literal[
    "accelerometer_noise_density", "accelerometer_random_walk", "gyroscope_noise_density", "gyroscope_random_walk"
]
_Digest: TypeAlias = Annotated[str, Field(pattern="^[0-9a-f]{64}$")]
_Series: TypeAlias = dict[str, dict[str, tuple[PositiveFloat, ...]]]


class _Source(Record):
    """Frozen normalized records. Original unmodeled source annotations remain JSON."""

    model_config = ConfigDict(validate_default=True)
####


class LagPanel(_Source):
    """Signed HG1700 lag observations, with the published time constant kept separately."""

    sha256: _Digest
    figure: str
    family: Literal["hg1700"]
    device: None
    url: str
    page: PositiveInt
    sensor: Literal["gyro", "accel"]
    axis: Literal["Z"]
    condition: str
    lag_s: tuple[float, ...] = Field(description="Signed lag in seconds, in printed order.")
    stroke_low: tuple[float, ...]
    stroke_high: tuple[float, ...]
    record_s: PositiveInt
    reported_correlation_s: PositiveFloat
    approximate_error_printed: str

    @model_validator(mode="after")
    def check_strokes(self) -> Self:
        if any(a >= b for a, b in zip(self.lag_s, self.lag_s[1:])):
            raise ValueError("Out-of-order autocorrelation sample")
        ####
        if not self.lag_s or not self.lag_s[0] < 0 < self.lag_s[-1]:
            raise ValueError("Expected both signs of lag")
        ####
        for t, low, high in zip(self.lag_s, self.stroke_low, self.stroke_high, strict=True):
            if abs(t) > self.record_s or low > high:
                raise ValueError("Invalid lag or reversed stroke")
            ####
        ####
        return self
    ####
####


class Support(_Source):
    """Original one-based CSV vertices supporting the two variance constraints."""

    rows: tuple[PositiveInt, ...]
    tau_s: tuple[PositiveFloat, ...]
    deviation_si: tuple[PositiveFloat, ...]

    @model_validator(mode="after")
    def check_grid(self) -> Self:
        if not self.rows or self.rows[0] != 1 or tuple(sorted(set(self.rows))) != self.rows:
            raise ValueError("Invalid support row order")
        ####
        if len(self.rows) != len(self.deviation_si) or self.tau_s != tuple(i * 0.1 for i in self.rows):
            raise ValueError("Support times and deviations must match the retained CSV rows")
        ####
        return self
    ####
####


def _check_series(values: _Series, count: int) -> None:
    """Require one value per time for each of the six named axes."""
    if values.keys() != {"gyro", "accel"}:
        raise ValueError("Both sensor channels are required")
    ####
    for traces in values.values():
        if traces.keys() != set("XYZ") or any(len(v) != count for v in traces.values()):
            raise ValueError("Expected three complete axis traces per channel")
        ####
    ####
####


class EventPanel(_Source):
    """Whole-second deviations for timing and testing the candidate level change."""

    tau_s: tuple[PositiveInt, ...]
    deviation_si: _Series

    @model_validator(mode="after")
    def check_grid(self) -> Self:
        if self.tau_s != EVENT_TIMES:
            raise ValueError("Unexpected event panel times")
        ####
        _check_series(self.deviation_si, len(self.tau_s))
        return self
    ####
####


class _Citation(_Source):
    """The printed label and revision travel with each set of calibration settings."""

    edition: str
    url: str
    sha256: _Digest
    devices: tuple[str, ...]
    family: str | None = None
    stream: str
    kind: Literal["setup", "fit", "update"]
    quantity: str
    axes: Literal["XYZ"]
    sensor: Literal["gyro"]
    unit: Literal["s", "rad/s/√Hz"]
    locator: str
    condition: str
    printed: str
####


class _Acquisition(_Source):
    """Text transcribed from the recording configuration, preserving the original formatting."""

    imu_topic: str
    imu_rate: str
    measure_rate: str
    sequence_time: str
####


class _Coefficients(_Source):
    """Keep printed coefficients intact, including the precision of the originally supplied values."""

    accelerometer_noise_density: str
    accelerometer_random_walk: str
    gyroscope_noise_density: str
    gyroscope_random_walk: str
    rostopic: str
    update_rate: str

    def value(self, name: Coefficient) -> float:
        """Read the named coefficient in this edition's original units."""
        match name:
            case "accelerometer_noise_density":
                return float(self.accelerometer_noise_density)
            case "accelerometer_random_walk":
                return float(self.accelerometer_random_walk)
            case "gyroscope_noise_density":
                return float(self.gyroscope_noise_density)
            case "gyroscope_random_walk":
                return float(self.gyroscope_random_walk)
        ####
    ####
####


class _SetupFile(_Citation):
    """Acquisition settings, including requested sequence length in seconds."""

    fields: _Acquisition
####


class _FitFile(_Citation):
    """One edition of the coefficients deposited with a stream."""

    fields: _Coefficients
####


class CalibrationFiles(_Source):
    """A source configuration, its fitted settings and an optional later SI revision."""

    setup: _SetupFile
    fit: _FitFile
    update: _FitFile | None = None

    @model_validator(mode="after")
    def check_editions(self) -> Self:
        """Reject cross-device joins and changes to the raw and SI topic mapping."""
        setup, fit = self.setup, self.fit
        source = setup.fields
        if setup.kind != "setup" or setup.unit != "s" or setup.printed != source.sequence_time:
            raise ValueError("Inconsistent requested sequence length")
        ####
        if int(source.imu_rate) != int(source.measure_rate) or source.imu_topic != fit.fields.rostopic:
            raise ValueError("Different release or inconsistent stream timing")
        ####
        for kind, file in (("fit", fit), ("update", self.update)):
            if file is None:
                continue
            ####
            if (
                file.kind != kind or file.unit != "rad/s/√Hz"
                or (file.stream, file.devices, file.family) != (setup.stream, setup.devices, setup.family)
                or float(file.fields.update_rate) != int(source.measure_rate)
                or file.printed != file.fields.gyroscope_noise_density
            ):
                raise ValueError("Inconsistent calibration file or citation")
            ####
        ####
        if (self.update is not None) != (setup.stream == "livox"):
            raise ValueError("Incomplete or unexpected calibration revision")
        ####
        if self.update is not None and (
            source.imu_topic != "/gt_box/livox/imu"
            or self.update.fields.rostopic != "/gt_box/livox/imu_si_compliant"
        ):
            raise ValueError("Review Livox raw and SI topic mappings")
        ####
        return self
    ####
####


def coefficient_unit(name: Coefficient, *, in_g: bool = False) -> str:
    """Return the coefficient unit, distinguishing white noise from bias diffusion."""
    quantity = "(rad/s)" if name.startswith("gyro") else "g" if in_g else "(m/s²)"
    divisor = "√Hz" if name.endswith("density") else "√s"
    return f"{quantity}/{divisor}"
####


class Calibration(_Source):
    """Published axis maximum, per-axis reconstruction and any later software setting."""

    stream: str
    field: Coefficient
    conditional_scale: bool
    original_to_si: PositiveFloat
    converted_original_si: PositiveFloat
    reconstructed_axes: dict[str, PositiveFloat]
    reconstructed_axes_si: dict[str, PositiveFloat]
    reported_unit: str
    si_unit: str
    reported: PositiveFloat
    later_setting: PositiveFloat | None
    later_unit: str | None
    fit_sha256: _Digest
    later_sha256: _Digest | None

    @model_validator(mode="after")
    def check_conversion(self) -> Self:
        if self.reconstructed_axes.keys() != set("XYZ") or self.reconstructed_axes_si.keys() != set("XYZ"):
            raise ValueError("Incomplete calibration axes")
        ####
        # Published calibration files round the maximum across the three regressions.
        if not isclose(max(self.reconstructed_axes.values()), self.reported, rel_tol=1e-7):
            raise ValueError("Cannot reproduce the deposited calibration")
        ####
        if not isclose(self.reported * self.original_to_si, self.converted_original_si, rel_tol=1e-14):
            raise ValueError("Inconsistent SI calibration")
        ####
        for name, source in self.reconstructed_axes.items():
            if not isclose(source * self.original_to_si, self.reconstructed_axes_si[name], rel_tol=1e-14):
                raise ValueError("Inconsistent SI axis conversion")
            ####
        ####
        in_g = self.stream == "livox" and self.field.startswith("accelerometer")
        if (
            self.conditional_scale != in_g
            or self.reported_unit != coefficient_unit(self.field, in_g=in_g)
            or self.si_unit != coefficient_unit(self.field)
            or self.later_unit != (self.si_unit if self.stream == "livox" else None)
        ):
            raise ValueError("Inconsistent reported or SI coefficient units")
        ####
        return self
    ####
####


class Stream(_Source):
    """One acquisition with original Allan times, a denser event panel and sparse constraint vertices."""

    devices: tuple[str, ...]
    family: str | None
    conditions: dict[str, str]
    stream: str
    event_panel: EventPanel
    white_walk_support: dict[str, dict[str, Support]]
    source_count: PositiveInt
    url: str
    sha256: _Digest
    setup_sha256: _Digest
    files: CalibrationFiles
    sample_hz: PositiveInt
    acceleration_scale: PositiveFloat
    sequence_setting_s: PositiveInt = Field(description="Configured sequence length, independent of observation duration.")
    record_s: None = Field(description="No elapsed recording duration was established in these studies.")
    tau_s: tuple[PositiveFloat, ...]
    deviation_si: _Series
    parameters: tuple[Calibration, ...]

    @model_validator(mode="after")
    def check_stream(self) -> Self:
        if self.tau_s != tuple(i * 0.1 for i in ROWS):
            raise ValueError("Changed CSV sample selection")
        ####
        _check_series(self.deviation_si, len(self.tau_s))
        if self.white_walk_support.keys() != self.deviation_si.keys() or self.conditions.keys() != self.deviation_si.keys():
            raise ValueError("Incomplete source channels")
        ####
        for axes in self.white_walk_support.values():
            if axes.keys() != set("XYZ") or any(trace.rows[-1] != self.source_count for trace in axes.values()):
                raise ValueError("Missing axis or last support vertex")
            ####
        ####
        required = set(get_args(Coefficient))
        if len(self.parameters) != len(required) or {p.field for p in self.parameters} != required:
            raise ValueError("Missing or duplicate calibration coefficient")
        ####
        setup, fit, update = self.files.setup, self.files.fit, self.files.update
        if (
            (self.stream, self.devices, self.family) != (setup.stream, setup.devices, setup.family)
            or self.setup_sha256 != setup.sha256 or self.sample_hz != int(setup.fields.measure_rate)
            or self.sequence_setting_s != int(setup.fields.sequence_time)
        ):
            raise ValueError("Mismatched acquisition configuration")
        ####
        for p in self.parameters:
            if (
                p.stream != self.stream or p.fit_sha256 != fit.sha256
                or p.reported != fit.fields.value(p.field)
                or p.original_to_si != (self.acceleration_scale if p.conditional_scale else 1.0)
                or p.later_sha256 != (update.sha256 if update else None)
                or p.later_setting != (update.fields.value(p.field) if update else None)
            ):
                raise ValueError("Mismatched stream or calibration edition")
            ####
        ####
        return self
    ####
####


class SystemResult(_Source):
    """Combined navigation result in meters. Only the system citation is eligible for display."""

    edition: str
    url: str
    sha256: _Digest
    devices: tuple[str, ...]
    sensor: str
    axes: str
    quantity: str
    unit: Literal["m"]
    printed: str
    locator: str
    page: PositiveInt
    figure: str
    condition: str
    imu_rate_hz: PositiveInt
    tracker_rate_hz: PositiveInt
    system_error_m: tuple[int, int, int]
    system_order: tuple[Literal["east/west"], Literal["north/south"], Literal["horizontal"]]
    crops_pt: dict[str, tuple[int, int, int, int]]
####


class FieldData(_Source):
    """Normalized lag panels and stationary streams, with unrelated system results kept as citations."""

    nassar: tuple[LagPanel, ...]
    boxi: dict[str, Stream]
    study_context: tuple[dict[str, JsonValue], ...]
    system_only: tuple[SystemResult, ...]

    @model_validator(mode="after")
    def check_identity(self) -> Self:
        if len(self.nassar) != 2 or {p.sensor for p in self.nassar} != {"gyro", "accel"}:
            raise ValueError("Expected the two unassigned HG1700 Z panels")
        ####
        if set(self.boxi) != set(STREAMS) or any(k != v.stream for k, v in self.boxi.items()):
            raise ValueError("Unrecognized or misplaced calibration stream")
        ####
        return self
    ####
####
