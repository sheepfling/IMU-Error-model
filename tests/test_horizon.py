"""Independent oracles for long-duration propagation and exact sample order."""

from math import sqrt

import numpy as np
import pytest

from examples.qualification.horizon import EnsembleWindow, simulate_window, support, timing_study, transition, walk_sensitivity, window
from examples.qualification.horizon_native import Native, continuous
from examples.catalog.projection import interval_review
from imu_error_model.processes import flicker_component_parameters
from imu_catalog.qualification.transitions import native_moments
from imu_error_model import AxisConfig, ImuConfig, ImuModel
from imu_catalog import catalog


@pytest.mark.parametrize("time", [None, 0.0, 0.07, 3600.0])
@pytest.mark.parametrize("count", [1, 17, 50])
def test_exact_native_integral_moments(time: float | None, count: int) -> None:
    dt = 0.01
    phi = 1 if time is None else 0 if time == 0 else np.exp(-dt / time)
    q = dt if time is None else 1 / dt if time == 0 else -np.expm1(-2 * dt / time)
    t = np.arange(count)
    # Direct triangular Jacobian from every native innovation to every state.
    active = t[:, None] >= t
    jac = active * phi ** np.maximum(t[:, None] - t, 0)
    weights = np.vstack([t == count - 1, np.full(count, dt), (count - t - 0.5) * dt**2])
    a, cov = transition(dt, count, time)
    np.testing.assert_allclose(a[:, 0], weights @ phi ** (t + 1), rtol=1e-12)
    np.testing.assert_allclose(cov, q * (weights @ jac) @ (weights @ jac).T, rtol=1e-12, atol=1e-20)
####


def test_two_hour_mixed_signatures() -> None:
    c = AxisConfig(
        white_noise_density=0.01,
        bias_std=0.001,
        bias_correlation_time=400,
        bias_random_walk_density=1e-5,
        turn_on_bias_std=0.003,
        flicker_bias_std=0.0005,
        flicker_min_correlation_time=1,
        flicker_max_correlation_time=1000,
    )
    short, long = [window(c, 0.0005, t * 2000, np.random.default_rng(67)) for t in (1800, 7200)]
    assert long["record_s"] == 115200
    terms = long["variance"]
    assert terms["white"][0][0] == pytest.approx(0.01**2 / 7200)
    assert terms["startup"][0][0] == 0
    assert terms["startup"][2][0] == pytest.approx((0.003 * 7200**2 / 2) ** 2)
    assert terms["walk"][0][0] == pytest.approx(4 * short["variance"]["walk"][0][0])
    assert terms["drift"][0][0] < short["variance"]["drift"][0][0]
    assert terms["flicker"][0][0] > 0
    np.testing.assert_allclose(long["sigma"][0], long["continuous_deviation"], rtol=1e-6)
    np.testing.assert_allclose(np.sum(list(terms.values()), axis=0), np.square(long["sigma"]))
    assert long == window(c, 0.0005, 14400000, np.random.default_rng(67))
####


def test_fast_stream_matches_full_scalar_including_state_and_electronics() -> None:
    axis = AxisConfig(
        noise_covariance=((0.01, 0.002, 0), (0.002, 0.02, 0), (0, 0, 0.01)),
        turn_on_bias_std=0.01,
        bias_std=0.001,
        bias_correlation_time=2,
        bias_random_walk_density=0.0002,
        flicker_bias_std=0.003,
        flicker_min_correlation_time=0.02,
        flicker_max_correlation_time=1,
    )
    cfg = ImuConfig(
        accelerometer=axis,
        gyroscope=axis.model_copy(update={"measurement_range": 0.4, "apply_clipping": True, "quantization_step": 0.05}),
    )
    dt = 1 / 128
    m = ImuModel(cfg, np.random.default_rng(32))
    m.measure(0, np.zeros(3), np.eye(3))
    stream = Native(m.snapshot(), dt)
    for start in (0, 512):
        values, hits = stream.sample(512)
        assert hits[3:].min() > 0
        for j, row in enumerate(values):
            y = m.measure((start + j + 1) * dt, np.zeros(3), np.eye(3)).to_si(cfg)
            np.testing.assert_allclose(row, np.r_[y.acceleration, y.angular_rate], rtol=1e-11, atol=1e-13)
        ####
        state = stream.checkpoint((start + 512) * dt)
        assert state.rng_state == m.snapshot().rng_state
        stream = Native(state, dt)
    ####
