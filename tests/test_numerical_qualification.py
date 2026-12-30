"""Independent source-row checks. Keep these inputs separate from the catalog loader."""

from math import degrees
from pathlib import Path

import numpy as np
import pytest

from imu_error_model import AxisConfig, ImuModel, load_profile_document
from imu_catalog import catalog

G = 9.80665


def amplitude(axis: AxisConfig) -> np.ndarray:
    if axis.noise_covariance is None:
        return np.full(3, axis.white_noise_density)
    ####
    return np.sqrt(np.diag(axis.noise_covariance))
####


def check_mode(name: str, hz: float, accel_si: float | None, gyro_dps: float | None) -> None:
    device = catalog[name]
    for profile in device.profiles:
        p = device.resolve(profile, seed=117 if profile == "stochastic" else None)
        assert 1 / p.sample_period_s == pytest.approx(hz)
        assert p.config.accelerometer.measurement_range == pytest.approx(accel_si)
        g = p.config.gyroscope.measurement_range
        assert (degrees(g) if g else None) == pytest.approx(gyro_dps)
    ####
####


def check_walk(
    name: str, profile: str, arw: float | list[float] | np.ndarray, vrw: float | list[float] | np.ndarray
) -> None:
    cfg = catalog[name].resolve(profile).config
    np.testing.assert_allclose(np.degrees(amplitude(cfg.gyroscope)) * 60, arw, rtol=1e-8)
    np.testing.assert_allclose(amplitude(cfg.accelerometer) * 60, vrw, rtol=1e-8)
####


def check_band(
    name: str,
    gyro_dps: float | list[float] | np.ndarray,
    accel_ug: float | list[float] | np.ndarray,
    profile: str = "band_density",
) -> None:
    cfg = catalog[name].resolve(profile).config
    np.testing.assert_allclose(np.degrees(amplitude(cfg.gyroscope)), gyro_dps, rtol=1e-8)
    np.testing.assert_allclose(amplitude(cfg.accelerometer) * 1e6 / G, accel_ug, rtol=1e-8)
####


def check_order(name: str, part: str) -> None:
    assert part in {p.number for p in catalog[name].identity.part_numbers}
    assert catalog.find(part_number=part).name == name
####


def test_adi_source_rows() -> None:
    # Ordering guides and typical 1 sigma tables. Pair of axes followed by Z.
    check_order("ADIS16470", "ADIS16470AMLZ")
    check_mode("ADIS16470", 2000, 40 * G, 2000)
    check_walk("ADIS16470", "nominal", 0.34, 0.037)
    check_band("ADIS16470", 0.008, 100)
    for base, gravity, vrw, accel in [(16475, 8, 0.012, 23), (16477, 40, 0.037, 100)]:
        for suffix, span, arw, noise, stability in [
            (1, 125, 0.15, 0.003, 2),
            (2, 500, 0.15, 0.003, 2.5),
            (3, 2000, 0.30, 0.007, 7),
        ]:
            name = f"ADIS{base}-{suffix}"
            check_order(name, name + "BMLZ")
            check_mode(name, 2000, gravity * G, span)
            check_walk(name, "nominal", arw, vrw)
            check_band(name, noise, accel)
            spec = catalog[name].published
            assert spec and spec.gyro_stability_deg_h == (stability,) * 3
        ####
    ####
    for base, orders in [(16500, [3]), (16501, [2]), (16505, [1, 2, 3]), (16507, [1, 2, 3])]:
        for suffix in orders:
            name = f"ADIS{base}" if base in (16500, 16501) else f"ADIS{base}-{suffix}"
            order = {16500: "ADIS16500AMLZ", 16501: "ADIS16501-2BMLZ"}.get(base, name + "BMLZ")
            check_order(name, order)
            i = suffix - 1
            check_mode(name, 2000, {16505: 78.4, 16501: 14 * G}.get(base, 392.0), [125, 500, 2000][i])
            xy, z = [(0.13, 0.19), (0.15, 0.20), (0.29, 0.32)][i]
            vrw = [0.009, 0.009, 0.012] if base == 16505 else [0.039, 0.039, 0.033]
            check_walk(name, "nominal", [xy, xy, z], vrw)
            spec = catalog[name].published
            assert spec
            stability = [(1.5, 2.3, 1.7), (2.2, 2.7, 1.6), (7.5, 8.1, 4.9)][i]
            assert spec.gyro_stability_deg_h == ((2.7,) * 3 if base == 16501 else stability)
            if base == 16505:
                assert "band_density" not in catalog[name].profiles
            elif base == 16501:
                check_band(name, [0.0043, 0.0043, 0.0034], 89.6)
            else:
                xy, z = [(0.003, 0.0043), (0.0034, 0.0046), (0.0061, 0.007)][i]
                check_band(name, [xy, xy, z], np.array([880, 880, 732]) / G)
            ####
        ####
    ####
    for base, gravity, vrw, accel in [(16575, 8, 0.0087, 14.9), (16576, 14, 0.037, 80), (16577, 40, 0.050, 82)]:
        for suffix in [2] if base == 16575 else [2, 3]:
            name = f"ADIS{base}-{suffix}"
            check_order(name, name + "BMLZ")
            check_mode(name, 4000, gravity * G, 450 if suffix == 2 else 2000)
            check_walk(name, "nominal", 0.20 if suffix == 2 else 0.35, vrw)
            check_band(name, 0.004 if suffix == 2 else 0.006, accel)
        ####
    ####
