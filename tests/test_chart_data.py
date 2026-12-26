"""Check exported chart data against independent calls into the scientific API."""

import base64
from copy import copy
import gzip
from zlib import crc32

import numpy as np
import pytest

from examples.catalog.data import ChartData
from examples.catalog_explorer import entries
from examples.qualification.qualify_catalog import record
from imu_error_model import catalog
from imu_error_model.analysis import analyze_rates


@pytest.mark.parametrize(
    "device,method",
    [("ADIS16500", "nominal"), ("ADIS16470", "band_density"), ("cat_3338538", "stochastic"), ("ideal", "nominal")],
)
def test_exported_curves(monkeypatch, tmp_path, device, method) -> None:
    offering = next(o for o in catalog.offerings() if o.device == device and o.profile == method)
    # Limit the renderer only. Keep the full published catalog available for the ingestion review.
    selection = copy(catalog)
    monkeypatch.setattr(selection, "offerings", lambda: (offering,))
    path = tmp_path / "catalog-data"
    (item,) = entries(index=selection, samples=256, dataset_dir=path)
    blob = (path / "0.js").read_text().split('"')[1]
    data = ChartData.model_validate_json(gzip.decompress(base64.b64decode(blob)))
    assert not item.chart_blob
    assert (data.device, data.profile, data.seed) == (device, method, crc32(device.encode()))
    assert data.proxy == device.startswith("cat_")
    assert data.device_seed == (117 if method == "stochastic" else None)
    profile = catalog[device].resolve(method, seed=data.device_seed)
    dt = profile.sample_period_s
    assert data.duration_s == data.samples * dt
    assert data.seed is not None
    raw = record(profile.config, dt, data.seed, data.samples)
    error = raw - [0, 0, 9.80665, 0, 0, 0]
    plots = {f.title: f for f in data.figures}
    assert len(plots) == 8
    tau = np.asarray(plots["Allan variance"].x)
    rates = analyze_rates(raw, dt, np.rint(tau / dt).astype(int), overlapping=True, segment_length=32)
    np.testing.assert_array_equal(data.pairs, rates.pair_count)
    np.testing.assert_array_equal(plots["Power spectral density"].x, rates.frequency_hz)
    assert plots["Allan variance"].units["Gyro"] == "(°/s)²"
    assert plots["Integrated drift"].units["Accel"] == "m/s"
    for i, channel in enumerate(["Accel X", "Accel Y", "Accel Z", "Gyro X", "Gyro Y", "Gyro Z"]):
        factor = np.rad2deg(1.0) if i >= 3 else 1.0
        for title, matrix, exponent in [
            ("Rate error", error, 1),
            ("Integrated drift", np.cumsum(error, axis=0) * dt, 1),
            ("Allan variance", rates.allan_variance, 2),
            ("Allan deviation", rates.allan_deviation, 1),
            ("Amplitude spectral density", rates.amplitude_spectral_density, 1),
            ("Power spectral density", rates.psd, 2),
        ]:
            np.testing.assert_allclose(
                plots[title].traces[0].values[channel], matrix[:, i] * factor**exponent, rtol=1e-15, atol=0
            )
        ####
        density = data.channels[channel].walk / 60
        np.testing.assert_allclose(plots["Allan deviation"].traces[1].values[channel], density / np.sqrt(tau))
        np.testing.assert_allclose(plots["Power spectral density"].traces[1].values[channel][1:-1], 2 * density**2)
        expected = np.abs(np.fft.rfft(error[:64, i] - error[:64, i].mean()))[1:] * factor / 32
        expected[-1] /= 2
        np.testing.assert_allclose(plots["FFT amplitude"].traces[0].values[channel], expected, atol=1e-14)
        if data.proxy:
            bounds = plots["Allan deviation"].traces[2:]
            assert [t.name for t in bounds] == ["Low assumption", "High assumption"]
            assert bounds[0].values[channel][0] <= density / np.sqrt(tau[0]) <= bounds[1].values[channel][0]
        ####
    ####
####
