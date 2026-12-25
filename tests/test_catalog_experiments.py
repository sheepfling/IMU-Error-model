"""Independent checks of the numerical figures supplied to the offline reader."""

import numpy as np

from examples.catalog_experiments import (
    electronics,
    experiments,
    frames,
    growth,
    noise,
    ou_variance,
    signatures,
    thermal,
    transfer,
)
from imu_error_model.processes import FlickerBiasProcess


def test_frames_and_rate_transfer() -> None:
    frame = frames(90, 0)
    assert "10.0 °/s" in frame.caption
    assert frame.arrow_angles is not None and frame.mount_outline is not None
    np.testing.assert_allclose(frame.arrow_angles, [-90, 0, 0], atol=1e-12)
    np.testing.assert_allclose(frame.mount_outline[0], [0.32, -0.46], atol=1e-12)
    np.testing.assert_allclose(frame.plots[0].extra_x["Body X"], [0.0, 0.0], atol=1e-15)
    np.testing.assert_allclose(frame.plots[0].lines["Sensor X"], [0.0, 1.0])
    for scale, bias, radial, y in [(0, 0.0, 0, 0), (10, -0.4, 0, 0), (-10, 0.4, 10, 3)]:
        response, residual = transfer(scale, bias, radial, y).plots
        x = np.array(response.x)
        expected = x * (1 + scale / 100) * (1 + radial / 100 * (x * x + y * y) / 25) + bias
        np.testing.assert_allclose(response.lines["Output"], expected, atol=1e-14)
        np.testing.assert_allclose(residual.lines["Output − ideal"], expected - x, atol=1e-14)
    ####
    assert electronics(5, 3, 0.8, True).plots[0].lines["Reported"][-1] == 3.2
    assert electronics(5, 3, 0, False).plots[0].lines["Reported"][-1] == 5
    temp = thermal(-2).plots
    assert temp[0].lines["Gain × input"][40] == 0
    assert temp[1].lines["Noise amplitude"][40] == 1
    assert growth("Acceleration", 1, 10).plots[1].lines["Constant bias"][-1] == 0.05
####




def test_independent_allan_variances_and_spectrum() -> None:
    tau = np.array([0.125, 2.0, 4.0, 100.0])
    terms = signatures(tau)
    np.testing.assert_allclose(terms["Flicker"][1], 0.002**2)
    np.testing.assert_allclose(terms["Combined"], sum(terms[k] for k in ("White", "Gauss–Markov", "Walk", "Flicker")))
    np.testing.assert_allclose(
        terms["Gauss–Markov"], [FlickerBiasProcess.allan_variance(0.002**2, 4.0, t) for t in tau], rtol=1e-10
    )
    np.testing.assert_allclose(ou_variance(np.array([1e-9]), 1.0, 1.0), [2e-9 / 3])
    psd, asd = experiments()["analysis"][:2]
    for k, line in psd.plots[1].lines.items():
        np.testing.assert_allclose(np.square(asd.plots[1].lines[k]), line)
    ####
    assert psd.plots[0].extra_x["Simulation"][-1] == 1024
    assert psd.plots[0].x[-1] == 1024
####




def test_time_scales_and_reproducibility() -> None:
    for hz in (16, 32):
        example = noise("White", 11, hz, 1)
        assert noise("White", 11, hz, 1) == example
        rate = np.array(example.plots[0].lines["Run 11"])
        increments = example.plots[1].lines["Increments"]
        np.testing.assert_array_equal(increments, rate / hz)
        # Five standard errors of a Gaussian sample variance, known zero mean.
        for series, variance in [(rate, 0.004**2 * hz), (increments, 0.004**2 / hz)]:
            assert abs(np.mean(np.square(series)) / variance - 1) < 5 * np.sqrt(2 / len(rate))
        ####
    ####
    for path in noise("Turn-on", 11, 16, 1).plots[0].lines.values():
        assert np.ptp(path) == 0
    ####
    np.testing.assert_allclose(noise("Gauss–Markov", 11, 16, 1).plots[1].lines["Theory"][63], np.exp(-1))
    np.testing.assert_allclose(noise("Walk", 11, 16, 1).plots[0].lines["+1σ"][-1], 0.004)
    for options in experiments().values():
        for row in options:
            for plot in row.plots:
                for label, values in plot.lines.items():
                    assert len(values) == len(plot.extra_x.get(label, plot.x))
                    assert np.all(np.isfinite(values))
                ####
            ####
        ####
    ####
####




def test_catalog_prediction_ends_independently_of_sampled_record() -> None:
    from examples.catalog_data import chart_data
    from imu_error_model import catalog

    profile = catalog["hg5700aa01"].resolve("nominal")
    data = chart_data(
        profile, None, None, device="hg5700aa01", name="nominal", device_seed=None, evidence="derived", proxy=False
    )
    prediction = data.figures[0].prediction
    variance = data.figures[1].prediction
    assert prediction and variance and prediction.tau[-1] == 36_000.0
    cfg = profile.config.gyroscope
    assert cfg.bias_correlation_time and isinstance(cfg.bias_std, float)
    tau = prediction.tau[-1]
    expected = cfg.white_noise_density**2 / tau + FlickerBiasProcess.allan_variance(
        cfg.bias_std**2, cfg.bias_correlation_time, tau
    )
    assert not cfg.flicker_bias_std
    np.testing.assert_allclose(prediction.values["Gyro X"][-1], np.degrees(np.sqrt(expected)))
    np.testing.assert_allclose(variance.values["Gyro X"], np.square(prediction.values["Gyro X"]))
####
