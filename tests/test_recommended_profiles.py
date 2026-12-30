"""Verify selection, evidence and numerical parity for catalog recommendations."""

import base64
from copy import copy
import gzip
import json
from zlib import crc32

import numpy as np
import pytest

from examples.catalog.data import ChartData
from imu_catalog.qualification.transitions import native_window
from examples.catalog.recommendations import recommendation
from examples.catalog_explorer import _entries, device_records, pack_device
from examples.qualification.qualify_catalog import record
from imu_catalog import catalog
from imu_error_model.config import ProfileDocument
from imu_catalog.qualification.analytical import prediction
from research import ingestion
from research.allan.models.reviewed import library


def test_recommendations_require_whole_figure_pass() -> None:
    fits = library()
    reviews = fits.manufacturer | fits.windows
    for device, study in reviews.items():
        result = recommendation(device, fits=fits)
        if not study.passed:
            assert result is None
            continue
        ####
        assert result and result.review == study
        assert result.offering.profile == "figure_fit"
        assert result.profile.config != catalog[device].resolve().config
        for sensor, panel in result.review.panels.items():
            assert all(v.improves_path for v in panel.axes.values())
            assert getattr(result.scope, sensor).terms != ("white",)
        ####
    ####
    for name in ("sbg_pulse_40", "sbg_pulse_40_v2", "hg1700ag58", "ideal"):
        assert recommendation(name) is None
    ####
####


def test_recommended_configuration_is_used_end_to_end(monkeypatch, tmp_path) -> None:
    selection = copy(catalog)
    devices = ("ADIS16470", "ADIS16475-1", "ADIS16575-2")
    originals = [r for r in catalog.offerings() if r.device in devices and r.profile == "nominal"]
    monkeypatch.setattr(selection, "offerings", lambda: tuple(originals))
    rows = _entries(tmp_path, selection, 256, None, ingestion.review(), recommendations=True)
    records = device_records(rows, selection)
    assert len(records) == len(devices)
    for item in records:
        packed = json.loads(json.dumps(pack_device(item), allow_nan=False))
        fit = packed["recommended"]
        (original,) = packed["profiles"]
        assert original["offering"]["profile"] == "nominal"
        selected = next(r for r in rows if r.chart_index == fit["chart_index"])
        name = selected.offering.device
        assert selected.horizon["physical_run_limit_s"] is None
        assert selected.horizon["recommendation"]["document"] == selected.document.model_dump(mode="json")
        raw = fit["document"]
        for k in ("gyroscope", "accelerometer"):
            raw[k] = original["document"][k] | raw[k]
        ####
        doc = ProfileDocument.model_validate(raw)
        assert doc == selected.document
        model = recommendation(name)
        assert model is not None
        cfg = model.profile.config
        dataset = ChartData.model_validate_json(gzip.decompress(base64.b64decode(selected.chart_blob)))
        assert dataset.profile == "figure_fit"
        assert dataset.multiscale and dataset.figures[0].prediction
        rates = record(cfg, doc.sample_period_s, crc32(name.encode()), 256)
        np.testing.assert_allclose(dataset.figures[0].prediction.values["Gyro X"],
                                   np.degrees(prediction(doc, "gyro", "X", tuple(dataset.figures[0].prediction.tau))))
        sample = next(f for f in dataset.figures if f.title == "Rate error")
        np.testing.assert_allclose(sample.traces[0].values["Gyro X"], np.degrees(rates[:, 3]))
        projection = next(p for p in selected.horizon["accumulation"] if p["requested_s"] == 3600)
        for sensor, axis in (("gyro", cfg.gyroscope), ("accel", cfg.accelerometer)):
            window = native_window(axis, doc.sample_period_s, projection["samples"])
            np.testing.assert_allclose(projection[sensor]["sigma_si"], window["sigma"][1])
            for label, trace in selected.horizon["comparison"][sensor]["traces"].items():
                expected = prediction(doc, sensor, label, tuple(trace["tau_s"]))
                np.testing.assert_allclose(trace["agreement"]["configured_deviation"],
                                           np.degrees(expected) if sensor == "gyro" else expected)
            ####
        ####
        assert selected.parameters["arw_x"].default == pytest.approx(dataset.channels["Gyro X"].walk)
    ####
####
