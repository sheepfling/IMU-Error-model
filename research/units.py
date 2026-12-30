"""One conversion table for source observations and reviewed model inputs.

Conversion preserves the original observable. A VRW expressed per square
root second and an ASD have compatible dimensions but different provenance.
Only the selected input check can assign a coefficient to a model.
"""

from collections.abc import Sequence
from math import isfinite, radians, sqrt
from typing import Literal, NamedTuple

from pydantic import StrictFloat, StrictInt

from .records import Record

G = 9.80665
DEG = radians(1.0)
Numeric = StrictFloat | StrictInt
Reading = bool | str | Numeric | tuple[Numeric, ...] | None


class Conversion(NamedTuple):
    unit: str
    multiplier: float = 1.0
    offset: float = 0.0
####


# Register spellings are kept intact in the original observations.
UNITS = {
    "°/√h": Conversion("rad/s/√Hz", DEG / 60),
    "m/s/√h": Conversion("m/s²/√Hz", 1 / 60),
    "ft/s/√h": Conversion("m/s²/√Hz", 0.3048 / 60),
    "rad/s/√Hz": Conversion("rad/s/√Hz"),
    "°/s/√Hz": Conversion("rad/s/√Hz", DEG),
    "°/h/√Hz": Conversion("rad/s/√Hz", DEG / 3600),
    "m°/s/√Hz": Conversion("rad/s/√Hz", DEG / 1000),
    "°/h at 1 s": Conversion("rad/s/√Hz", DEG / 3600),
    "m/s/h at 1 s": Conversion("m/s²/√Hz", 1 / 3600),
    "m/s²/√Hz": Conversion("m/s²/√Hz"),
    "µm/s²/√Hz": Conversion("m/s²/√Hz", 1e-6),
    "µg/√Hz": Conversion("m/s²/√Hz", G * 1e-6),
    "rad/s²/√Hz": Conversion("rad/s/√s"),
    "m/s³/√Hz": Conversion("m/s²/√s"),
    "rad/s/√s": Conversion("rad/s/√s"),
    "m/s²/√s": Conversion("m/s²/√s"),
    "°/h": Conversion("rad/s", DEG / 3600),
    "°/s": Conversion("rad/s", DEG),
    "rad/s": Conversion("rad/s"),
    "m/s²": Conversion("m/s²"),
    "g": Conversion("m/s²", G),
    "µg": Conversion("m/s²", G * 1e-6),
    "mg": Conversion("m/s²", G * 1e-3),
    "mGal": Conversion("m/s²", 1e-5),
    "µm/s²": Conversion("m/s²", 1e-6),
    "ppm": Conversion("fraction", 1e-6),
    "ppm FS": Conversion("fraction", 1e-6),
    "%": Conversion("fraction", 0.01),
    "% FS": Conversion("fraction", 0.01),
    "ppm/g": Conversion("fraction per m/s²", 1e-6 / G),
    "µrad": Conversion("rad", 1e-6),
    "mrad": Conversion("rad", 1e-3),
    "°": Conversion("rad", DEG),
    "°/s/g": Conversion("(rad/s)/(m/s²)", DEG / G),
    "°/s/K": Conversion("rad/s/K", DEG),
    "mg/K": Conversion("m/s²/K", G * 1e-3),
    "%/K": Conversion("fraction/K", 0.01),
    "LSB/(°/s)": Conversion("LSB/(rad/s)", 1 / DEG),
    "LSB/g": Conversion("LSB/(m/s²)", 1 / G),
    "°/s/LSB": Conversion("rad/s/LSB", DEG),
    "°/s/count": Conversion("rad/s/count", DEG),
    "°/s/digit": Conversion("rad/s/digit", DEG),
    "mg/digit": Conversion("m/s²/digit", G * 1e-3),
    "g/count": Conversion("m/s²/count", G),
    "degC": Conversion("K", 1.0, 273.15),
    "mm": Conversion("m", 1e-3),
    "min": Conversion("s", 60),
    "ms": Conversion("s", 1e-3),
    "us": Conversion("s", 1e-6),
    **{u: Conversion(u) for u in ("s", "Hz", "V", "count", "bit", "bytes", "1")},
}
ALIASES = {
    "ug": "µg",
    "urad": "µrad",
    "um/s²": "µm/s²",
    "ug/√Hz": "µg/√Hz",
    "um/s²/√Hz": "µm/s²/√Hz",
    "%FS": "% FS",
    "dimensionless": "1",
    "±°/s": "°/s",
    "±g": "g",
    "rad/s·√Hz": "rad/s/√s",
    "m/s²·√Hz": "m/s²/√s",
}
# An allowed dimension alone cannot select a source statistic.
INPUT_UNITS = {
    "arw": ("°/√h",),
    "vrw": ("m/s/√h", "ft/s/√h"),
    "gyro_density": ("rad/s/√Hz", "°/s/√Hz", "°/h/√Hz", "m°/s/√Hz", "°/h at 1 s"),
    "accel_density": ("m/s²/√Hz", "µm/s²/√Hz", "µg/√Hz", "m/s/h at 1 s"),
    "gyro_k": ("rad/s/√s", "rad/s²/√Hz"),
    "accel_k": ("m/s²/√s", "m/s³/√Hz"),
    "gyro_stability": ("°/h", "rad/s"),
    "accel_stability": ("µg", "mg", "µm/s²", "m/s²", "mGal"),
}
SI = {field: {u: UNITS[u].multiplier for u in units} for field, units in INPUT_UNITS.items()}


