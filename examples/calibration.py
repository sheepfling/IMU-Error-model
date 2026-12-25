"""Generate calibration evidence and isolated sensitivity checks without changing profiles."""

import csv
import json
from math import pi
from pathlib import Path

import numpy as np

from imu_error_model import AxisConfig, catalog
from imu_error_model.distortions import apply_distortions
from imu_error_model.quantities import Specification
from imu_error_model.thermal import ThermalState

ROOT = Path(__file__).resolve().parents[1]
FACTORS = {
    "ppm": 1e-6,
    "ppm FS": 1e-6,
    "%": 0.01,
    "% FS": 0.01,
    "µrad": 1e-6,
    "mrad": 1e-3,
    "°": pi / 180,
    "ppm/g": 1e-6 / 9.80665,
}
GAIN = "Magnitude only. The sign of a fixed gain is unknown."
LINEARITY = "The specification does not establish a signed radial gain law."
ALIGNMENT = "A rigid triad rotation preserves inter-axis angles."
ROTATION = "A reset rotation requires a distribution over three rotation components."
THERMAL = "A temperature span does not identify a slope or a sign."


class CalibrationRow(Specification):
    channel: str
    quantity: str
    value: float
    unit: str
    condition: str
    interpretation: str
    source: str
    url: str
    normalized: float
    normalized_unit: str
    negative_error: float | None = None
    positive_error: float | None = None
    stimulus: str | None = None
    error_unit: str | None = None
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




