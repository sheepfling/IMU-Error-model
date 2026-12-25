"""Regression checks for coverage, digitized readings and candidate profile exports."""

import csv
import json
from io import StringIO

import numpy as np
import pytest

from examples.catalog_explorer import figure_studies
from imu_error_model import catalog, load_profile_document_stream
from research.allan.audit import HERE, audit
from research.allan.fit import Figure, fit


def test_coverage_matches_resolved_catalog() -> None:
    rows = audit()
    assert len(rows) == len(list(catalog.offerings())) * 2
    assert len({(r.device, r.profile, r.channel) for r in rows}) == len(rows)
    with (HERE / "coverage.csv").open() as stream:
        saved = list(csv.DictReader(stream))
    ####
    for row, line in zip(rows, saved, strict=True):
        assert (row.device, row.profile, row.channel) == (line["device"], line["profile"], line["channel"])
        assert json.loads(line["inputs_si"]) == row.inputs.model_dump(mode="json")
        assert all(line[key] == status for key, status in row.terms.items())
    ####
    gaps = {r.device for r in rows if r.profile == "nominal" and r.missing_dynamics}
    assert {"ADIS16475-1", "sbg_pulse_80"} <= gaps
    assert "ADIS16470" not in gaps
    assert len(gaps) == 44
####




def test_digitized_paths_and_fit_exports() -> None:
    studies = figure_studies()
    sources = [Figure.model_validate(f) for f in json.loads((HERE / "points.json").read_text())]
    assert len(sources) == 27
    for name, study in studies.items():
        baseline = catalog[name].resolve()
        assert bool(study["document"]) == all(t["accepted"] for t in study["fits"].values())
        for sensor, t in study["fits"].items():
            f = Figure.model_validate(t["figure"])
            assert f in sources and name in f.devices
            assert np.all(np.diff(f.tau_s) > 0)
            assert min(f.tau_s) <= min(t["simulation_tau_s"]) <= max(t["simulation_tau_s"]) <= max(f.tau_s)
            assert not set(t["train_tau_s"]).intersection(t["validation_tau_s"])
            attr = "gyroscope" if sensor == "gyro" else "accelerometer"
            axis, result = fit(getattr(baseline.config, attr), f)
            assert t["validation_error"] == pytest.approx(result.validation_error)
            assert t["accepted"] == result.accepted
            assert t["simulation_vs_prediction"] < 0.06
            if study["document"]:
                loaded = load_profile_document_stream(StringIO(json.dumps(study["document"])), fmt="json")
                assert not loaded.metadata.active and "white_noise_only" not in loaded.metadata.tags
                assert getattr(loaded.config, attr) == axis
            ####
        ####
    ####
    gyro = studies["ADIS16475-1"]["fits"]["gyro"]
    assert gyro["figure"]["page"] == 10 and gyro["figure"]["figure"] == 8
    assert 1.2 < min(gyro["figure"]["values"]["X"]) < 2.0
    y, v = gyro["overlays"]["Digitized figure"]["X"]
    np.testing.assert_allclose(np.array(gyro["figure"]["values"]["X"]) / 3600, y)
    np.testing.assert_allclose(np.square(y), v)
    assert "sbg_pulse_80" not in studies
####
