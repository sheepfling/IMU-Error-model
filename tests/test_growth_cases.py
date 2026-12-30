"""Long-run alternatives keep the same short-term input and stay unqualified."""

import numpy as np
import pytest

from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_error_model.processes import flicker_component_parameters
from imu_catalog.qualification import growth_case, model_guide, profile_scope, run_scenario, stress_case, walk_case
from imu_catalog.qualification.engineering import with_startup
from imu_catalog.qualification.transitions import native_moments
from imu_catalog.qualification.walk import walk_axes
from research.allan.models.hg1700 import inputs
from research.allan.models.run_scenarios import remove_reversion


def test_growth_examples_reproduce_native_integrals() -> None:
    cases = [s for d in catalog if (s := growth_case(d))]
    assert {case.kind for case in cases} == {"slow_walk", "family_stress", "drift_stress"}
    for case in cases:
        assert case.physical_run_limit_s is None and not case.document.metadata.active
        base = catalog[case.device].resolve().config
        parent = run_scenario(case.device)
        assert parent is not None
        dt = case.document.sample_period_s
        for original, before, axis, gyro in (
            (base.gyroscope, parent.config.gyroscope, case.config.gyroscope, True),
            (base.accelerometer, parent.config.accelerometer, case.config.accelerometer, False),
        ):
            assert axis.white_noise_density == original.white_noise_density
            if case.kind == "slow_walk":
                t, s = flicker_component_parameters(before)
                times, sigmas = flicker_component_parameters(axis)
                np.testing.assert_allclose(times, t[:-1])
                np.testing.assert_allclose(sigmas, s[:-1])
                assert t[-1] == 10000 and axis.turn_on_bias_std == pytest.approx(s[-1])
                assert walk_axes(axis).all()
            elif case.kind == "family_stress":
                if not gyro:
                    assert axis.bias_random_walk_density == np.median(inputs()["Yi_Allan"]["accel"]["K"])
                else:
                    assert axis == before
                ####
            else:
                assert original.bias_correlation_time is not None
                expected = remove_reversion(original, dt, original.bias_correlation_time)
                assert axis == expected
            ####
            for row in case.examples:
                actual = native_moments(axis, dt, round(row.seconds / dt))
                reported = row.scenario_gyro_rad if gyro else row.scenario_accel_m_s
                np.testing.assert_allclose(reported, actual.integral_sigma, rtol=1e-9)
            ####
        ####
    ####
####


def test_walk_stress_only_changes_missing_axes_at_declared_crossover() -> None:
    cases = [s for d in catalog if (s := walk_case(d))]
    assert {"bmi088", "hg1700ag58", "sbg_pulse_40_v2"} <= {case.device for case in cases}
    for case in cases:
        parent = stress_case(case.device) or run_scenario(case.device)
        assert parent is not None
        dt = case.document.sample_period_s
        assert case.physical_run_limit_s is None and not case.document.metadata.active
        for before, after in (
            (parent.config.gyroscope, case.config.gyroscope),
            (parent.config.accelerometer, case.config.accelerometer),
        ):
            assert before.model_copy(update={"bias_random_walk_density": after.bias_random_walk_density}) == after
            assert walk_axes(after).all()
            old = native_moments(before, dt, round(7200 / dt))
            new = native_moments(after, dt, round(7200 / dt))
            np.testing.assert_allclose(
                new.allan_deviation**2, old.allan_deviation**2 * np.where(walk_axes(before), 1, 2), rtol=1e-12, atol=0
            )
        ####
        assert type(case).model_validate_json(case.model_dump_json()) == case
    ####
####


def test_walk_mask_handles_legacy_bias() -> None:
    gm = AxisConfig(bias_std=1.0, bias_correlation_time=60)
    assert not walk_axes(gm).any()
    legacy = AxisConfig(bias_std=(0, 1, 0))
    assert walk_axes(legacy).tolist() == [False, True, False]
####


def test_honeywell_conditions_keep_grade_inputs_and_replace_only_one_mode() -> None:
    conditions: set[str] = set()
    for row in catalog.offerings():
        if not row.device.startswith("hg"):
            continue
        ####
        guide = model_guide(row.device, row.profile)
        case = guide.extended
        conditions.add(row.profile)
        if row.profile == "random_walk":
            assert case is None
            continue
        ####
        assert case and case.profile == row.profile
        assert case.document.sample_period_s == guide.selected.sample_period_s
        assert case.physical_run_limit_s is None and case.comparison_at(86400)
        assert not case.document.metadata.active and case.warning.strip()
        assert type(case).model_validate_json(case.model_dump_json()) == case
        if row.device.startswith("hg1700"):
            study = stress_case(row.device, row.profile)
            assert study and case.kind == "walk_stress"
            assert case.config.accelerometer == study.config.accelerometer
            assert not walk_axes(study.config.gyroscope).any()
            assert walk_axes(case.config.gyroscope).all()
        elif case.kind == "slow_walk":
            stationary = run_scenario(row.device, row.profile)
            assert stationary
            scope = profile_scope(row.device, row.profile)
            for axis, ref, scale in (
                (stationary.config.gyroscope, scope.gyro.stability, np.pi / 180 / 3600),
                (stationary.config.accelerometer, scope.accel.stability, 9.80665e-6),
            ):
                assert ref and not ref.is_allan_minimum
                level = ref.xyz[0] * scale
                if row.device.startswith("hg1930"):
                    # Only this family treats its stability entry as an Allan coefficient.
                    assert axis.flicker_bias_std == pytest.approx(level * 0.664, rel=1e-9, abs=0)
                else:
                    _, sigmas = flicker_component_parameters(axis)
                    assert np.linalg.norm(sigmas) == pytest.approx(level, rel=1e-9, abs=0)
                ####
            ####
        ####
        if row.profile == "nominal":
            continue
        ####
        parent = run_scenario(row.device, row.profile)
        assert parent and case.kind == "slow_walk"
        assert case.base_sha256 == parent.base_sha256
        assert case.document.metadata.sources == parent.document.metadata.sources
        dt = case.document.sample_period_s
        adjusted = with_startup(guide.selected.config, case, gyro_rad_s=0., accel_m_s2=0.)
        for axis, original, reference, adjusted_axis in (
            (case.config.gyroscope, guide.selected.config.gyroscope, parent.config.gyroscope, adjusted.gyroscope),
            (case.config.accelerometer, guide.selected.config.accelerometer, parent.config.accelerometer, adjusted.accelerometer),
        ):
            assert axis.noise_covariance == original.noise_covariance
            assert axis.white_noise_density == original.white_noise_density
            assert adjusted_axis == axis
            t, a = flicker_component_parameters(reference)
            times, sigmas = flicker_component_parameters(axis)
            np.testing.assert_allclose(times, t[:-1])
            np.testing.assert_allclose(sigmas, a[:-1])
            assert t[-1] == 10000
            assert axis.turn_on_bias_std == pytest.approx(a[-1])
            assert isinstance(axis.bias_random_walk_density, float)
            assert axis.bias_random_walk_density**2 * dt == pytest.approx(
                -np.expm1(-2 * dt / t[-1]) * a[-1]**2, abs=0, rel=1e-10
            )
        ####
    ####
    assert {"nominal", "full_temperature", "ten_year", "standard", "random_walk"} <= conditions
####
