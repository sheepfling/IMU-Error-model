"""Generate calibration evidence and isolated sensitivity checks without changing profiles."""

from collections.abc import Iterator
import json
from math import pi
from pathlib import Path

import numpy as np

from imu_error_model import AxisCalibration, AxisConfig, ImuConfig, catalog, characterize_imu_error_process
from imu_error_model.distortions import apply_distortions
from imu_error_model.quantities import Specification
from imu_error_model.thermal import ThermalState

ROOT = Path(__file__).resolve().parents[2]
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
LINEARITY = "A residual magnitude does not identify signed quadratic or cubic coefficients."
ALIGNMENT = "A magnitude does not identify signed XY, XZ and YZ angle errors."
ROTATION = "A reset rotation requires a distribution over three rotation components."
THERMAL = "A temperature span does not identify a slope or a sign."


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




def assess(name: str, channel: str, quantity: str, reason: str, magnitude: float, register: dict) -> dict:
    """Keep hypothesis checks separate from hardware settings and original specifications."""
    if reason == ALIGNMENT:
        # Only one pair is perturbed. Reversing the departure reverses the leakage.
        projection = AxisCalibration(nonorthogonality_rad=(magnitude, 0, 0)).projection()
        return dict(candidate_field="nonorthogonality_rad", disposition="Sensitivity only",
                    trial_y_per_x=float(projection[1, 0]))
    ####
    if reason == LINEARITY:
        return dict(candidate_field="quadratic_factor, cubic_factor", disposition="Insufficient signed data")
    ####
    if quantity != "Scale repeatability":
        if quantity in {"Scale limit", "Scale accuracy", "Scale error", "Scale over temperature"}:
            return dict(candidate_field="scale_factor_std", disposition="Different statistic")
        ####
        return {}
    ####
    url = None
    if name.startswith("hg1120"):
        url = register["sources"]["h1120m"]["url"] + ("#page=8" if channel == "Gyro" else "#page=9")
        note = "The residual combines power cycling, time and temperature. Reset variance is unresolved."
    elif name.startswith("hg4930"):
        url = register["sources"]["h4930m"]["url"] + "#page=7"
        note = "The historical family definition includes time and temperature. The grade table does not isolate reset variance."
    elif name.startswith("hg1930"):
        note = "The historical grade table gives a spread without a reset protocol for this configuration."
    elif name.startswith("ADIS1657"):
        note = "Sensitivity repeatability combines thermal hysteresis, cycling and operating life. Reset variance is unresolved."
    else:
        note = "The temperature-range specification does not isolate reset variance. The bias footnote describes a different quantity."
    ####
    # Upper allocation experiment only. Never merge these inputs into a device profile.
    gyro = channel == "Gyro"
    trial = AxisConfig(calibration=AxisCalibration(scale_factor_std=magnitude))
    rate = [pi / 180 if gyro else 9.80665, 0., 0.]
    estimate = characterize_imu_error_process(
        ImuConfig(gyroscope=trial) if gyro else ImuConfig(accelerometer=trial),
        dt=1., nominal_angular_rate=rate if gyro else None, nominal_acceleration=None if gyro else rate,
    )
    process = estimate.gyroscope if gyro else estimate.accelerometer
    return dict(candidate_field="scale_factor_std", disposition="Sensitivity only",
                interpretation=note, definition_url=url, trial_gain_sigma=magnitude,
                trial_x_rate_std_si=float(np.sqrt(process.persistent.prior_bias_covariance[0, 0])))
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
        assessment = assess(name, channel, quantity, reason, normalized, register)
        rows.append(
            CalibrationRow(
                channel=channel,
                quantity=quantity,
                value=value,
                unit=unit,
                condition=condition,
                interpretation=assessment.pop("interpretation", reason),
                **assessment,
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
    elif name.split("-")[0] in {"ADIS16470", "ADIS16475", "ADIS16477"}:
        family = name.split("-")[0]
        edition, page = {"ADIS16470": ("C", 3), "ADIS16475": ("D", 3), "ADIS16477": ("E", 4)}[family]
        source = f"{family} Rev. {edition} · p. {page}"
        url = capture(f"{family} Rev {edition}") + f"#page={page}"
        single = family == "ADIS16470"
        condition = "−10 to +75 °C" if single else "−40 to +85 °C · 1σ"
        for channel in ("Gyro", "Accel"):
            gyro = channel == "Gyro"
            scale = (0.25 if single else 0.3) if gyro else 0.1
            add(channel, "Scale over temperature", scale, "%", condition, THERMAL)
            if not single:
                add(channel, "Scale repeatability", scale, "%", condition, GAIN)
            ####
            add(channel, "Axis to axis", 0.1 if gyro or single else 0.05, "°",
                "Table 1" if single else condition, ALIGNMENT)
        ####
        limit = 2000 if single else {"1": 125, "2": 500, "3": 2000}[name[-1]]
        add("Gyro", "Nonlinearity", 0.25 if limit == 2000 else 0.2, "% FS",
            f"±{limit} °/s · best-fit line", LINEARITY)
        tests = ([("±2 g", 0.25), ("±8 g X", 0.5), ("±8 g Y/Z", 1.5)] if family == "ADIS16475"
                 else [("±10 g", 0.02), ("±20 g", 0.4), ("±40 g", 1.5)])
        for stimulus, error in tests:
            add("Accel", "Nonlinearity", error, "% FS", stimulus + " · best-fit line", LINEARITY)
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
            angle_condition = ("1σ" if gyro else "Orthogonality") if series else condition
            add(channel, "Axis to axis", 0.25 if gyro and not series else 0.05, "°", angle_condition, ALIGNMENT)
            if series:
                add(channel, "Axis to package", 0.25, "°", "1σ" if gyro and page == 4 else "Package reference", ROTATION)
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
    """Index calibration checks first by device ID, then by profile name."""
    register = json.loads((ROOT / "research/evidence/data/register.json").read_text(encoding="utf-8"))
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
    if not __package__:
        import sys

        sys.path.insert(0, str(ROOT))
    ####
    from research.tables import location, serialize

    location("calibration").parent.mkdir(parents=True,exist_ok=True)
    location("calibration").write_bytes(serialize("calibration", calibration_records()))
####