####


# Manufacturer rows in A/B/C order. Gyro repeatability and stability in deg/h,
# ARW in deg/sqrt(h), accel repeatability and stability in mg, then native VRW.
ROWS = {
    ("1120", "room_temperature"): [
        (780, 48, 0.50, 15, 0.08, 0.10),
        (520, 24, 0.40, 10, 0.05, 0.06),
        (260, 10, 0.30, 5, 0.03, 0.04),
    ],
    ("1120", "full_temperature"): [
        (1080, 120, 1.3, 24, 0.20, 0.15),
        (720, 65, 0.70, 16, 0.15, 0.09),
        (500, 38, 0.60, 8, 0.11, 0.06),
    ],
    ("1125", "full_temperature"): [
        (360, 20, 0.50, 3, 0.05, 0.30),
        (240, 10, 0.40, 2, 0.04, 0.24),
        (120, 7, 0.30, 1.5, 0.035, 0.18),
    ],
    ("1930", "full_temperature"): [
        (20, 0.4, 0.08, 1.5, 0.04, 0.20),
        (10, 0.35, 0.07, 1, 0.03, 0.15),
        (7, 0.25, 0.06, 0.5, 0.02, 0.10),
    ],
    ("1930", "standard"): [(60, 1.5, 0.175, 10, 0.5, 0.4), (40, 1.5, 0.125, 10, 0.5, 0.3), (20, 1, 0.125, 5, 0.3, 0.3)],
    ("4930", "factory_fresh"): [
        (20, 0.45, 0.06, 3, 0.075, 0.06),
        (10, 0.35, 0.05, 2, 0.05, 0.04),
        (7, 0.25, 0.04, 1.7, 0.025, 0.03),
    ],
    ("4930", "ten_year"): [
        (60, 2, 0.175, 10, 0.075, 0.12),
        (40, 1.5, 0.125, 10, 0.05, 0.09),
        (20, 1, 0.09, 5, 0.025, 0.09),
    ],
}
ROWS["4930", "full_temperature"] = ROWS["4930", "factory_fresh"]


def test_honeywell_mems_rows() -> None:
    for family, condition in ROWS:
        if family == "4930":
            suffixes = (
                ["AS36", "BS36", "CS36"]
                if condition == "full_temperature"
                else ["AA51", "AB50", "AN01", "AN04", "BA51", "CA51", "CB50", "CN01", "CN04"]
            )
        else:
            suffixes = [grade + ("A01" if family == "1125" else "A50") for grade in "ABC"]
        ####
        for suffix in suffixes:
            name = ("HG" + family + suffix).lower()
            check_order(name, name.upper())
            if family != "1930":
                check_order(name, "6890" + family + "-" + suffix)
            ####
            hz = 3600 if suffix.endswith("36") else 400 if suffix.endswith("04") else 100
            accel, gyro = {"1120": (16 * G, 500), "1125": (96 * G, 4000), "1930": (None, None), "4930": (20 * G, 400)}[
                family
            ]
            check_mode(name, hz, accel, gyro)
            profile = (
                condition
                if condition in ("standard", "ten_year") or (family, condition) == ("1120", "full_temperature")
                else "nominal"
            )
            spec = catalog[name].estimates[profile].published
            assert spec and spec.original and spec.original.condition == condition
            row = ROWS[family, condition]["ABC".index(suffix[0])]
            gr, gs, arw, ar, ast, vrw = row
            assert spec.gyro_repeatability_deg_h == pytest.approx((gr,) * 3)
            assert spec.gyro_stability_deg_h == pytest.approx((gs,) * 3)
            assert spec.accel_repeatability_ug == pytest.approx(ar * 1000)
            assert spec.accel_stability_ug == pytest.approx((ast * 1000,) * 3)
            stat = "grade_table" if condition in ("factory_fresh", "ten_year") else "typical"
            assert spec.original.walk_statistic == ("maximum" if family == "1930" else stat)
            bounds = {"1120": (-40, 85), "1125": (-40, 71), "1930": (-54, 85), "4930": (-54, 85)}
            assert spec.original.temperature_bounds_c == (bounds[family] if condition == "full_temperature" else None)
            imperial = family in ("1125", "1930")
            assert spec.original.vrw_unit == ("ft/s/√h" if imperial else "m/s/√h")
            yz = 0.09 if condition == "standard" and suffix[0] != "A" else arw
            check_walk(name, profile, [arw, yz, yz], vrw * (0.3048 if imperial else 1))
        ####
    ####
