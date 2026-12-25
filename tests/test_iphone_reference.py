"""Study coefficients, profile isolation and analytical curves for the XR."""

import json
from pathlib import Path

import numpy as np

from examples.catalog_allan import predictions
from imu_error_model import catalog


def test_phone_studies_are_separate() -> None:
    source = Path(__file__).resolve().parents[1] / "research/evidence/iphone.json"
    evidence = json.loads(source.read_text(encoding="utf-8"))["devices"]
    assert {k: len(v) for k, v in evidence.items()} == {
        "Apple iPhone XR": 58,
        "Apple iPhone 13 Pro": 17,
        "Apple iPhone 4": 48,
    }
    xr = catalog.find(model="Apple iPhone XR")
    assert xr.name == "iphone_xr" and xr in catalog.debug_devices()
    assert xr.profiles == ("nominal", "bias_walk")
    assert xr.parameters["output_rate"].evidence == "assumed"
    assert xr.parameters["gyro_noise_z"].evidence == "reported"
    base, candidate = (xr.resolve(label).config for label in xr.profiles)
    curves, _ = predictions(candidate, 0.01)
    tau = np.asarray(curves.tau)
    for name, short, factor in [("accelerometer", "Accel", 1), ("gyroscope", "Gyro", 180 / np.pi)]:
        white, joint = getattr(base, name), getattr(candidate, name)
        assert white.bias_random_walk_density == 0
        assert white == joint.model_copy(update={"bias_random_walk_density": 0.0})
        assert joint.bias_std == joint.turn_on_bias_std == joint.flicker_bias_std == 0
        assert joint.measurement_range is None and not joint.apply_clipping
        assert joint.bias_correlation_time is None and joint.quantization_step is None
        for i, axis in enumerate("XYZ"):
            terms = {r["parameter"]: r["value"] for r in evidence["Apple iPhone XR"] if r["axis"] == axis}
            n = terms[short.lower() + "_white_noise_density"]
            k = terms[short.lower() + "_rate_random_walk_coefficient"]
            assert joint.bias_random_walk_density[i] == k
            np.testing.assert_allclose(joint.noise_covariance[i][i], n**2, rtol=1e-14)
            key = f"{short} {axis}"
            assert set(curves.components[key]) == {"White model", "Rate random walk"}
            np.testing.assert_allclose(curves.values[key], factor * np.sqrt(n**2 / tau + k**2 * tau / 3))
        ####
    ####
####
