"""Generate calibration evidence and isolated sensitivity checks without changing profiles."""

from collections.abc import Iterator
from math import pi
from typing import Literal, Self

import numpy as np
from pydantic import Field, PositiveFloat, model_validator

from imu_error_model import AxisCalibration, AxisConfig, ImuConfig, characterize_imu_error_process
from imu_catalog import catalog
from imu_error_model.distortions import apply_distortions
from imu_catalog.quantities import Specification
from imu_error_model.thermal import ThermalState
from research.intake import Register, SourceRecord, Text, Url, read_register
from research.records import Record, decode, manifest
from research.units import normalize


class Reading(Record):
    """Exactly one literal, original published field, or named register observation."""

    source: Text
    channel: Literal["Gyro", "Accel", "Both", "Triad", "Mount"]
    quantity: Text
    unit: Literal["ppm", "ppm FS", "%", "% FS", "µrad", "mrad", "°", "ppm/g"]
    condition: Text
    note: Text
    definition_url: Url | None = None
    parameter: Text | None = None
    register_source: Text | None = None
    published: str | None = Field(default=None, pattern=r"^(original\.calibration\.)?[a-z_]+$")
    value: PositiveFloat | None = None

    @model_validator(mode="after")
    def check_origin(self) -> Self:
        if sum(x is not None for x in (self.value, self.published, self.parameter)) != 1:
            raise ValueError("Choose one calibration origin")
        ####
        if bool(self.parameter) != bool(self.register_source):
            raise ValueError("A register field needs a source ID")
        ####
        return self
    ####


    def resolve(self, name: str, profile: str, register: Register) -> float:
        if self.value is not None:
            return self.value
        ####
        if self.published:
            device = catalog[name]
            spec = device.estimates[profile].published or device.published
            if not spec:
                raise ValueError(f"Missing published calibration for {name}")
            ####
            fields = spec.model_dump()
            for key in self.published.split("."):
                fields = fields[key]
            ####
            expected_unit = {"ppm": "ppm", "urad": "µrad", "mrad": "mrad", "fs": "ppm FS"}
            if expected_unit[self.published.split("_")[-1]] != self.unit or not isinstance(fields, (int, float)):
                raise ValueError(f"Wrong calibration field or units for {name}/{self.published}")
            ####
            return float(fields)
        ####
        (label,) = (k for k, d in register.matches.items() if d == name)
        (item,) = (
            r for r in register.devices[label] if r.source_id == self.register_source and r.parameter == self.parameter
        )
        if (
            not isinstance(item.value, (int, float))
            or isinstance(item.value, bool)
            or (item.normalized != normalize(item.parameter, item.value, self.unit))
        ):
            raise ValueError(f"Wrong register value or unit for {name}/{item.parameter}")
        ####
        return float(item.value)
    ####
####


class Group(Record):
    applies_to: dict[Text, tuple[Text, ...]] = Field(min_length=1)
    readings: tuple[Reading, ...] = Field(min_length=1)
####


class CalibrationInputs(Record):
    schema_version: Literal[1]
    sources: dict[str, SourceRecord]
    notes: dict[str, Text]
    groups: tuple[Group, ...] = Field(min_length=1)

    @classmethod
    def read(cls) -> Self:
        return cls.model_validate(decode(manifest().datasets["evidence.calibration_inputs"].file.read_bytes()))
    ####


    def assignments(self) -> Iterator[tuple[str, str, int]]:
        """Yield each exact device, profile and index into the calibration groups."""
        seen = set()
        for index, group in enumerate(self.groups):
            for name, profiles in group.applies_to.items():
                if not profiles or name not in catalog:
                    raise ValueError(f"Missing calibration target {name}")
                ####
                for key in profiles:
                    if (name, key) in seen or key not in catalog[name].estimates:
                        raise ValueError(f"Invalid or repeated calibration assignment for {name}/{key}")
                    ####
                    seen.add((name, key))
                    yield name, key, index
                ####
            ####
        ####
    ####
####


class CalibrationRow(Specification):
    channel: str
    quantity: str
    value: float
    unit: str
    condition: str
    candidate_field: str | None = None
    disposition: str = "Other calibration term"
    interpretation: str
    definition_url: str | None = None
    trial_gain_sigma: float | None = None
    trial_x_rate_std_si: float | None = None
    trial_y_per_x: float | None = None
    source: str
    url: str
    normalized: float
    normalized_unit: str
    negative_error: float | None = None
    positive_error: float | None = None
    stimulus: str | None = None
    error_unit: str | None = None

    @model_validator(mode="after")
    def check_conversion(self) -> Self:
        result = normalize(self.quantity, self.value, self.unit)
        if (self.normalized, self.normalized_unit) != (result.value, result.unit):
            raise ValueError("Calibration conversion disagrees with the reported value")
        ####
        return self
    ####
####


