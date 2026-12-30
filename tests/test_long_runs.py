"""Exercise the four-device study as a consumer of its exported profile documents."""

import csv
from io import StringIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from imu_error_model import load_profile_document_stream
from imu_catalog import catalog
from imu_catalog.qualification import model_guide
from research.long_runs import HOURS, TARGETS, build


def test_long_run_archive(tmp_path: Path) -> None:
    path = build(tmp_path / "runs.zip")
    original = path.read_bytes()
    with ZipFile(path) as archive:
        rows = list(csv.DictReader(StringIO(archive.read("windows.csv").decode())))
        assert rows
        report = archive.read("README.md").decode()
        assert "known offset" in report and "Growth test" in report
        assert sum(r["six_axis_growth"] == "True" for r in rows) == len(TARGETS)*len(HOURS)*6
        for device in TARGETS:
            test = next(r for r in rows if r["device"] == device and r["six_axis_growth"] == "True"
                        and r["axis"] == "X" and r["sensor"] == "gyro" and r["requested_s"] == "86400")
            known = model_guide(device).project(86400, gyro_startup_rad_s=0.).extended
            assert known and float(test["known_startup_sigma"]) == known.angle_rad[0]
            assert f"]({test['profile_file']})" in report
            if device in ("hg9900","hg1700ag58"):
                assert known.angle_rad[0] > float(test["integral_sigma_without_startup"])
            ####
        ####
        assert {row["device"] for row in rows} == set(TARGETS)
        files = {row["profile_file"] for row in rows}
        assert files == {name for name in archive.namelist() if name.endswith(".json") and not name.endswith("/evidence.json")}
        assert len(rows) == len(files) * len(HOURS) * 6
        for file in files:
            with archive.open(file) as stream:
                loaded = load_profile_document_stream(stream)
            ####
            name, role = file.split("/")
            if role == "configured.json":
                assert loaded.config == catalog[name].resolve().config
            else:
                assert not loaded.metadata.active
            ####
            group = [r for r in rows if r["profile_file"] == file]
            assert {(int(r["requested_s"]), r["sensor"], r["axis"]) for r in group} == {
                (h * 3600, s, a) for h in HOURS for s in ("gyro", "accel") for a in "XYZ"
            }
        ####
        for r in rows:
            assert not r["physical_run_limit_s"]
            assert float(r["allan_record_s"]) == float(r["averaging_s"]) * int(r["allan_windows"])
            assert sum(float(v) for k, v in r.items() if k.endswith("_variance_share")) == pytest.approx(1.0)
            total = float(r["integral_sigma"])
            residual = float(r["integral_sigma_without_startup"])
            assert residual**2 == pytest.approx(total**2 * (1 - float(r["startup_integral_variance_share"])), rel=1e-8)
            if r["device"] == "sbg_pulse_40_v2" and r["role"] == "configured":
                assert r["terms"] == "white" and r["figure_check"] == "outside"
            ####
        ####
    ####
    assert build(path).read_bytes() == original
####
