"""The website must keep averaging times, recordings and elapsed projections distinct."""

from copy import copy

import numpy as np

from examples.catalog.classification import parameter_basis, vocabulary
from examples.catalog.experiments import analysis_examples, stochastic_reference
from examples.catalog_explorer import entries
from examples.catalog.projection import ELAPSED_S, accumulation_example, integral_variance
from imu_catalog.qualification.transitions import native_moments, native_window
from examples.qualification.horizon import window
from imu_error_model import AxisConfig
from imu_catalog import catalog
from imu_catalog.qualification import stress_case
from research.allan.validation.replay import integral_rtol


def test_basis_follows_configuration_before_evidence() -> None:
    assert parameter_basis("white", "disabled · zero", "component_proxy") == "off"
    assert parameter_basis("white", "derived", "component_proxy") == "proxy"
    assert parameter_basis("white", "assumed", "density") == "assumed"
    assert parameter_basis("white", "derived", "study_noise") == "source"
    assert parameter_basis("rate_random_walk", "assumed", "assembly_fit") == "fit"
    assert parameter_basis("turn_on", "estimate", "assembly_fit") == "estimate"
    assert parameter_basis("scale", "unreviewed", "walk") == "unknown"
####


def test_native_first_integrals_and_paper_example() -> None:
    reference = stochastic_reference()
    example = accumulation_example()
    assert example.reference_config and example.reference_config.gyroscope == reference
    (plot,) = example.plots
    dt = example.dt
    assert dt is not None and dt == 1 / 16 and plot.x[-1] == 86400
    assert plot.unit == "Angle σ (rad)"
    terms = {"startup": "Turn-on bias", "white": "White", "drift": "Gauss–Markov", "walk": "Walk", "flicker": "Flicker"}
    for i in (0, len(plot.x) // 2, -1):
        samples = round(plot.x[i] / dt)
        saved = window(reference, dt, samples, np.random.default_rng(472))
        calculated = native_window(reference, dt, samples)
        assert "rms" not in calculated and "record_s" not in calculated
        np.testing.assert_array_equal(calculated["sigma"], saved["sigma"][:2])
        for key, label in terms.items():
            np.testing.assert_array_equal(calculated["variance"][key], saved["variance"][key][:2])
            np.testing.assert_allclose(np.square(plot.lines[label][i]), saved["variance"][key][1][0], rtol=1e-12)
        ####
        np.testing.assert_allclose(plot.lines["Combined"][i], saved["sigma"][1][0], rtol=1e-12)
    ####
    for view in analysis_examples():
        assert view.samples and view.dt
        last = view.plots[0].extra_x["Simulation"][-1]
        assert view.disjoint_windows == view.samples // round(last / view.dt)
    ####
####


def test_white_and_startup_spread_follow_distinct_time_laws() -> None:
    cfg = AxisConfig(white_noise_density=0.002, turn_on_bias_std=(0.0, 0.1, 0.3))
    for seconds in (1, 10, 3600, 86400):
        by_term = integral_variance(native_moments(cfg, 1 / 2000, seconds * 2000))
        assert set(by_term) == {"white", "startup"}
        np.testing.assert_allclose(by_term["white"], seconds * 0.002**2, rtol=1e-12)
        np.testing.assert_allclose(by_term["startup"], np.square(np.array([0.0, 0.1, 0.3]) * seconds))
    ####
####


def test_projection_uses_profile_grid_and_respects_study_limits(monkeypatch, tmp_path) -> None:
    names = {
        "ideal",
        "intel_realsense_l515",
        "bmi085",
        "ADIS16477-2",
        "ADIS16470",
        "sbg_pulse_80",
        "hg1700ag58",
        "cat_3338538",
        "trimble_gs520",
    }
    offerings = tuple(o for o in catalog.offerings() if o.device in names and o.profile == "nominal")
    selection = copy(catalog)
    monkeypatch.setattr(selection, "offerings", lambda: offerings)
    # A clean checkout has no optional numerical reports.
    monkeypatch.chdir(tmp_path)
    data = {item.offering.device: item.horizon for item in entries(index=selection)}
    assert set(data) == names
    assert data["ideal"]["parameter_basis"]["gyro"]["white"] == "off"
    assert data["intel_realsense_l515"]["parameter_basis"]["gyro"]["white"] == "proxy"
    assert data["ADIS16470"]["parameter_basis"]["gyro"]["gauss_markov"] == "estimate"
    assert data["ADIS16470"]["parameter_basis"]["gyro"]["flicker"] == "assumed"
    guide = vocabulary()
    for device, h in data.items():
        assert h["usage"]["noise_input"] in guide["provenance"]["values"]
        for sensor, basis in h["parameter_basis"].items():
            assert all(term in basis for field in guide.values() for term in field.get("terms", []))
            assert set(basis.values()) <= guide["basis"]["values"].keys()
            for term, raw in h["process_evidence"][sensor].items():
                if raw.startswith("disabled"):
                    assert basis[term] == "off"
                ####
            ####
        ####
        assert h["physical_run_limit_s"] is None
        assert h["native_s"] is None and h["numerical_tau_s"] == []
        assert h["interval_review"]["gyro"]["cases"]["3600"]["elapsed_s"] == 3600
        projections = h["accumulation"]
        assert tuple(row["requested_s"] for row in projections) == ELAPSED_S
        for w in projections:
            assert w["elapsed_s"] == w["samples"] * h["usage"]["sample_period_s"]
            for sensor, field in (("gyro", "gyro_rad"), ("accel", "accel_m_s")):
                channel = w[sensor]
                assert np.isfinite(channel["sigma_si"]).all()
                assert bool(np.any(channel["sigma_si"])) == (device != "ideal")
                for key in ("scenario", "stress_case"):
                    if key not in h:
                        continue
                    ####
                    examples = h[key]["examples"]
                    alternatives = channel["alternatives_si"]
                    if not examples[0]["seconds"] <= w["elapsed_s"] <= examples[-1]["seconds"]:
                        assert key not in alternatives
                        continue
                    ####
                    assert key in alternatives
                    for sample in examples:
                        if sample["seconds"] == w["elapsed_s"]:
                            np.testing.assert_allclose(channel["sigma_si"], sample[field], rtol=2e-12)
                            np.testing.assert_array_equal(alternatives[key], sample["scenario_" + field])
                        ####
                    ####
                ####
            ####
        ####
    ####
    assembly = data["intel_realsense_l515"]
    assert "timing" not in assembly["interval_review"]["gyro"]["cases"]["3600"]
    assert len(data["ADIS16470"]["interval_review"]["gyro"]["cases"]["3600"]["timing"]) == 3
    assert assembly["source_record_s"] is None and not assembly["comparison"]
    assert not assembly["repeats"] and assembly["coverage"]["source_device"] == "bmi085"
    hour = next(row["gyro"] for row in assembly["accumulation"] if row["requested_s"] == 3600)
    component = catalog["intel_realsense_l515"].resolve().config.gyroscope
    stress = stress_case("intel_realsense_l515")
    assert stress
    dt = stress.document.sample_period_s
    expected = native_moments(stress.config.gyroscope, dt, round(3600 / dt))
    np.testing.assert_allclose(hour["sigma_si"], component.white_noise_density * np.sqrt(3600), rtol=1e-12)
    # Recomputing a saved projection compounds roundoff over native updates.
    # Apply the same pole-dependent roundoff budget as the evidence replay.
    np.testing.assert_allclose(
        hour["alternatives_si"]["stress_case"], expected.integral_sigma,
        rtol=integral_rtol(stress.config.gyroscope, dt, 3600), atol=0,
    )
    assert "scenario" not in data["ADIS16477-2"]["accumulation"][-1]["gyro"]["alternatives_si"]
    for trace in data["bmi085"]["repeats"]:
        assert trace["sensor"] == "accel" and trace["record_s"] == 10800
        assert trace["sample_hz"] == 100
        assert max(trace["points"]["tau_s"]) < trace["record_s"]
        np.testing.assert_allclose(np.square(trace["points"]["deviation"]), trace["points"]["variance"])
    ####
####
