"""Dimension-specific quantities and evidence for characterizing a device."""

from enum import StrEnum
from math import pi
from typing import Annotated, Generic, Literal, Self, TypeVar

from numpy.random import Generator
from pydantic import BaseModel, ConfigDict, Field, StrictFloat, model_validator

from imu_error_model.config import ProfileSource


__all__ = [
    "Acceleration",
    "AccelerationUnit",
    "AccelerationEstimate",
    "AccelerationNoise",
    "AccelerationNoiseUnit",
    "AccelerationNoiseEstimate",
    "AngularRate",
    "AngularRateUnit",
    "AngularRateEstimate",
    "AngularRateNoise",
    "AngularRateNoiseUnit",
    "AngularRateNoiseEstimate",
    "Angle",
    "AngleUnit",
    "AngleEstimate",
    "Duration",
    "DurationUnit",
    "DurationEstimate",
    "Fraction",
    "FractionUnit",
    "FractionEstimate",
    "Evidence",
    "EvidenceKind",
    "Fixed",
    "Uniform",
    "Triangular",
    "Gaussian",
    "Unknown",
    "Distribution",
    "Bounds",
    "ParameterEstimate",
    "Quantity",
]


class Specification(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False, validate_default=True)
####


class EvidenceKind(StrEnum):
    PUBLISHED = "published"
    REPORTED = "reported"
    MEASURED = "measured"
    DERIVED = "derived"
    ASSUMED = "assumed"
    PROXY = "proxy"
    UNKNOWN = "unknown"
    ESTIMATE = "estimate"
    UNSPECIFIED = "unspecified"
####


class Evidence(Specification):
    kind: EvidenceKind
    sources: tuple[ProfileSource, ...] = ()
    rationale: str | None = None
####


class EngineeringUnit(StrEnum):
    """Each distinct unit label has exactly one SI multiplier."""

    @property
    def si_factor(self) -> float:
        return _SI[self]
    ####
####


class AccelerationUnit(EngineeringUnit):
    SI = "m/s²"
    G = "g"
    MG = "mg"
    UG = "µg"
####


class AngularRateUnit(EngineeringUnit):
    SI = "rad/s"
    DEG_PER_SEC = "°/s"
    DEG_PER_HOUR = "°/h"
####


class AccelerationNoiseUnit(EngineeringUnit):
    SI = "m/s²/√Hz"
    UG_ROOT_HZ = "µg/√Hz"
####


class AngularRateNoiseUnit(EngineeringUnit):
    SI = "rad/s/√Hz"
    DEG_PER_SEC_ROOT_HZ = "°/s/√Hz"
####


class DurationUnit(EngineeringUnit):
    SECOND = "s"
####


class FractionUnit(EngineeringUnit):
    FRACTION = "fraction"
    PPM = "ppm"
    PERCENT = "%"
####


class AngleUnit(EngineeringUnit):
    RADIAN = "rad"
    DEGREE = "°"
####


_SI = {
    AccelerationUnit.SI: 1., AccelerationUnit.G: 9.80665, AccelerationUnit.MG: .00980665,
    AccelerationUnit.UG: 9.80665e-6, AccelerationNoiseUnit.SI: 1., AccelerationNoiseUnit.UG_ROOT_HZ: 9.80665e-6,
    AngularRateUnit.SI: 1., AngularRateUnit.DEG_PER_SEC: pi / 180, AngularRateUnit.DEG_PER_HOUR: pi / 648000,
    AngularRateNoiseUnit.SI: 1., AngularRateNoiseUnit.DEG_PER_SEC_ROOT_HZ: pi / 180,
    DurationUnit.SECOND: 1., FractionUnit.FRACTION: 1., FractionUnit.PPM: 1e-6, FractionUnit.PERCENT: .01,
    AngleUnit.RADIAN: 1., AngleUnit.DEGREE: pi / 180,
}