####


def test_legacy_honeywell_estimates() -> None:
    # N61-1619-000-002, p. 2. AG58 uses the NovAtel D10152 v15 configuration.
    for suffix, hz, span, limit, arw, mg, dph in [
        (58, 100, 37, 1074, 0.125, 1, 1),
        (59, 600, 12, 358, 0.2, 1, 2),
        (60, 600, 12, 358, 0.3, 2, 3),
        (61, 600, 12, 358, 0.5, 3, 5),
        (71, 100, 70, 1017, 0.125, 1, 1),
    ]:
        name = f"hg1700ag{suffix}"
        assert catalog.find(model=f"HG1700-AG{suffix}").name == name
        check_mode(name, hz, span * G, limit)
        check_walk(name, "nominal", arw, 0.020 if suffix == 58 else 0.065 * 0.3048)
        check_walk(name, "random_walk", arw, 0.065 * 0.3048)
        cfg = catalog[name].resolve().config
        # Independent processes share one combined standard deviation at reset.
        for axis, sd in [(cfg.accelerometer, mg * G / 1000), (cfg.gyroscope, np.radians(dph) / 3600)]:
            np.testing.assert_allclose([axis.bias_std, axis.turn_on_bias_std], sd / np.sqrt(2))
            np.testing.assert_allclose(np.hypot(axis.bias_std, axis.turn_on_bias_std), sd)
        ####
    ####
    for grade, arw, gr, gs, ar, ast in [
        ("A", 0.025, 0.14, 0.04, 300, 50),
        ("B", 0.012, 0.07, 0.02, 300, 50),
        ("C", 0.006, 0.035, 0.01, 200, 35),
    ]:
        name = f"hg5700{grade.lower()}a01"
        check_order(name, f"68905700-{grade}A01")
        check_mode(name, 600, 37 * G, 1074)
        check_walk(name, "nominal", arw, 0.065 * 0.3048)
        cfg = catalog[name].resolve().config
        a, g = cfg.accelerometer, cfg.gyroscope
        np.testing.assert_allclose(np.degrees([g.turn_on_bias_std, g.bias_std]) * 3600, [gr, gs])
        np.testing.assert_allclose(np.array([a.turn_on_bias_std, a.bias_std]) * 1e6 / G, [ar, ast])
    ####
    # Product page. N61-1638-001-002 gives a stricter angular walk limit.
    check_mode("hg9900", 300, 20 * G, 550)
    check_walk("hg9900", "nominal", 0.0021, 0.000762)
####


def test_pulse_and_tdk_band_assumptions() -> None:
    for name, span in [
        ("sbg_pulse_40", 490),
        ("sbg_pulse_40_v2", 499),
        ("sbg_pulse_80", 400),
        ("sbg_pulse_80_oem", 400),
    ]:
        check_mode(name, 2000, 40 * G, span)
        if span == 400:
            check_band(name, 0.7 / 3600, 45)
        else:
            check_band(name, 5 / 3600, 40)
        ####
    ####
    check_band("sbg_pulse_40", 5 / 3600, 40, "nominal")
    check_mode("sbg_pulse_20", 2000, 40 * G, 1000)
    check_order("ICM-42688-P", "ICM-42688-P")
    check_mode("ICM-42688-P", 1000, 16 * G, 2000)
    # DS-000347 Rev 1.8, Tables 1 and 2. Both profiles retain the same density inputs.
    for mode in ("nominal", "band_density"):
        check_band("ICM-42688-P", 0.0028, [65, 65, 70], mode)
        accel = catalog["ICM-42688-P"].resolve(mode).config.accelerometer
        expected = np.diag(np.square(np.array([65, 65, 70]) * G * 1e-6))
        assert accel.noise_covariance is not None
        np.testing.assert_allclose(accel.noise_covariance, expected)
        assert accel.white_noise_density == 0
        assert bool(accel.bias_std) == (mode == "nominal")
    ####
####


