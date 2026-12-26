"""Regression checks for coverage, digitized readings and candidate profile exports."""

import csv
import json
from io import StringIO

import numpy as np
import pytest

from examples.catalog_explorer import figure_studies
from imu_error_model import catalog, load_profile_document_stream
from research.allan.audit import HERE, audit, fields
from research.tables import read_table
from research.allan.models.fit import Figure, PulseFigure, fit


def test_coverage_matches_resolved_catalog() -> None:
    rows = audit()
    assert len(rows) == len(list(catalog.offerings())) * 2
    assert len({(r.device, r.profile, r.channel) for r in rows}) == len(rows)
    saved = list(read_table("coverage"))
    for row, line in zip(rows, saved, strict=True):
        assert (row.device, row.profile, row.channel) == (line["device"], line["profile"], line["channel"])
        assert line["inputs_si"] == row.inputs.model_dump(mode="json")
        assert line == fields(row)
        assert all(line[key] == status for key, status in row.terms.items())
    ####
    gaps = {r.device for r in rows if r.profile == "nominal" and r.missing_dynamics}
    assert {"ADIS16475-1", "sbg_pulse_80"} <= gaps
    assert "ADIS16470" not in gaps
    assert "xsens_mti_630" in gaps
    assert {"iphone_xr", "iphone_4"} <= gaps
    assert len(gaps) == 47
####




def test_digitized_paths_and_fit_exports() -> None:
    studies = figure_studies()
    sources: list[Figure | PulseFigure] = [
        Figure.model_validate(f) for f in json.loads((HERE / "results/points.json").read_text())
    ]
    assert len(sources) == 27
    pulse = [PulseFigure.model_validate(f) for f in json.loads((HERE / "data/pulse_points.json").read_text())]
    assert len(pulse) == 6
    sources.extend(pulse)
    for name, study in studies.items():
        baseline = catalog[name].resolve()
        assert bool(study["document"]) == all(t["accepted"] for t in study["fits"].values())
        for sensor, t in study["fits"].items():
            f = (PulseFigure if "image_url" in t["figure"] else Figure).model_validate(t["figure"])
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
                stored = getattr(loaded.config, attr)
                fitted = {"bias_std", "bias_correlation_time", "flicker_bias_std"}
                assert stored.model_dump(exclude=fitted) == axis.model_dump(exclude=fitted)
                # The fit grid uses geomspace, whose last bits depend on the math library.
                assert stored.model_dump(include=fitted, exclude_none=True) == pytest.approx(
                    axis.model_dump(include=fitted, exclude_none=True), rel=1e-14, abs=0.,
                )
            ####
        ####
    ####
    gyro = studies["ADIS16475-1"]["fits"]["gyro"]
    assert gyro["figure"]["page"] == 10 and gyro["figure"]["figure"] == 8
    assert 1.2 < min(gyro["figure"]["values"]["X"]) < 2.0
    y, v = gyro["overlays"]["Digitized figure"]["X"]
    np.testing.assert_allclose(np.array(gyro["figure"]["values"]["X"]) / 3600, y)
    np.testing.assert_allclose(np.square(y), v)
    assert studies["sbg_pulse_40_v2"]["document"] is None
    for name in ("sbg_pulse_20", "sbg_pulse_80", "sbg_pulse_80_oem"):
        study = studies[name]
        urls = {s["url"] for s in study["document"]["metadata"]["sources"]}
        assert all(t["figure"]["image_url"] in urls for t in study["fits"].values())
    ####
    for sensor in ("gyro", "accel"):
        assert (
            studies["sbg_pulse_80"]["fits"][sensor]["figure"] == studies["sbg_pulse_80_oem"]["fits"][sensor]["figure"]
        )
    ####
####




def test_pulse_pixels_and_fit_sensitivity() -> None:
    """Shift the reading grid by two pixels in each direction and repeat the screen."""
    clips = {c["source"]: c for c in json.loads((HERE / "data/clips.json").read_text())["clips"]}
    for data in json.loads((HERE / "data/pulse_points.json").read_text()):
        f = PulseFigure.model_validate(data)
        clip = clips[f.sha256]
        assert clip["log_ticks"] == f.log_ticks.model_dump(mode="json")
        assert clip["devices"] == f.devices
        assert clip["sensor"] == f.sensor and clip["unit"] == f.unit
        x, y, z, w = np.asarray(f.pixels).T
        config = catalog[f.devices[0]].resolve().config
        axis = config.gyroscope if f.sensor == "gyro" else config.accelerometer
        expected = fit(axis, f)[1]
        for dx, dy in [(0, 0), (-2, -2), (-2, 2), (2, -2), (2, 2)]:
            trial = f.model_copy(deep=True)
            for coords, ticks, values in [
                (x + dx, f.log_ticks.x_px_seconds, trial.tau_s),
                *[(v + dy, f.log_ticks.y_px_value, trial.values[a]) for a, v in zip("XYZ", (y, z, w), strict=True)],
            ]:
                (p0, v0), (p1, v1) = ticks
                recovered = 10 ** np.polyval(np.polyfit([p0, p1], np.log10([v0, v1]), 1), coords)
                if dx == dy == 0:
                    np.testing.assert_allclose(values, recovered)
                ####
                values[:] = recovered.tolist()
            ####
            assert fit(axis, trial)[1].accepted == expected.accepted
        ####
    ####
####


def test_hardware_review_matches_live_models_and_published_figures() -> None:
    from research.allan.validation.review import matrix

    rows = matrix()
    expected = [r for r in audit() if r.kind == "hardware" and r.profile == "nominal"]
    with (HERE / "results/review.csv").open(encoding="utf-8") as stream:
        saved = list(csv.DictReader(stream))
    ####
    for row, original, source in zip(rows, saved, expected, strict=True):
        assert (row["device"], row["channel"]) == (source.device, source.channel)
        for field, text in original.items():
            value = row.get(field)
            if isinstance(value, float):
                assert float(text) == pytest.approx(value, rel=1e-10, abs=1e-16)
            else:
                assert text == ("" if value is None else str(value))
            ####
        ####
    ####
    assert {r["device"] for r in rows if r.get("wide_time_s")} == {
        "ADIS16500", "ADIS16501", "ADIS16507-1", "ADIS16507-2", "ADIS16507-3", "ADIS16577-2", "ADIS16577-3"
    }
    finalists = {r["device"] for r in rows if r["fit_status"] == "experimental"}
    assert len(finalists) == 16
    assert {name for name in finalists if all(r["tail_rms"] < 0.15 for r in rows if r["device"] == name)} == {
        "ADIS16576-2", "sbg_pulse_20"
    }
    assert sum("gyro_16bit_rad_s_per_lsb" in r for r in rows) == 10
####


def test_tail_amplitudes_cannot_affect_training() -> None:
    f = Figure.model_validate(json.loads((HERE / "results/points.json").read_text())[0])
    axis = catalog[f.devices[0]].resolve().config
    sensor = axis.gyroscope if f.sensor == "gyro" else axis.accelerometer
    split = 3 * len(f.tau_s) // 4
    first, before = fit(sensor, f, prefix=split)
    for values in f.values.values():
        values[split:] = [v * 10 for v in values[split:]]
    ####
    second, after = fit(sensor, f, prefix=split)
    assert first == second
    assert before.validation_error != after.validation_error
####
