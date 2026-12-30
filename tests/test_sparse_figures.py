"""The sparse review is a source comparison only. Retain original white and run-level terms."""

import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest

from research.allan.models.reviewed import PulseAxis, SparseReview, review_file
from imu_catalog.qualification import figure_comparison, run_scenario, stress_case
from imu_error_model.config import ProfileDocument
from research.allan.models.sparse_figures import FIELDS, PULSE, build, export, pulse


def test_sparse_study_reproduces_decisions_and_checks_the_export(tmp_path: Path) -> None:
    review = review_file("sparse_figures.json")
    rebuilt = SparseReview.model_validate(build())
    assert rebuilt.withheld == review["withheld"]
    with pytest.raises(ValueError, match="resolved XYZ"):
        pulse("sbg_pulse_40")
    ####
    for d in PULSE:
        new, saved = rebuilt.pulse[d], review["pulse"][d]
        assert new.passed and saved["passed"]
        doc = ProfileDocument.model_validate(saved["document"])
        prior = run_scenario(d) or stress_case(d)
        assert prior and not doc.metadata.active and saved["physical_run_limit_s"] is None
        for s in ("gyro", "accel"):
            field = FIELDS[s]
            channel = new.panels[s]
            original = getattr(prior.document, field)
            selected = getattr(doc, field)
            assert selected.white_noise_density == original.white_noise_density
            assert selected.noise_covariance == original.noise_covariance
            assert selected.turn_on_bias_std == original.turn_on_bias_std
            assert selected.measurement_range == original.measurement_range
            assert channel.choice == saved["panels"][s]["choice"]
            assert (channel.choice == "previous") == (selected == original)
            source = figure_comparison(d, sensor=s)
            assert source
            for a, row in channel.axes.items():
                assert isinstance(row, PulseAxis) and channel.cutoff_s is not None
                for split in (row.selected, row.prefix):
                    assert set(split.train_s).isdisjoint(source.axes[a].supplemental_s)
                ####
                assert max(row.prefix.train_s) <= channel.cutoff_s
                assert row.withheld_count > 0
                assert not row.comparison.failures
                other = saved["panels"][s]["axes"][a]
                assert row.selected.code == other["selected"]["code"]
                for value in ("late_rms", "endpoint_ratio", "max_error"):
                    assert getattr(row.comparison, value) == pytest.approx(other["comparison"][value], rel=1e-4)
                ####
            ####
        ####
    ####
    y = review["pulse"]["sbg_pulse_40_v2"]["panels"]["gyro"]["axes"]["Y"]
    assert y["previous"]["failures"] == ["late direction"]
    assert y["withheld_rms"] > 0.15
    panels = review["pulse"]["sbg_pulse_80"]["panels"]
    assert panels == review["pulse"]["sbg_pulse_80_oem"]["panels"]
    assert panels["gyro"]["axes"]["Z"]["short_check_max_error"] > 1
    assert panels["accel"]["axes"]["Y"]["previous"]["endpoint_ratio"] < 0.7
    assert panels["accel"]["axes"]["Y"]["comparison"]["endpoint_ratio"] == pytest.approx(1.05, abs=0.02)
    for label, study in rebuilt.honeywell.items():
        assert study.tested_suffix is None and study.physical_run_limit_s is None
        for s, panel in study.panels.items():
            expected = review["honeywell"][label]["panels"][s]["grade_comparison"]
            assert panel.grade_comparison.keys() == expected.keys()
            for grade, scenarios in panel.grade_comparison.items():
                for trial, axes in scenarios.items():
                    for a, metrics in axes.items():
                        assert metrics.rms == pytest.approx(expected[grade][trial][a]["rms"])
                    ####
                ####
            ####
            if study.family == "hg1700":
                assert panel.transfer and panel.transfer.pairs.keys() == {a + b for a in "XYZ" for b in "XYZ"}
                if s == "gyro":
                    assert min(x.rms for x in panel.transfer.pairs.values()) > 0.15
                ####
            ####
        ####
    ####
    export(review, tmp_path)
    with ZipFile(tmp_path / "pulse-honeywell.zip") as bundle:
        assert not any(name.startswith("hg") for name in bundle.namelist())
        for d in PULSE:
            checks = json.loads(bundle.read(d + ".checks.json"))
            for sensor, check in checks.items():
                figure = figure_comparison(d, sensor=sensor)
                assert figure and figure.source_sha256 == review["pulse"][d]["panels"][sensor]["sha256"]
                assert check["runs"] == 512 and check["max_relative_error"] < 0.08
                if "80" in d and sensor == "gyro":
                    assert np.min(check["tau_s"]) >= 10
                ####
            ####
        ####
    ####
####
