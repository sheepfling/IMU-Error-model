"""Reconcile configured rates and XYZ noise inputs with the selected source row.

These checks concern the transcription and units of the selected parameter.
Agreement is neither a fit to a time series nor a review of a whole device.
"""

from functools import lru_cache
import json
from pathlib import Path

import numpy as np

from imu_catalog import catalog

ROOT = Path(__file__).resolve().parents[2]
G = 9.80665


@lru_cache
def register(path):
    return json.loads((ROOT / path).read_bytes())


def axis_values(records, parameter, unit):
    values = []
    for label in "XYZ":
        rows = [
            r
            for r in records
            if r["parameter"] == parameter
            and r["axis"] in (label, "all/unspecified", "unspecified", "XY" if label in "XY" else label)
        ]
        if (
            not rows
            or any(r["unit"] != unit or r["value"] is None for r in rows)
            or len(set(r["value"] for r in rows)) != 1
        ):
            raise ValueError(f"No unique {parameter} {label} in {unit}")
        values.append(rows[0]["value"])
    return np.array(values)


def expected(row, sensor, use):
    """Return the reference for this input, XYZ N in SI per √Hz, and K if supplied."""
    name = row.device
    d = catalog[name]
    family = d.identity.family
    gyro = sensor == "gyro"
    spec = d.estimates.get(row.profile, d.estimates["nominal"]).published or d.published
    if spec and use.noise_input == "walk":
        if spec.original:
            source = spec.original
            factor = 0.3048 if source.vrw_unit == "ft/s/√h" else 1.0
            n = np.radians(source.arw_deg_sqrt_h) if gyro else source.vrw * factor
            return "Reported walk table", n / 60, None
        n = np.radians(spec.arw_deg_sqrt_h) if gyro else np.asarray(spec.vrw_m_s_sqrt_h)
        return "Selected walk specification", n / 60, None
    if spec and use.noise_input == "density":
        n = (
            np.radians(spec.gyro_density_deg_s_sqrt_hz)
            if gyro
            else np.asarray(spec.accel_density_ug_sqrt_hz) * G * 1e-6
        )
        return "Selected spectral density", n, None
    if family == "hg1700":
        grade = name[-2:]
        arw = {"58": 0.125, "59": 0.2, "60": 0.3, "61": 0.5, "71": 0.125}[grade]
        novatel = grade == "58" and row.profile == "nominal"
        vrw = 0.020 if novatel else 0.065 * 0.3048
        return "D10152 v15 p. 2" if novatel else "N61-1619-000-002 p. 2", (np.radians(arw) if gyro else vrw) / 60, None
    if family == "hg5700":
        arw = {"a": 0.025, "b": 0.012, "c": 0.006}[name[6]]
        return "June 2021 grade table", (np.radians(arw) if gyro else 0.065 * 0.3048) / 60, None
    if name == "ICM-42688-P":
        return "DS-000347 Rev 1.8 Tables 1–2", np.radians(0.0028) if gyro else np.array([65, 65, 70]) * G * 1e-6, None
    if family == "iphone":
        source = {"iphone_4": "Apple iPhone 4", "iphone_13_pro": "Apple iPhone 13 Pro", "iphone_xr": "Apple iPhone XR"}[
            name
        ]
        rows = register("evidence/data/iphone.json")["devices"][source]
        if name == "iphone_4":
            # Provisional one-second ordinate interpretation. Preserve the conflicting literal units.
            n = (
                np.radians(axis_values(rows, "angular_random_walk", "°/√h"))
                if gyro
                else axis_values(rows, "velocity_random_walk", "m/s/√h")
            )
            return "Niu Fig. 2 and Table 3, provisional one-second interpretation", n / 3600, None
        unit = "rad/s" if gyro else "m/s²"
        n = axis_values(rows, sensor + "_white_noise_density", unit + "/√Hz")
        k = (
            axis_values(rows, sensor + "_rate_random_walk_coefficient", unit + "·√Hz")
            if row.profile == "bias_walk"
            else None
        )
        return source + " stationary study", n, k
    if name == "bmi088" and row.profile == "huang_experimental":
        # Independent replay from the transcribed Table III, separate from the PDF cells.
        paper = register("allan/data/bmi088.json")["context"]
        key = "gyro_deg_s_squared" if gyro else "accel_m_s2_squared"
        if row.output_hz != paper["sample_hz"]:
            raise ValueError("The BMI088 board model requires the study output rate")
        sample = np.sqrt(paper["table3_white_variance"][key])
        step = np.sqrt(paper["table3_step_variance"][key])
        rate = np.sqrt(row.output_hz)
        n, k = sample / rate, step * rate
        return "Huang Table III", np.radians(n) if gyro else n, np.radians(k) if gyro else k
    data = register("lidar/data/register.json")
    if name in data["models"].values():
        if use.noise_input == "component_proxy":
            name = next(r.target for r in d.identity.relationships if r.kind == "uses_estimate")
        source = next(key for key, value in data["models"].items() if value == name)
        rows = data["devices"][source]
        if use.noise_input == "assembly_fit":
            n = axis_values(rows, sensor + "_noise_density", "rad/s/√Hz" if gyro else "m/s²/√Hz")
            k = axis_values(rows, sensor + "_bias_random_walk", "rad/s²/√Hz" if gyro else "m/s³/√Hz")
            return "M3DGR " + source + " XYZ fit", n, k
        n = (
            np.radians(axis_values(rows, "gyro_noise_density", "deg/s/√Hz"))
            if gyro
            else axis_values(rows, "accel_noise_density", "µg/√Hz") * G * 1e-6
        )
        return source + " density", n, None
    if use.noise_input not in ("assumption", "scenario_proxy", "zero"):
        raise ValueError("Unreviewed input " + name)
    return "No hardware coefficient comparison", None, None


def reconcile(row, sensor, use, profile):
    """Fail on conversion, unit, selected-row, device draw or display drift."""
    channel = getattr(use, sensor)
    gyro = sensor == "gyro"
    axis = profile.config.gyroscope if gyro else profile.config.accelerometer
    if not row.requires_seed:
        display = (
            np.radians(row.gyro_noise_deg_s_sqrt_hz) if gyro else np.asarray(row.accel_noise_ug_sqrt_hz) * G * 1e-6
        )
        np.testing.assert_allclose(channel.density_si, display, rtol=1e-12, atol=0)
    np.testing.assert_allclose(row.output_hz * use.sample_period_s, 1.0, rtol=1e-12)
    source, n, k = expected(row, sensor, use)
    if n is not None:
        np.testing.assert_allclose(
            channel.density_si, n, rtol=1e-7, atol=0, err_msg=f"{row.device} {row.profile} {sensor} N"
        )
    if k is not None:
        np.testing.assert_allclose(axis.bias_random_walk_density, k, rtol=1e-12, atol=0)
    elif np.any(axis.bias_random_walk_density):
        raise ValueError("Unreviewed bias walk")
    return (
        source,
        None if n is None else np.broadcast_to(n, 3).tolist(),
        None if k is None else np.broadcast_to(k, 3).tolist(),
    )