def review(name: str, profile: str, register: dict) -> list[CalibrationRow]:
    device = catalog[name]
    spec = device.estimates[profile].published or device.published
    rows: list[CalibrationRow] = []
    source = url = ""

    def capture(title: str) -> str:
        return next(k for k, v in register["captures"].items() if v["edition"] == title)
    ####

    def add(channel: str, quantity: str, value: float, unit: str, condition: str, reason: str) -> None:
        normalized = value * FACTORS[unit]
        dimension = "rad" if unit in {"µrad", "mrad", "°"} else "fraction"
        if unit == "ppm/g":
            dimension = "fraction per m/s²"
        ####
        trial = sensitivity(channel, normalized) if reason == GAIN else {}
        rows.append(
            CalibrationRow(
                channel=channel,
                quantity=quantity,
                value=value,
                unit=unit,
                condition=condition,
                interpretation=reason,
                source=source,
                url=url,
                normalized=normalized,
                normalized_unit=dimension,
                **trial,
            )
        )
    ####


    if spec and spec.original and spec.original.calibration and spec.source:
        cal = spec.original.calibration
        source = f"{spec.source.revision} · p. 2"
        url = capture("N61-3380-000-000 Dec 2025") + "#page=2"
        life = "Factory fresh" if profile == "nominal" else "Full life (10 years)"
        condition = f"{life} · grade {spec.original.performance_grade} · 1σ"
        add("Gyro", "Scale repeatability", cal.gyro_scale_repeatability_ppm, "ppm", condition, GAIN)
        add("Accel", "Scale accuracy", cal.accel_scale_accuracy_ppm, "ppm", condition, GAIN)
        add("Gyro", "Linearity error", cal.gyro_linearity_ppm, "ppm", condition, LINEARITY)
        add("Accel", "Nonlinearity", cal.accel_nonlinearity_ppm, "ppm", condition, LINEARITY)
        add("Gyro", "Axis misalignment", cal.gyro_misalignment_urad, "µrad", condition, ROTATION)
        add("Accel", "Axis misalignment", cal.accel_misalignment_urad, "µrad", condition, ROTATION)
        index = "ABC".index(str(spec.original.performance_grade))
        add(
            "Gyro",
            "Static scale sensitivity",
            [2, 1, 0.5][index] if profile == "nominal" else 50,
            "ppm/g",
            condition,
            "Acceleration coupling requires a separate transfer function.",
        )
    elif spec and spec.source and name.startswith("sbg_pulse_"):
        source, url = f"SBG performance table · {spec.source.revision}", str(spec.source.url)
        for channel, scale, linear in (
            ("Gyro", spec.gyro_scale_error_ppm, spec.gyro_nonlinearity_ppm_fs),
            ("Accel", spec.accel_scale_error_ppm, spec.accel_nonlinearity_ppm_fs),
        ):
            condition = "One year accelerated aging" + (" · ±1 g" if channel == "Accel" else "")
            if scale is not None:
                add(channel, "Scale error", scale, "ppm", condition, GAIN)
            ####
            if linear is not None:
                add(channel, "Nonlinearity", linear, "ppm FS", condition, LINEARITY)
            ####
        ####
        if spec.misalignment_mrad is not None:
            add("Triad", "Misalignment", spec.misalignment_mrad, "mrad", "Over temperature", ROTATION)
        ####
        if spec.orthogonality_mrad is not None:
            add("Triad", "Orthogonality", spec.orthogonality_mrad, "mrad", "Over temperature", ALIGNMENT)
        ####
    elif name.startswith(("hg1120", "hg1930", "hg9900")):
        old = name.startswith("hg1120")
        key = "h1120m" if old else "h1930hist" if name.startswith("hg1930") else "h9900"
        reference = register["sources"][key]
        source = reference["revision"] + " · " + ("pp. 5–7" if old else reference["locator"])
        url = reference["url"] + "#page=" + {"h1120m": "5", "h1930hist": "15", "h9900": "2"}[key]
        if key == "h9900":
            url = capture("N61-1638-001-002 Dec 2018") + "#page=2"
        ####
        for r in register["devices"][name.upper()]:
            param = r["parameter"]
            if r["source_id"] != key:
                continue
            ####
            ch = "Gyro" if param.startswith("gyro") else "Accel"
            if param.endswith("_scale_repeatability"):
                add(ch, "Scale repeatability", r["value"], "ppm", "Historical grade · 1σ", GAIN)
            elif param.endswith("_scale_upper_bound"):
                add(ch, "Scale limit", r["value"], "ppm", "Strictly below · 1σ", "Positive boundary stress case only.")
            elif param == "nonorthogonality":
                add("Both", "Non-orthogonality", r["value"], "µrad", "Historical grade · 1σ", ALIGNMENT)
            ####
        ####
        if old:
            add("Gyro", "Linearity", 1, "% FS", "Full rate range · negligible below 100 °/s", LINEARITY)
            add(
                "Accel",
                "Linearity",
                1,
                "% FS",
                "Full scale · negligible below 2 g · inconsistent units column",
                LINEARITY,
            )
            add("Both", "Non-orthogonality", 1200, "µrad", "Table 9 · 1σ", ALIGNMENT)
            add("Both", "Accel to gyro alignment", 1200, "µrad", "Table 9 · 1σ", ROTATION)
            add("Mount", "Mount repeatability with pins", 3600, "µrad", "Table 9 · maximum", ROTATION)
        ####
    elif name.split("-")[0] in {"ADIS16500", "ADIS16501", "ADIS16505", "ADIS16507", "ADIS16575", "ADIS16576", "ADIS16577"} and name in register["devices"]:
        family = name.split("-")[0]
        series = family in {"ADIS16575", "ADIS16576", "ADIS16577"}
        key = "a16575" if series else "a" + family[4:]
        edition = {"a16575": "0", "a16500": "A", "a16501": "B", "a16505": "C", "a16507": "A"}[key]
        guide = "ADIS16575/76/77" if series else family
        title = f"{guide} Rev {edition}"
        archived = capture(title)
        for channel in ("Gyro", "Accel"):
            gyro = channel == "Gyro"
            if series:
                page = (
                    (4 if name.endswith("-2") else 5)
                    if gyro
                    else {"ADIS16575": 5, "ADIS16576": 6, "ADIS16577": 7}[family]
                )
            else:
                page = 3 if gyro or family in {"ADIS16500", "ADIS16501"} else 4
            ####
            source = f"ADI Rev. {edition} · p. {page}"
            url = archived + f"#page={page}"
            condition = "−40 to +85 °C · 1σ"
            add(channel, "Axis to axis", 0.25 if gyro and not series else 0.05, "°", condition, ALIGNMENT)
            if series:
                add(channel, "Axis to package", 0.25, "°", condition, ROTATION)
                repeat, temp, half, full = (
                    {"2": (0.13, 0.08, 0.035, 0.45), "3": (0.16, 0.072, 0.04, 0.5)}[name[-1]]
                    if gyro
                    else {
                        "ADIS16575": (0.11, 0.005, 0.4, 3.0),
                        "ADIS16576": (0.2, 0.006, 0.3, 1.2),
                        "ADIS16577": (0.2, 0.008, 0.3, 5.0),
                    }[family]
                )
                add(channel, "Scale repeatability", repeat, "%", condition, GAIN)
                for fraction, error in (("Half", half), ("Full", full)):
                    add(channel, "Linearity error", error, "% FS", fraction + " scale · best-fit line · 1σ", LINEARITY)
                ####
            else:
                high = family in {"ADIS16501", "ADIS16505"}
                temp = (
                    (0.3 if family == "ADIS16500" or name.endswith("-3") else 0.5) if gyro else (0.07 if high else 0.06)
                )
                if not gyro:
                    add(channel, "Scale repeatability", 0.1, "%", condition, GAIN)
                ####
                stimulus = "Full scale" if gyro else ("±2 g" if family == "ADIS16501" else "±19.6 m/s²")
                add(
                    channel,
                    "Nonlinearity",
                    0.2 if gyro and family != "ADIS16501" else 0.25,
                    "% FS",
                    stimulus + " · best-fit line",
                    LINEARITY,
                )
            ####
            add(channel, "Scale over temperature", temp, "%", condition, THERMAL)
        ####
    ####
    return rows
####




def qualification() -> dict[str, dict[str, list[CalibrationRow]]]:
    register = json.loads((ROOT / "research/evidence/register.json").read_text(encoding="utf-8"))
    register["captures"] = json.loads((ROOT / "examples/imu_profiles/archive_checks.json").read_text(encoding="utf-8"))
    result = {}
    for device in catalog.devices():
        profiles = {p: review(device.name, p, register) for p in device.estimates}
        if any(profiles.values()):
            result[device.name] = profiles
        ####
    ####
    return result
####




if __name__ == "__main__":
    with (ROOT / "research/evidence/calibration.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=["device", "profile", *CalibrationRow.model_fields], lineterminator="\n"
        )
        writer.writeheader()
        for device_id, entries in qualification().items():
            for label, checks in entries.items():
                for row in checks:
                    writer.writerow(dict(device=device_id, profile=label, **row.model_dump()))
                ####
            ####
        ####
    ####
####
