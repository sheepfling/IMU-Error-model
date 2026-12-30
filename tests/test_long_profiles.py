"""Long-duration experimental profile screening and export contract."""

import io
import json

import numpy as np

from examples.qualification.horizon import studies, window
from imu_error_model import load_profile_document_stream
from imu_catalog import catalog
from research.allan.long_profiles import HERE, prepare


def test_long_duration_gate_and_export() -> None:
    growth = json.loads((HERE / "reviewed/growth.json").read_bytes())["studies"]
    accepted = set()
    for name, study in studies().items():
        doc, scores = prepare(name, study, growth[name])
        if not doc:
            assert any(score["failures"] for score in scores.values())
            continue
        ####
        accepted.add(name)
        p = load_profile_document_stream(io.StringIO(doc.model_dump_json()))
        assert not p.metadata.active
        for sensor, field in (("gyro", "gyroscope"), ("accel", "accelerometer")):
            base = getattr(catalog[name].resolve().config, field)
            axis = getattr(p.config, field)
            for key in ("turn_on_bias_std", "noise_covariance", "white_noise_density", "measurement_range", "apply_clipping"):
                assert getattr(axis, key) == getattr(base, key)
            ####
            score = scores[sensor]
            assert score["validation"] < 0.8 * score["baseline_test"]
            assert score["tail"] <= 0.15
            for label, row in score["late"]["axes"].items():
                assert row["log_rms"] <= 0.15
                assert row["log_rms"] < score["baseline"]["axes"][label]["log_rms"]
            ####
        ####
    ####
    assert len(accepted) == 10
    assert {"ADIS16470", "ADIS16500", "sbg_pulse_80"} <= accepted
    assert not {"sbg_pulse_40_v2", "ADIS16475-1", "sbg_pulse_20"} & accepted
####


def test_long_duration_growth_and_projection() -> None:
    name = "ADIS16470"
    growth = json.loads((HERE / "reviewed/growth.json").read_bytes())["studies"]
    doc, scores = prepare(name, studies()[name], growth[name])
    assert doc
    score = scores["gyro"]
    assert score["baseline"]["axes"]["unspecified"]["model_ratio"] < 1
    assert 1.3 < score["late"]["axes"]["unspecified"]["model_ratio"] < 1.4
    assert score["late"]["max_s"] < 7200
    assert np.all(np.asarray(doc.gyroscope.bias_random_walk_density) > 0)
    assert doc.accelerometer.bias_random_walk_density == 0
    result = window(doc.gyroscope, doc.sample_period_s, round(7200 / doc.sample_period_s), np.random.default_rng(31))
    np.testing.assert_allclose(result["rms"][0], result["sigma"][0], rtol=0.08)
####