def sensitivity(channel: str, gain: float) -> dict:
    """Isolate each sign at +1 g or +1 degree/s using the production rate transform."""
    gyro = channel == "Gyro"
    rate = np.array([pi / 180 if gyro else 9.80665, 0.0, 0.0])
    errors = []
    for value in (-gain, gain):
        measured = apply_distortions(rate, AxisConfig(scale_factor=value), ThermalState())
        errors.append(float(measured[0] - rate[0]))
    ####
    return dict(
        error_unit="rad/s" if gyro else "m/s²",
        negative_error=errors[0],
        positive_error=errors[1],
        stimulus="1 °/s" if gyro else "1 g",
    )
####


def assess(channel: str, quantity: str, magnitude: float) -> dict:
    """Keep hypothesis checks separate from hardware settings and original specifications."""
    if quantity in {"Non-orthogonality", "Axis to axis", "Orthogonality"}:
        # Only one pair is perturbed. Reversing the departure reverses the leakage.
        projection = AxisCalibration(nonorthogonality_rad=(magnitude, 0, 0)).projection()
        return dict(
            candidate_field="nonorthogonality_rad",
            disposition="Sensitivity only",
            trial_y_per_x=float(projection[1, 0]),
        )
    ####
    if quantity in {"Linearity", "Linearity error", "Nonlinearity"}:
        return dict(candidate_field="quadratic_factor, cubic_factor", disposition="Insufficient signed data")
    ####
    if quantity != "Scale repeatability":
        if quantity in {"Scale limit", "Scale accuracy", "Scale error", "Scale over temperature"}:
            return dict(candidate_field="scale_factor_std", disposition="Different statistic")
        ####
        return {}
    ####
    # Upper allocation experiment only. Never merge these inputs into a device profile.
    gyro = channel == "Gyro"
    trial = AxisConfig(calibration=AxisCalibration(scale_factor_std=magnitude))
    rate = [pi / 180 if gyro else 9.80665, 0.0, 0.0]
    estimate = characterize_imu_error_process(
        ImuConfig(gyroscope=trial) if gyro else ImuConfig(accelerometer=trial),
        dt=1.0,
        nominal_angular_rate=rate if gyro else None,
        nominal_acceleration=None if gyro else rate,
    )
    process = estimate.gyroscope if gyro else estimate.accelerometer
    return dict(
        candidate_field="scale_factor_std",
        disposition="Sensitivity only",
        trial_gain_sigma=magnitude,
        trial_x_rate_std_si=float(np.sqrt(process.persistent.prior_bias_covariance[0, 0])),
    )
####


def evaluate(
    reading: Reading, name: str, profile: str, inputs: CalibrationInputs, register: Register
) -> CalibrationRow:
    value = reading.resolve(name, profile, register)
    result = normalize(reading.quantity, value, reading.unit)
    if not isinstance(result.value, float) or not result.unit:
        raise ValueError("A calibration reading needs a scalar conversion")
    ####
    source = inputs.sources[reading.source]
    if not source.title:
        raise ValueError("Missing calibration citation")
    ####
    gain = reading.quantity in {"Scale repeatability", "Scale accuracy", "Scale error"}
    return CalibrationRow(
        channel=reading.channel,
        quantity=reading.quantity,
        value=value,
        unit=reading.unit,
        condition=reading.condition,
        interpretation=inputs.notes[reading.note],
        definition_url=reading.definition_url,
        source=source.title,
        url=source.url,
        normalized=result.value,
        normalized_unit=result.unit,
        **assess(reading.channel, reading.quantity, result.value),
        **(sensitivity(reading.channel, result.value) if gain else {}),
    )
####


def qualification(register: Register | None = None) -> dict[str, dict[str, list[CalibrationRow]]]:
    """Index calibration checks first by exact hardware identity, then by explicit profile."""
    inputs = CalibrationInputs.read()
    register = register or read_register("evidence.register")
    rows: dict[str, dict[str, list[CalibrationRow]]] = {}
    for name, key, index in inputs.assignments():
        rows.setdefault(name, {})[key] = [
            evaluate(r, name, key, inputs, register) for r in inputs.groups[index].readings
        ]
    ####
    return {
        d.name: {k: rows[d.name][k] for k in d.estimates if k in rows[d.name]}
        for d in catalog.devices()
        if d.name in rows
    }
####


def calibration_records() -> Iterator[dict[str, object]]:
    """Yield named calibration fields with the exact device and profile they apply to."""
    for device_id, entries in qualification().items():
        for label, checks in entries.items():
            for row in checks:
                yield dict(device=device_id, profile=label, **row.model_dump(mode="json"))
            ####
        ####
    ####
####


if __name__ == "__main__":
    from research.tables import location, serialize

    location("calibration").parent.mkdir(parents=True, exist_ok=True)
    location("calibration").write_bytes(serialize("calibration", calibration_records()))
####
