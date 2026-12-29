"""Validate exported experiments through the actual profile loader and sampler."""

import json
from io import StringIO

import numpy as np
import pytest

from examples.studies.thermal_study import ROOT, studies
from imu_error_model import ImuModel, load_profile_document_stream
from imu_catalog import catalog

TRACES = json.loads((ROOT / "research/evidence/data/traces.json").read_text(encoding="utf-8"))


def test_thermal_exports_reproduce_response() -> None:
    results = studies(TRACES)
    assert len(results) == 14
    assert sum(len(item["trials"]) for item in results.values()) == 22
    for name, study in results.items():
        baseline = catalog[name].resolve()
        channel = study["sensor"].lower()
        for trial in study["trials"]:
            loaded = load_profile_document_stream(StringIO(json.dumps(trial["document"])))
            assert not loaded.metadata.active and "experimental" in loaded.metadata.tags
            assert "white_noise_only" not in loaded.metadata.tags
            assert loaded.sample_period_s == baseline.sample_period_s
            config = loaded.config.model_dump()
            orig = baseline.config.model_dump()
            for field in ["thermal_scale_factor_coefficient", "scale_factor"]:
                assert orig[channel][field] == 0
                config[channel][field] = 0.0
            ####
            assert config == orig
            # Identical white-noise draws isolate the deterministic increment.
            dt = loaded.sample_period_s
            rot = np.array([[np.cos(dt), -np.sin(dt), 0], [np.sin(dt), np.cos(dt), 0], [0, 0, 1]])
            for temp, percent in trial["curve"][::4] + [[None, trial["gain_ppm_at_25"] / 10000]]:
                samples = []
                for profile in (baseline, loaded):
                    model = ImuModel(profile.config, np.random.default_rng(77))
                    model.measure(0, np.zeros(3), np.eye(3))
                    out = model.measure(dt, dt * np.ones(3), rot, temperature_celsius=temp)
                    samples.append(out.delta_theta[2] if channel == "gyroscope" else out.delta_v[0])
                ####
                np.testing.assert_allclose((samples[1] - samples[0]) / dt, percent / 100, atol=1e-12)
            ####
        ####
    ####
####




def test_sweep_model_selection() -> None:
    data = studies(TRACES)
    for name, study in data.items():
        if study["sensor"] == "Gyroscope":
            assert name.startswith("ADIS164")
            assert study["sweep_offset_ppm"] is None
            continue
        ####
        warm, cool = study["trials"]
        assert warm["label"] == "Cold to hot" and cool["label"] == "Hot to cold"
        assert warm["slope_ppm_per_c"] == cool["slope_ppm_per_c"]
        assert warm["gain_ppm_at_25"] > cool["gain_ppm_at_25"]
        for scores in study["blocked_rms_ppm"].values():
            assert scores["parallel"] < scores["separate"] < scores["pooled"]
        ####
    ####
    assert data["ADIS16505-1"]["single_value_floor_ppm"] == pytest.approx(59.011, abs=0.001)
    assert data["ADIS16505-1"]["sweep_offset_ppm"] == pytest.approx(118.522, abs=0.001)
    assert data["ADIS16505-1"]["blocked_rms_ppm"]["4"]["parallel"] == pytest.approx(31.333, abs=0.001)
    assert data["ADIS16475-1"]["trials"][0]["slope_ppm_per_c"] == pytest.approx(5.295, abs=0.001)
####




def test_fail_closed_on_unsupported_inputs() -> None:
    for changes in ({"unit": "°/s"}, {"series": {"Mean": [[-19, 0], [60, 1]]}}, {"url": "https://example.org"}):
        with pytest.raises(ValueError):
            studies([{**TRACES[0], **changes}, *TRACES[1:]])
        ####
    ####
####