AXES = {1: ("Shared",), 2: ("XY", "Z"), 3: ("X", "Y", "Z")}

# Value after taking the root. Sample noise and the innovation in a bias
# walk have the same printed units but opposite dependence on the period.
VARIANCES = {
    "gyro_density": ("(°/s)²", "rad/s/√Hz", DEG),
    "accel_density": ("(m/s²)²", "m/s²/√Hz", 1.),
    "gyro_k": ("(°/s)²", "rad/s/√s", DEG),
    "accel_k": ("(m/s²)²", "m/s²/√s", 1.),
}


def xyz(field: str, unit: str, readings: Sequence[tuple[str, str]], *,
        variance_period_s: float | None = None) -> tuple[float, float, float]:
    """Convert one printed positive input, retaining explicit XY/Z and XYZ assignments."""
    if tuple(label for label, _ in readings) != AXES.get(len(readings)):
        raise ValueError("Invalid source axes")
    ####
    values = [float(v) for axes, v in readings for _ in ("XYZ" if axes == "Shared" else axes)]
    if variance_period_s is not None:
        dt = variance_period_s
        if field not in VARIANCES or VARIANCES[field][0] != unit or not isfinite(dt) or dt <= 0:
            raise ValueError("Invalid discrete variance or sampling period")
        ####
        scale = VARIANCES[field][2]
        result = [sqrt(v / dt if field.endswith("_k") else v * dt) * scale for v in values]
    else:
        if unit not in SI.get(field, {}):
            raise ValueError(f"Unsupported unit {unit} for {field}")
        ####
        result = [v * SI[field][unit] for v in values]
    ####
    if not all(isfinite(x) and x > 0 for x in result):
        raise ValueError("Invalid source axes")
    ####
    return result[0], result[1], result[2]
####


class NormalizedParameters(Record):
    """One scalar or ordered vector. Never promote a source conversion to an active model term."""

    status: Literal["converted", "unknown", "descriptive", "unresolved"]
    value: float | tuple[float, ...] | None = None
    unit: str | None = None
    multiplier: float | None = None
    offset: float | None = None
####


def normalize(parameter: str, value: Reading, unit: str) -> NormalizedParameters:
    if value is None:
        return NormalizedParameters(status="unknown")
    ####
    if unit == "literal ambiguous":
        return NormalizedParameters(status="unresolved")
    ####
    if isinstance(value, (str, bool)) or unit == "bool":
        return NormalizedParameters(status="descriptive")
    ####
    key = unit.replace("sqrt(Hz)", "√Hz").replace("sqrt(h)", "√h").replace("^2", "²")
    if key != "degC":
        key = key.replace("deg", "°")
    ####
    rule = UNITS.get(ALIASES.get(key, key))
    if key == "degC":
        if parameter == "temperature_resolution":
            rule = Conversion("K")
        elif parameter != "temperature_range":
            raise ValueError(f"Specify temperature difference or absolute reading for {parameter}")
        ####
    ####
    if rule is None:
        raise ValueError(f"Unrecognized unit {unit!r} for {parameter}")
    ####
    target, factor, offset = rule
    result = tuple(v * factor + offset for v in value) if isinstance(value, tuple) else value * factor + offset
    return NormalizedParameters(status="converted", value=result, unit=target, multiplier=factor, offset=offset)
####