####


def test_constant_startup_cancels_and_does_not_reset() -> None:
    cfg = ImuConfig(accelerometer=AxisConfig(turn_on_bias_std=0.01))
    result = continuous(cfg, 1 / 8, 25)
    assert result["samples"] == 57600
    np.testing.assert_allclose(result["position_m"][-1], np.array(result["integral"][-1][:3]) * 3600, rtol=1e-10)
    np.testing.assert_allclose(list(result["allan"].values()), 0, atol=1e-12)
####


def test_unidentified_trace_no_extrapolation() -> None:
    source = support("ADIS16470", "gyro", catalog["ADIS16470"].resolve().config.gyroscope)
    assert source and source["last_s"] == source["max_s"] < 7200
    assert source["axes"]["unspecified"]["figure_ratio"] > 1
    assert source["axes"]["unspecified"]["model_ratio"] < 1
####


@pytest.mark.parametrize("hours", [2, 4, 8, 12, 24])
def test_long_windows_follow_discrete_white_and_walk_moments(hours: int) -> None:
    # Independent closed form for a post-update walk sampled at the native rate.
    dt = 0.0005
    tau = hours * 3600
    count = round(tau / dt)
    c = AxisConfig(white_noise_density=0.01, bias_random_walk_density=1e-5, turn_on_bias_std=0.003)
    result = window(c, dt, count, np.random.default_rng(hours))
    terms = result["variance"]
    assert result["record_s"] == 16 * tau
    assert result["native_samples"] == count
    assert terms["white"][0][0] == pytest.approx(0.01**2 / tau, rel=1e-10, abs=0)
    assert terms["walk"][0][0] == pytest.approx(1e-10 * (tau / 3 + dt / (6 * count)), rel=1e-10)
    assert terms["walk"][1][0] == pytest.approx(1e-10 * dt**3 * count * (count + 1) * (2 * count + 1) / 6)
    assert terms["startup"][2][0] == pytest.approx((0.003 * tau**2 / 2) ** 2)
    np.testing.assert_allclose(result["rms"][0], result["sigma"][0], rtol=0.08)
####


def test_day_window_preserves_slow_dynamics() -> None:
    c = AxisConfig(
        bias_std=0.003, bias_correlation_time=3600, flicker_bias_std=0.001,
        flicker_min_correlation_time=1, flicker_max_correlation_time=10000,
    )
    result = window(c, 0.0005, 172800000, np.random.default_rng(11))
    np.testing.assert_allclose(result["sigma"][0], result["continuous_deviation"], rtol=1e-6)
    np.testing.assert_allclose(result["rms"][0], result["sigma"][0], rtol=0.08)
####


def test_sensitivity_matches_explicit_independent_walk() -> None:
    cfg = catalog["ADIS16470"].resolve().config.gyroscope
    dt = 0.0005

    def windows(axis: AxisConfig) -> dict[int, EnsembleWindow]:
        """Map requested seconds to seeded XYZ windows on the same sample grid."""
        return {t: simulate_window(axis, dt, int(t / dt), np.random.default_rng(t)) for t in (7200, 86400)}
    ####

    original = windows(cfg)
    stress = walk_sensitivity(original, dt)
    assert stress is not None
    q = stress["driving_density_si_per_sqrt_s"]
    explicit = AxisConfig.model_validate(dict(cfg.model_dump(), bias_random_walk_density=q))
    actual = windows(explicit)
    for a, b in zip(stress["windows"], actual.values(), strict=True):
        np.testing.assert_allclose(a["sigma"], b.sigma, rtol=1e-10)
    ####
    assert walk_sensitivity(actual, dt) is None
    assert walk_sensitivity(windows(AxisConfig()), dt) is None
    assert cfg.bias_random_walk_density == 0
    np.testing.assert_allclose(actual[7200].allan_deviation, np.sqrt(2) * original[7200].allan_deviation)
