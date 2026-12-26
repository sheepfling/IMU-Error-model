"""Locate the correct source records for each reviewed device, profile and channel."""

from functools import lru_cache
from pathlib import Path

import pytest

from imu_error_model import catalog
from imu_error_model.qualification import load_ledger
from research.__main__ import main
from research.allan.package_review import reviewed_models
from research.index import Entry, lookup
from research.records import ROOT, decode
from research.tables import csv_export


def test_each_location_resolves_for_the_full_catalog() -> None:
    @lru_cache
    def document(path: Path) -> object:
        return decode(path.read_bytes())
    ####

    models = reviewed_models()
    for r in load_ledger().reviews:
        entry = lookup(r.device, r.profile)
        assert (entry.decision, entry.draw_seed) == (r.decision, r.draw_seed)
        assert entry.coverage == {"gyro": r.gyro.coverage, "accel": r.accel.coverage}
        assert entry.locations[0].role == "Model"
        assert Path(entry.locations[0].path) in models
        assert sum(ref.role.startswith("Printed inputs") for ref in entry.locations) == int(bool(r.source_device))
        for ref in entry.locations:
            path = ROOT.parent / ref.path
            assert path.is_file() and path.resolve().is_relative_to(ROOT.parent)
            assert entry.device not in ref.shared_with
            if ref.pointer:
                value = document(path)
                for raw in ref.pointer.split("/")[1:]:
                    key = raw.replace("~1", "/").replace("~0", "~")
                    assert isinstance(value, (list, dict))
                    value = value[int(key)] if isinstance(value, list) else value[key]
                ####
                assert value, ref
            ####
        ####
    ####
####


def test_proxy_and_direct_experimental_records_do_not_cross() -> None:
    proxy = lookup("intel_realsense_l515")
    assert proxy.input_device == "bmi085"
    assert "intel_realsense_l515/nominal" in lookup("bmi085").consumers
    assert any(p.role == "Donor register (bmi085)" for p in proxy.locations)
    assert not any(p.role in ("Compiled curves", "Related study") for p in proxy.locations)
    assert lookup("livox_avia").input_device == "bmi088"
    experimental = lookup("livox_avia", "m3dgr_experimental")
    assert experimental.input_device == "livox_avia"
    assert not any(p.role.startswith("Donor") for p in experimental.locations)
    assert "livox_avia/m3dgr_experimental" not in lookup("bmi088").consumers
    scenario = lookup("cat_5630598", "stochastic")
    assert scenario.input_device == "trimble_gs520" and scenario.draw_seed == 117
    assert not any(ref.role.startswith("Printed inputs") for ref in scenario.locations)
    assert "cat_5630598/stochastic" in lookup("trimble_gs520").consumers
    assert lookup("ideal").input_device is None
####


def test_shared_figures_and_table_cells_are_explicit() -> None:
    single = lookup("ADIS16475-1", sensor="gyro")
    shared = lookup("ADIS16475-1", sensor="accel")
    assert not any("accel" in item.role for item in single.locations)
    assert not next(p for p in single.locations if p.role.startswith("PDF")).shared_with
    assert next(p for p in shared.locations if p.role.startswith("PDF")).shared_with == ("ADIS16475-2", "ADIS16475-3")
    assert "hg4930ab50" in next(p for p in lookup("hg4930aa51").locations if p.role.startswith("Printed")).shared_with
    pulse = lookup("sbg_pulse_80", sensor="gyro")
    assert "sbg_pulse_80_oem" in next(p for p in pulse.locations if p.role == "Pixel readings").shared_with
    assert any(p.pointer == "/devices/Apple iPhone XR" for p in lookup("iphone_xr").locations)
####


def test_research_commands(capsysbinary: pytest.CaptureFixture[bytes]) -> None:
    assert main(["--list"]) == 0
    assert {line.split("\t")[0] for line in capsysbinary.readouterr().out.decode().splitlines()} == set(catalog)
    assert main(["hg5700aa01", "--json"]) == 0
    assert Entry.model_validate_json(capsysbinary.readouterr().out) == lookup("hg5700aa01")
    assert main(["--csv", "horizons"]) == 0
    assert capsysbinary.readouterr().out == csv_export("horizons")
    assert main(["ADIS16470", "--profile", "band_density", "--sensor", "gyro"]) == 0
    assert "ADIS16470/band_density" in capsysbinary.readouterr().out.decode()
    with pytest.raises(SystemExit) as err:
        main(["ideal", "--profile", "unknown"])
    ####
    assert err.value.code == 2
    with pytest.raises(SystemExit):
        main(["--list", "--sensor", "accel"])
    ####
####
