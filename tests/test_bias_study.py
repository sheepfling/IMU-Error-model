"""Validate digitized means, reference anchoring and inactive profile exports."""

import json
from io import StringIO

import numpy as np
import pytest

from examples.bias_study import bias_studies, curvature, screen, sweep_gap, ROOT
from imu_error_model import ImuModel, catalog, load_profile_document_stream


def test_mean_bias_evidence() -> None:
    rows = bias_studies()
    assert len(rows) == 22
    editions = json.loads((ROOT / "examples/imu_profiles/archive_checks.json").read_text())
    assert len({name for r in rows for name in r["devices"]}) == 15
    assert len({name for r in rows for name in r["documents"]}) == 12
    assert sum(bool(r["documents"]) for r in rows) == 13
    assert sum(len(r["documents"]) for r in rows) == 17
    for row in rows:
        edition = editions[row["url"].split("#")[0]]
        assert edition["sha256"] == row["sha256"] and edition["edition"] == row["edition"]
        assert row["url"].endswith(f"#page={row['pdf_page']}")
        fit = row["fit"]
        assert bool(row["documents"]) == all(
            fit["baseline_rms"] - e > row["half_stroke"]["y"] for e in fit["blocked_rms"].values()
        )
        x, y = np.array(sorted(row["series"]["Mean"])).T
        assert np.interp(25, x, y) == fit["reference_at_25"]
        assert dict(fit["curve"])[25] == fit["reference_at_25"]
    ####
    assert rows[0]["fit"]["slope"] == pytest.approx(0.00109, abs=0.000002)
    assert rows[1]["unit"] == "mg"
    assert rows[1]["fit"]["slope"] == pytest.approx(0.01196, abs=0.00001)
    assert not any(r["documents"] for r in rows if r["device"].startswith("ADIS16505"))
####




@pytest.mark.parametrize("quadratic", [False, True])
def test_bias_increment_with_identical_noise(quadratic: bool) -> None:
    key = "quadratic_documents" if quadratic else "documents"
    count = 0
    for row in bias_studies():
        factor = {"mg": 0.00980665, "mm/s²": 0.001, "°/s": np.pi / 180}[row["unit"]]
        sensor = row["channel"].lower()
        for name, document in row[key].items():
            count += 1
            loaded = load_profile_document_stream(StringIO(json.dumps(document)))
            assert not loaded.metadata.active and "thermal_bias" in loaded.metadata.tags
            base = catalog[name].resolve()
            dt = loaded.sample_period_s
            assert dt == base.sample_period_s
            config = loaded.config.model_dump()
            coeff = config[sensor]["thermal_bias_coefficient"]
            b = config[sensor].pop("thermal_bias_quadratic_coefficient", 0.0)
            first, second = row["curvature"]["coefficients"] if quadratic else (row["fit"]["slope"], 0.0)
            np.testing.assert_allclose([coeff, b], [first * factor, second * factor])
            config[sensor]["thermal_bias_coefficient"] = base.config.model_dump()[sensor]["thermal_bias_coefficient"]
            assert config == base.config.model_dump()
            models = [ImuModel(p.config, np.random.default_rng(31)) for p in (base, loaded)]
            for model in models:
                model.measure(0, np.zeros(3), np.eye(3))
            ####
            curve = row["curvature" if quadratic else "fit"]["curve"]
            for i, (t, value) in enumerate([(None, row["fit"]["reference_at_25"]), *curve], 1):
                outputs = [m.measure(i * dt, np.zeros(3), np.eye(3), temperature_celsius=t) for m in models]
                delta = [s.delta_v if sensor == "accelerometer" else s.delta_theta for s in outputs]
                response = (delta[1] - delta[0]) / dt / getattr(base.config, sensor).output_scale
                u = (25 if t is None else t) - 25
                np.testing.assert_allclose(response, coeff * u + b * u**2, atol=1e-12)
                np.testing.assert_allclose(response, (value - row["fit"]["reference_at_25"]) * factor, atol=1e-12)
            ####
        ####
    ####
    assert count == (6 if quadratic else 17)
####




def test_screen_rejects_extrapolation_and_incompatible_units() -> None:
    row = bias_studies()[0]
    for override in ({"unit": "%"}, {"unit": "mg"}, {"series": {"Mean": [[0, 0], [55, 1]]}}):
        with pytest.raises(ValueError):
            screen({**row, **override})
        ####
    ####
####




def test_quadratic_challenge() -> None:
    rows = bias_studies()
    assert {(r["device"], r["figure"]) for r in rows if r["curvature"]["clears_stroke"]} == {
        ("ADIS16505-1", 10),
        ("ADIS16507-1", 10),
        ("ADIS16507", 25),
        ("ADIS16500", 17),
    }
    for r in rows:
        scores = r["curvature"]["scores"]
        assert len(scores) == 6
        for k in ("3", "4", "5"):
            assert scores[f"5C_{k}fold"]["linear"] == pytest.approx(r["fit"]["blocked_rms"][k])
        ####
    ####
    row = rows[0]
    row["series"]["Mean"] = [[t, 7 + 0.01 * (t - 25) - 0.002 * (t - 25) ** 2] for t in range(-5, 61, 5)]
    row["fit"] = screen(row)
    result = curvature(row)
    np.testing.assert_allclose(result["coefficients"], [0.01, -0.002])
    assert max(s["quadratic"] for s in result["scores"].values()) < 1e-12
####




def test_direction_blind_bias_bound() -> None:
    rows = bias_studies()
    pairs = [r for r in rows if "sweep_gap" in r]
    assert len(pairs) == 2
    for warm in pairs:
        (cool,) = [r for r in rows if r["device"] == warm["device"] and r["sweep"] == "Hot to cold"]
        gap = warm["sweep_gap"]
        assert gap["at_25"] == pytest.approx(cool["fit"]["reference_at_25"] - warm["fit"]["reference_at_25"])
        assert gap["minimum_possible_rms"] == pytest.approx(0.97218, abs=1e-5)
        assert gap["centered_minimum_rms"] == pytest.approx(0.41416, abs=1e-5)
        with pytest.raises(ValueError):
            sweep_gap(cool, warm)
        ####
        with pytest.raises(ValueError):
            sweep_gap(warm, {**cool, "unit": "mg"})
        ####
    ####
####