U = TypeVar("U", bound=EngineeringUnit)


class Quantity(Specification, Generic[U]):
    value: StrictFloat
    unit: U

    @property
    def si(self) -> float:
        return self.value * self.unit.si_factor
    ####
####


Acceleration = Quantity[AccelerationUnit]
AngularRate = Quantity[AngularRateUnit]
AccelerationNoise = Quantity[AccelerationNoiseUnit]
AngularRateNoise = Quantity[AngularRateNoiseUnit]
Duration = Quantity[DurationUnit]
Fraction = Quantity[FractionUnit]
Angle = Quantity[AngleUnit]


class Bounds(Specification):
    minimum: StrictFloat
    maximum: StrictFloat

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.minimum >= self.maximum:
            raise ValueError("minimum must be less than maximum")
        ####
        return self
    ####
####


class Fixed(Specification):
    kind: Literal["fixed"] = "fixed"
    value: StrictFloat
####


class Triangular(Bounds):
    kind: Literal["triangular"] = "triangular"
    mode: StrictFloat

    @model_validator(mode="after")
    def mode_in_range(self) -> Self:
        if not self.minimum <= self.mode <= self.maximum:
            raise ValueError("mode must lie within the triangular support")
        ####
        return self
    ####
####


class Uniform(Bounds):
    kind: Literal["uniform"] = "uniform"
####


class Gaussian(Specification):
    kind: Literal["gaussian"] = "gaussian"
    mean: StrictFloat
    std: StrictFloat = Field(gt=0)
####


class Unknown(Specification):
    """No estimate. The simulator retains the explicit baseline setting."""

    kind: Literal["unknown"] = "unknown"
####


Distribution = Annotated[Fixed | Triangular | Gaussian | Uniform | Unknown, Field(discriminator="kind")]


class ParameterEstimate(Specification, Generic[U]):
    unit: U
    distribution: Distribution
    evidence: Evidence
    description: str = ""
    exploration: Bounds | None = None

    @property
    def nominal(self) -> float | None:
        law = self.distribution
        if isinstance(law, Unknown):
            return None
        ####
        if isinstance(law, Fixed):
            return law.value
        ####
        if isinstance(law, Gaussian):
            return law.mean
        ####
        if isinstance(law, Triangular):
            return law.mode
        ####
        return law.minimum / 2 + law.maximum / 2
    ####

    @model_validator(mode="after")
    def check_evidence(self) -> Self:
        if isinstance(self.distribution, Unknown) != (self.evidence.kind == EvidenceKind.UNKNOWN):
            raise ValueError("unknown values require unknown evidence and vice versa")
        ####
        if self.exploration is not None:
            if self.nominal is None or not self.exploration.minimum <= self.nominal <= self.exploration.maximum:
                raise ValueError("exploration bounds must contain the nominal value")
            ####
        ####
        return self
    ####

    def draw(self, rng: Generator | None) -> float | None:
        """Values are in declared units. Exploration bounds never truncate a law."""
        law = self.distribution
        if rng is None or isinstance(law, (Fixed, Unknown)):
            return self.nominal
        ####
        if isinstance(law, Gaussian):
            return float(rng.normal(law.mean, law.std))
        ####
        if isinstance(law, Uniform):
            return float(rng.uniform(law.minimum, law.maximum))
        ####
        return float(rng.triangular(law.minimum, law.mode, law.maximum))
    ####
####


AccelerationEstimate = ParameterEstimate[AccelerationUnit]
AngularRateEstimate = ParameterEstimate[AngularRateUnit]
AccelerationNoiseEstimate = ParameterEstimate[AccelerationNoiseUnit]
AngularRateNoiseEstimate = ParameterEstimate[AngularRateNoiseUnit]
DurationEstimate = ParameterEstimate[DurationUnit]
FractionEstimate = ParameterEstimate[FractionUnit]
AngleEstimate = ParameterEstimate[AngleUnit]