####


def test_same_variance_timing_trials_replace_only_stationary_biases() -> None:
    axis = AxisConfig(
        white_noise_density=.001, bias_std=(.001, .002, 0), bias_correlation_time=100,
        bias_random_walk_density=(1e-6, 2e-6, 0), turn_on_bias_std=.0001,
        flicker_bias_std=(.0005, .0001, 0), flicker_min_correlation_time=1,
        flicker_max_correlation_time=1000, flicker_components=6,
    )
    dt, n = 10., 37
    w = native_moments(axis, dt, n)
    cases = timing_study(axis, dt, w)
    assert [r["correlation_s"] for r in cases] == [3600, 43200]
    _, levels = flicker_component_parameters(axis)
    expected_variance = np.square(axis.bias_std) + np.sum(np.square(levels), axis=0)
    keep = np.sum([w.variance[k] for k in ("white", "walk", "startup")], axis=0)
    # Direct covariance of adjacent discrete averages, independent of block propagation.
    t = dt*np.arange(2*n)
    weights = np.array([np.r_[-np.ones(n), np.ones(n)]/(n*sqrt(2)), np.r_[dt*np.ones(n), np.zeros(n)]])
    for trial in cases:
        np.testing.assert_allclose(np.square(trial["stationary_rms_si"]), expected_variance)
        cov = np.exp(-np.abs(t[:, None]-t)/trial["correlation_s"])
        replaced = np.outer(np.diag(weights @ cov @ weights.T), expected_variance)
        np.testing.assert_allclose(np.square([trial["allan_si"], trial["integral_si"]]), keep[:2]+replaced, rtol=1e-11)
        for values, ratios, ref in (
            (trial["allan_si"], trial["allan_ratio"], w.allan_deviation),
            (trial["integral_si"], trial["integral_ratio"], w.integral_sigma),
        ):
            assert ratios[2] is None
            np.testing.assert_allclose(np.array(ratios[:2], dtype=float), np.divide(values[:2], ref[:2]))
        ####
    ####
    assert axis.bias_correlation_time == 100 and "flicker" in w.variance
####


def test_timing_study_preserves_a_matched_ou_and_omits_white_and_walk_only_channels() -> None:
    for cfg in (AxisConfig(), AxisConfig(white_noise_density=.01), AxisConfig(bias_std=.1),
                AxisConfig(bias_random_walk_density=.1, turn_on_bias_std=.003)):
        w = native_moments(cfg, .01, 2400)
        assert not timing_study(cfg, .01, w)
    ####
    cfg = AxisConfig(bias_std=.003, bias_correlation_time=3600, turn_on_bias_std=.002)
    w = native_moments(cfg, .0005, 172800000)
    trials = timing_study(cfg, .0005, w)
    for ratios in (trials[0]["integral_ratio"], trials[0]["allan_ratio"]):
        np.testing.assert_allclose(np.array(ratios, dtype=float), 1., rtol=1e-14)
    ####
    series = interval_review(cfg, .0005, {86400: w}, hardware=True)["cases"]["86400"]["timing"]
    assert series[0] == {"allan_si": w.allan_deviation.tolist(), "integral_si": w.integral_sigma.tolist()}
    assert series[1:] == trials and series[2]["allan_ratio"][0] > 2
####


def test_run_interval_sensitivity() -> None:
    axis = AxisConfig(white_noise_density=0.01, bias_std=0.003, bias_correlation_time=300, turn_on_bias_std=0.4)
    times = [1, 7200, 86400]
    windows = {t: native_moments(axis, 1, t) for t in times}
    cases = interval_review(axis, 1, windows, hardware=True)["cases"]
    for t in times:
        case = cases[str(t)]
        np.testing.assert_allclose(case["white_equivalent_offset_si"], 0.01 / np.sqrt(t))
        # Direct sum of discrete stationary autocovariances over the integral.
        lag = np.arange(1, t)
        normalized_variance = t + 2 * np.sum((t - lag) * np.exp(-lag / 300))
        np.testing.assert_allclose(case["persistent_to_stationary_drift"], t / np.sqrt(normalized_variance))
    ####
####