def test_sensitivity_anchors_and_proxy_modes() -> None:
    for name in [
        "trimble_gs520",
        "trimble_gs510",
        "trimble_ec520",
        "cat_3338538",
        "cat_4336936",
        "cat_5630598",
        "cat_5967347",
        "cat_6700535",
    ]:
        check_mode(name, 100, 20 * G, 250)
        for profile, gn, an, gb, ab, gt, at, ppm, tau in [
            ("optimistic", 0.003, 50, 5, 20, 0.02, 1, 200, 30),
            ("nominal", 0.01, 150, 20, 100, 0.1, 10, 1000, 300),
            ("pessimistic", 0.03, 500, 100, 500, 0.5, 30, 5000, 1000),
        ]:
            check_band(name, gn, an, profile)
            cfg = catalog[name].resolve(profile).config
            a, g = cfg.accelerometer, cfg.gyroscope
            np.testing.assert_allclose([a.bias_std, a.turn_on_bias_std], [ab * 1e-6 * G, at * 1e-3 * G])
            np.testing.assert_allclose([g.bias_std, g.turn_on_bias_std], np.radians([gb / 3600, gt]))
            for axis in (a, g):
                assert axis.bias_correlation_time == tau
                assert axis.scale_factor == pytest.approx(ppm * 1e-6)
                assert axis.nonlinear_factor == 0.001
                assert axis.apply_clipping == (name == "trimble_gs520")
            ####
        ####
    ####
####


def deterministic(axis: AxisConfig) -> AxisConfig:
    return AxisConfig(
        measurement_range=axis.measurement_range,
        scale_factor=axis.scale_factor,
        nonlinear_factor=axis.nonlinear_factor,
        output_scale=axis.output_scale,
        apply_clipping=axis.apply_clipping,
        quantization_step=axis.quantization_step,
    )
####


def response(axis: AxisConfig, fraction: float) -> float:
    span = axis.measurement_range or 1.0
    assert axis.quantization_step is None
    gain = 1 + float(np.asarray(axis.scale_factor))
    value = span * fraction * gain * (1 + axis.nonlinear_factor * fraction**2)
    return float(np.clip(value, -span, span)) if axis.apply_clipping else value
####


def test_all_modes_signed_gain_clipping_and_increment_units() -> None:
    for device in catalog.devices():
        for profile in device.profiles:
            resolved = device.resolve(profile, seed=117 if profile == "stochastic" else None)
            dt = resolved.sample_period_s
            a = deterministic(resolved.config.accelerometer)
            g = deterministic(resolved.config.gyroscope)
            cfg = resolved.config.model_copy(update={"accelerometer": a, "gyroscope": g})
            model = ImuModel(cfg, rng=np.random.default_rng(67))
            for fraction in (-1.1, -0.5, 0.0, 0.5, 1.0, 1.1):
                model.reset()
                model.measure(0.0, np.zeros(3), np.eye(3))
                angle = dt * fraction * (g.measurement_range or 1.0)
                c, s = np.cos(angle), np.sin(angle)
                velocity = np.array([0.0, 0.0, dt * fraction * (a.measurement_range or 1.0)])
                raw = model.measure(dt, velocity, np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]))
                decoded = raw.to_si(cfg)
                for axis, rate, increment, scale in [
                    (a, decoded.acceleration, raw.delta_v, cfg.output_scale_accelerometer),
                    (g, decoded.angular_rate, raw.delta_theta, cfg.output_scale_gyroscope),
                ]:
                    target = np.array([0.0, 0.0, response(axis, fraction)])
                    np.testing.assert_allclose(rate, target, atol=1e-12, err_msg=device.name)
                    np.testing.assert_allclose(
                        increment, target * dt * scale * axis.output_scale, atol=1e-12, err_msg=device.name
                    )
                ####
            ####
        ####
    ####
####


def test_legacy_phone_fixture() -> None:
    # Capuano et al., Sensors 2023 23(17), 7609, tables 4–7, iPhone XR mean rows.
    assert "iphone_like" not in catalog
    fixture = load_profile_document(Path(__file__).parent / "profiles" / "legacy" / "iphone_like.yaml")
    assert fixture.sample_period_s == .01
    phone = fixture.config
    assert phone.accelerometer.measurement_range == pytest.approx(16 * G)
    assert phone.gyroscope.measurement_range is not None
    assert degrees(phone.gyroscope.measurement_range) == pytest.approx(2000)
    for axis, noise, instability, offset in [
        (phone.accelerometer, 0.001355133, 0.000882967, 0.038133),
        (phone.gyroscope, 0.001452726, 0.000090033, 0.002995580),
    ]:
        assert axis.white_noise_density == noise
        assert axis.bias_std == instability
        assert axis.turn_on_bias_std == offset
        assert axis.bias_correlation_time == 120
    ####
####


def test_nonhardware_references() -> None:
    # Illustrative choices only. No physical order codes apply to these references.
    check_mode("human", 100, 8 * G, degrees(26.2))
    human = catalog["human"].resolve().config
    assert human.accelerometer.white_noise_density == .08
    assert human.gyroscope.white_noise_density == .0175
    check_mode("ideal", 100, None, None)
    check_walk("ideal", "nominal", 0., 0.)
####
