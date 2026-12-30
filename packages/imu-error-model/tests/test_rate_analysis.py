import numpy as np
import pytest

from imu_error_model.analysis import AllanDeviation, AllanVariance, allan_deviation, allan_variance, analyze_rates
from imu_error_model.plot import plot_analysis


@pytest.mark.parametrize("overlap", [False, True])
def test_allan_pairs(overlap: bool) -> None:
    rates = np.array([1., 3., 5., 4., 7., 2., 9.])
    result = analyze_rates(np.column_stack((rates, rates * 2, rates + 1e6)), .25, [1, 2, 3], overlapping=overlap)
    for i, m in enumerate((1, 2, 3)):
        starts = range(0, len(rates) - 2*m + 1, 1 if overlap else m)
        changes = [rates[j+m:j+2*m].mean() - rates[j:j+m].mean() for j in starts]
        assert result.pair_count[i] == len(changes)
        expected = np.mean(np.square(changes)) / 2
        np.testing.assert_allclose(result.allan_variance[i], [expected, 4 * expected, expected])
    ####
    np.testing.assert_allclose(result.tau_s, [.25, .5, .75])
    np.testing.assert_allclose(result.white_noise_density[:, 0], result.allan_deviation[:, 0] * np.sqrt(result.tau_s))
    variance = allan_variance(rates, .25, [2], overlapping=overlap)
    deviation = allan_deviation(rates, .25, [2], overlapping=overlap)
    assert isinstance(variance, AllanVariance)
    assert isinstance(deviation, AllanDeviation)
    for curve in (variance, deviation):
        tau, values = curve
        np.testing.assert_allclose(tau, [.5])
        assert tau is curve.tau_s
        assert values is (curve.variance if isinstance(curve, AllanVariance) else curve.deviation)
    ####
    np.testing.assert_allclose(variance.variance, result.allan_variance[1, 0])
    np.testing.assert_allclose(deviation.deviation, result.allan_deviation[1, 0])
####


@pytest.mark.parametrize("length", [127, 128])
def test_welch_power_and_rate_statistics(length: int) -> None:
    rates = 3 + 2 * np.sin(2 * np.pi * 8 * np.arange(length * 4) / length)
    result = analyze_rates(rates, 1 / length, segment_length=length)
    assert result.frequency_hz[result.psd.argmax()] == 8
    np.testing.assert_allclose(result.psd.sum(), 2)
    np.testing.assert_allclose([result.mean, result.std, result.rms], [3, np.sqrt(2), np.sqrt(11)])
####


def test_density_conventions_and_nyquist() -> None:
    signal = np.random.default_rng(42).normal(0, 2, 65536)
    result = analyze_rates(signal, .01, [1, 10, 100], overlapping=True)
    np.testing.assert_allclose(result.white_noise_density, .2, rtol=.08)
    np.testing.assert_allclose(result.random_walk_per_sqrt_hour, 12, rtol=.08)
    np.testing.assert_allclose(result.psd[1:-1].mean(), .08, rtol=.05)
    alternating = analyze_rates([1, -1] * 64, .01)
    np.testing.assert_allclose(alternating.psd.sum() * 100 / 128, 1)
####


def test_invalid_records() -> None:
    for samples in ([1, 2, 3], [1, 2, 3, np.nan], np.empty((10, 0))):
        with pytest.raises(ValueError):
            analyze_rates(samples, .01)
        ####
    ####
    for clusters in ([], [1.5], [0], [3]):
        with pytest.raises(ValueError):
            allan_deviation(np.ones(4), .01, clusters)
        ####
    ####
    with pytest.raises(ValueError):
        analyze_rates(np.ones(4), np.inf)
    ####
    with pytest.raises(ValueError):
        analyze_rates(np.ones(4), .1, segment_length=5)
    ####
####


def test_plot_ideal_and_measured_rates() -> None:
    import matplotlib.pyplot as plt

    for rates in (np.zeros(128), np.random.default_rng(42).normal(size=(128, 3))):
        analysis = analyze_rates(rates, .01)
        figure = plot_analysis(analysis, unit="rad/s")
        figure.canvas.draw()
        assert len(figure.axes) == 3
        assert len(figure.axes[0].lines) == (3 if rates.ndim == 2 else 1)
        plt.close(figure)
        figure = plot_analysis(analysis, unit="rad/s", spectrum="asd")
        plotted = np.asarray(figure.axes[2].lines[0].get_ydata(), dtype=float)
        expected = analysis.psd.reshape(len(analysis.frequency_hz), -1)[1:, 0]
        np.testing.assert_allclose(np.square(plotted), expected)
        assert figure.axes[2].get_ylabel() == "rad/s/√Hz"
        plt.close(figure)
    ####
####


def test_missing_plot_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    monkeypatch.setitem(sys.modules, "matplotlib", None)
    monkeypatch.delitem(sys.modules, "matplotlib.pyplot", raising=False)
    result = analyze_rates([1, 2, 3, 4], .01)
    with pytest.raises(ImportError, match=r"imu-error-model\[plot\]"):
        plot_analysis(result, unit="rad/s")
    ####
####
