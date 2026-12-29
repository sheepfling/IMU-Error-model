"""Regression checks for evidence custody, fit decisions and the desktop review boundary."""

from collections import Counter
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from imu_catalog import catalog
from imu_catalog.qualification import (
    AllanCurve,
    EvidenceLedger,
    ProfileReview,
    figure_comparison,
    load_evidence,
    load_ledger,
)
from research.allan.capture import clip
from research.allan import ledger
from research.allan.validation.replay import compare, compare_csv


def test_replay_tolerates_log_error_roundoff_without_changing_evidence() -> None:
    stored = {"late_log_rms": {"X": 0.0026328646584728634}, "enabled": False, "white_si": [1.e-9]}
    compare({**stored, "late_log_rms": {"X": 0.0026328646583459177}}, stored)
    for key in ("change_log10", "inner_change", "late_slope", "calibration_rms"):
        compare({key: 0.00014007804526297227}, {key: 0.00014007804526326167})
        with pytest.raises(ValueError, match=key):
            compare({key: 0.00014}, {key: 0.00015})
        ####
    ####
    for change in (
        {"late_log_rms": {"X": 0.0026328647}}, {"white_si": [1.e-9 + 1.e-14]},
        {"white_si": [float("nan")]}, {"enabled": 0}, {"enabled": True},
    ):
        with pytest.raises(ValueError, match="changed"):
            compare({**stored, **change}, stored)
        ####
    ####
####


def test_csv_replay_preserves_time_keys_roles_and_blank_readings() -> None:
    table = "tau_s,deviation,role\n0.1,39.24810324623625,white fit\n1.0,,path check\n"
    rounded = table.replace("39.24810324623625", "39.24810324623624")
    compare_csv(rounded, table, "samples", derived={"deviation"})
    for edited in (
        table.replace("0.1,", "0.10000000000000002,"), table.replace("white fit", "path check"),
        table.replace("39.24", "39.25"), table.replace(",,", ",0,"),
        table.replace("role", "label"), table.split("1.0,")[0],
    ):
        with pytest.raises(ValueError):
            compare_csv(edited, table, "samples", derived={"deviation"})
        ####
    ####
####


def test_frozen_review_matches_current_inputs_and_candidates() -> None:
    rebuilt = ledger.check()
    loaded = load_ledger()
    assert rebuilt == loaded
    assert Counter((r.device, r.profile) for r in loaded.reviews) == Counter(
        (r.device, r.profile) for r in catalog.offerings()
    )
    rows = list(csv.DictReader(StringIO(ledger.sources(loaded))))
    assert all(r["search_only"].startswith("https://web.archive.org/web/*/") for r in rows)
    editions = json.loads(Path("research/evidence/data/editions.json").read_bytes())
    assert Counter((r["url"], r["sha256"]) for r in rows) == Counter(
        (r["url"], r["sha256"]) for r in editions
    )
    for row in rows:
        source = loaded.source(row["url"], row["sha256"])
        assert set(row["exact_archives"].split(" | ")) - {""} == {c.url for c in source.captures}
        assert set(row["rendered_matches"].split(" | ")) - {""} == {c.url for c in source.rendered_matches}
    ####
    projects = ("leggedrobotics/", "ori-drs/", "Livox-SDK/")
    pinned = [r for r in rows if r["url"].removeprefix("https://raw.githubusercontent.com/").startswith(projects)]
    assert pinned and all(not r["exact_archives"] for r in pinned)
    assert any(r["content_archive"] and r["origin_visit"] for r in pinned)
    assert all(bool(r["origin_visit"]) != bool(r["retrieval_exception"]) for r in pinned)
    assert all(r["visit_date"] and r["content_archive"] for r in pinned if r["origin_visit"])
    comments = [r for r in rows if r["url"].startswith("https://api.github.com/") and r["retrieval_exception"]]
    assert comments and all("/issues/comments/" in r["url"] for r in comments)
    remaining = [r for r in rows if r["retrieval_exception"] and r not in pinned + comments]
    assert Counter(r["devices_or_editions"] for r in remaining) == {
        "hg1930": 1, "icm_20948": 1, "bmi085": 1, "hg5700aa01": 1,
        "bmi088 | hg1930 | hg9900": 1, "trimble_gs520": 1,
    }
    fits = [r for r in rows if "original fit" in r["uses"]]
    assert fits and any(".png" in r["url"] for r in fits)
    for row in fits:
        captures = loaded.source(row["url"], row["sha256"]).captures
        assert captures and all(c.sha256 == row["sha256"] for c in captures)
    ####
    assert any(r["uses"] == "unassigned family" for r in rows)
    assert "schema_version" in EvidenceLedger.model_json_schema()["required"]
####


def test_publication_pages_and_family_tables_are_separate_from_measurement_files(tmp_path: Path, monkeypatch) -> None:
    rows = list(csv.DictReader(StringIO(ledger.sources(load_ledger()))))
    pages = {r["devices_or_editions"]: r for r in rows if r["archived_landing_pages"]}
    assert set(pages) == {"hg1930", "icm_20948", "bmi085"}
    assert "20250324034351" in pages["bmi085"]["archived_landing_pages"]
    assert "20261028141756" in pages["bmi085"]["unverified_capture"]
    xsens = [r for r in rows if "allan_variance_xsens" in r["url"]]
    assert len(xsens) == 2
    for item in xsens:
        assert "2026122521151" in item["exact_archives"]
        assert "jorgedfr.github.io/" in item["alternate_live"] and not item["retrieval_exception"]
    ####
    assert "20261226044428" in pages["hg1930"]["archived_landing_pages"]
    assert "20261226044618" in pages["icm_20948"]["archived_landing_pages"]
    assert all(r["retrieval_exception"] and not r["exact_archives"] for r in pages.values())
    sheet, = (r for r in rows if "MTi%20600-series" in r["url"])
    assert "20261205210014" in sheet["exact_archives"] and sheet["uses"] == "clip"
    primary = load_evidence("xsens_mti_630").input_source
    assert primary and primary.sha256 != sheet["sha256"]
    recovery = json.loads(ledger.RECOVERY.read_bytes())
    entry = recovery["files"][pages["hg1930"]["sha256"]]
    entry["archive"] = next(iter(entry["archived_landing_pages"]))
    path = tmp_path / "retrieval.json"
    path.write_text(json.dumps(recovery), encoding="utf-8")
    monkeypatch.setattr(ledger, "RECOVERY", path)
    with pytest.raises(ValueError, match="Landing page"):
        ledger.archive_captures()
    ####
####


def test_missing_backup_needs_a_recorded_exception(tmp_path: Path, monkeypatch) -> None:
    data = load_ledger()
    recovery = json.loads(ledger.RECOVERY.read_bytes())
    entry = next(item for item in recovery["files"].values() if item.get("exception"))
    del entry["exception"]
    path = tmp_path / "retrieval.json"
    path.write_text(json.dumps(recovery), encoding="utf-8")
    monkeypatch.setattr(ledger, "RECOVERY", path)
    with pytest.raises(ValueError, match="documented retrieval exception"):
        ledger.sources(data)
    ####
####


def test_changed_decisions_and_missing_offerings_are_not_complete(tmp_path: Path) -> None:
    data = load_ledger()
    copy = tmp_path / "copy.json"
    copy.write_text(ledger.serialize(data), encoding="utf-8")
    assert load_ledger(copy) == data
    with pytest.raises(ValueError, match="offerings"):
        ledger.verify(data, data.model_copy(update={"reviews": data.reviews[1:]}))
    ####
    with pytest.raises(ValueError, match="source digests"):
        ledger.verify(data, data.model_copy(update={"inputs": {}}))
    ####
    bad = data.review("ADIS16470").model_dump()
    bad["decision"] = "withheld"
    with pytest.raises(ValidationError, match="paired fit"):
        ProfileReview.model_validate(bad)
    ####
    doc = json.loads(copy.read_bytes())
    doc["schema_version"] = 2
    copy.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValidationError, match="schema_version"):
        load_ledger(copy)
    ####
    doc["schema_version"] = 1
    doc["reviews"].append(doc["reviews"][0])
    with pytest.raises(ValidationError, match="one decision"):
        EvidenceLedger.model_validate(doc)
    ####
####


def test_every_fit_is_traceable_to_its_original_holdout() -> None:
    for r in load_ledger().reviews:
        if not r.gyro.fit:
            continue
        ####
        for sensor in ("gyro", "accel"):
            joined = load_evidence(r.device, sensor=sensor)
            fit, figure = joined.fit, joined.figure
            assert fit and figure and fit.source_sha256 == figure.source_sha256
            assert fit.training_s and not set(fit.training_s) & set(fit.validation_s)
            assert fit.tail_s[-1] == fit.candidate.tau_s[-1]
            assert all("white" not in c.field and c.before != c.after for c in fit.changes)
            errors, original = [], []
            for axis, readings in figure.axes.items():
                values = fit.candidate.deviation(axis)
                for i in range(1, len(values), 2):
                    j = readings.tau_s.index(fit.candidate.tau_s[i])
                    errors.append(np.log10(values[i] / readings.observed_si[j]))
                    original.append(np.log10(readings.predicted_si[j] / readings.observed_si[j]))
                ####
            ####
            assert np.sqrt(np.mean(np.square(errors))) == pytest.approx(fit.test_log_rms, abs=1e-10)
            assert np.sqrt(np.mean(np.square(original))) == pytest.approx(fit.baseline_test_log_rms, abs=1e-10)
            if r.decision == "experimental":
                alternative = figure_comparison(r.device, "long-fit-v1", sensor=sensor)
                assert alternative
                for axis, readings in alternative.axes.items():
                    np.testing.assert_allclose(
                        fit.candidate.deviation(axis),
                        [readings.predicted_si[readings.tau_s.index(t)] for t in fit.candidate.tau_s],
                    )
                ####
            ####
        ####
    ####
    # Gyro alone passes but the other channel vetoes release of this pair.
    pulse = load_evidence("sbg_pulse_20")
    assert pulse.fit and not pulse.fit.failures
    assert pulse.review.accel.fit and pulse.review.accel.fit.failures
    assert pulse.review.decision == "withheld" and not pulse.horizon.alternative_intervals_s
    assert load_evidence("ADIS16470", "band_density").fit is None
####


def test_recovered_table_cells_preserve_revision_and_footnote_boundaries() -> None:
    standard = load_evidence("HG1930CA50", "standard")
    source = standard.scope.source_inputs
    assert source and [c.printed for c in source.cells if c.field == "arw"] == ["0.125", "0.09", "0.09"]
    assert source.interpretation and "Footnotes" in source.interpretation
    assert standard.input_source and not standard.input_source.captures and standard.input_source.rendered_matches
    assert standard.input_source.rendered_matches[0].sha256 != standard.input_source.sha256
    assert standard.figure is None and standard.fit is None and standard.horizon.physical_run_limit_s is None
    assert standard.channel.projection.deviation("X") != standard.channel.projection.deviation("Y")
    ca = load_evidence("hg5700ca01").scope.source_inputs
    assert ca and ca.interpretation and "0.0062" in ca.interpretation and ca.cells[0].printed == "0.006"
    icm = load_evidence("icm_40609_d")
    assert icm.input_source and icm.input_source.captures
    assert icm.scope.source_inputs and all(c.location_pt for c in icm.scope.source_inputs.cells)
    iam = load_evidence("iam_20680ht")
    assert iam.input_source and iam.input_source.sha256 and iam.input_source.captures
    assert "iam-20680ht-v1.1.pdf" in iam.input_source.captures[0].url
    assert iam.input_source.sha256 != iam.condition_sources[0].sha256
    assert iam.condition_sources[0].captures and "Rev. 1.0" in iam.horizon.conditions[0].title
    assert iam.scope.source_inputs and "Rev. 1.1" in iam.scope.source_inputs.title
####


def test_unassigned_shared_and_unknown_evidence_stays_distinct() -> None:
    ref = load_evidence("ADIS16470")
    assert ref.fit and ref.fit.candidate.axes == ("unspecified",)
    assert ref.figure_source and ref.figure_source.captures
    with pytest.raises(ValueError):
        ref.fit.candidate.deviation("X")
    ####
    assert ref.repeats[0].printed_statistic == "variance"
    proxy = load_evidence("cat_3338538", "stochastic")
    assert proxy.review.draw_seed == 117 and proxy.review.decision == "proxy"
    assert not proxy.input_source and not proxy.figure and not proxy.fit
    assert proxy.profile_sources and proxy.channel.projection.tau_s[-1] == pytest.approx(86400)
    assert not any(load_evidence("ideal").channel.projection.variance("Z"))
    livox = load_evidence("livox_avia", "m3dgr_experimental")
    assert livox.review.decision == "reported_fit" and livox.fit is None
    assert livox.channel.projection.axes == ("X", "Y", "Z")
    assert load_evidence("ICM-42688-P").channel.coverage == "separate_study"
    assert load_evidence("ICM-42688-P", sensor="accel").channel.coverage == "no_curve"
    extension = catalog.with_package(ledger.ROOT / "examples/catalog_plugin/lab_imu")
    with pytest.raises(KeyError, match="Unreviewed"):
        load_evidence("lab_demo", index=extension)
    ####
    with pytest.raises(KeyError, match="Unreviewed"):
        load_evidence("ADIS16470", "unknown")
    ####
    for invalid in (
        dict(axes=("XYZ",), tau_s=(1, 1), adev_si=((1, 1),)),
        dict(axes=("X", "Y", "Z"), tau_s=(1, 10), adev_si=((1, 1),)),
        dict(axes=("XYZ",), tau_s=(1, 10), adev_si=((1, float("nan")),)),
    ):
        with pytest.raises(ValidationError):
            AllanCurve.model_validate(invalid)
        ####
    ####
####


def test_retrieval_falls_back_only_to_identical_bytes(tmp_path: Path, monkeypatch) -> None:
    data = b"original"
    key = sha256(data).hexdigest()
    source = dict(format="pdf", edition="table", archive="https://archive.test/a", url="https://live.test/a")
    seen = []

    def retrieve(url, timeout):
        seen.append(url)
        return BytesIO(data if url == source["url"] else b"wrong version")
    ####

    monkeypatch.setattr(clip, "urlopen", retrieve)
    path = clip.source_path(tmp_path, key, source, True)
    assert seen == [source["archive"], source["url"]]
    assert load_ledger().source(source["url"], key).matches(path)
    assert not load_ledger().source(source["url"], None).matches(path)
    with pytest.raises(ValueError, match="No matching source"):
        clip.source_path(tmp_path, "a" * 64, source, True)
    ####
    assert list(path.parent.iterdir()) == [path]
    path.write_bytes(b"modified")
    with pytest.raises(ValueError, match="Unexpected source bytes"):
        clip.source_path(tmp_path, key, source, False)
    ####
####


def test_ipnt_calibration_preserves_pixel_coordinates_and_scope() -> None:
    from examples.catalog.family_studies import calibration_record, grade_calibration

    raw = calibration_record()
    assert [p.unit for p in raw.panels[:2]] == [None, None]
    assert sum(len(v.xy_px) for p in raw.panels for v in p.series.values()) == 385
    assert sum(len(v.excluded_px) for p in raw.panels for v in p.series.values()) == 34
    assert not load_ledger().source(raw.url, raw.sha256).captures
    cases = grade_calibration()
    assert set(cases) == {"hg5700aa01"}
    calibration = cases["hg5700aa01"]
    assert all(p["part"] == "HG5700AA01" for p in calibration["readings"]["panels"])
    panels = calibration["panels"]
    assert sum(len(v) for p in panels for v in p["series"].values()) == sum(
        len(v.xy_px) for p in raw.panels if p.part == "HG5700AA01" for v in p.series.values()
    )
    assert set(panels[2]["series"]) == {"Axy", "Axz"}
    reading = min(panels[3]["series"]["Bx"], key=lambda xy: xy[1])
    assert reading == pytest.approx((-12.432432, -.387425), abs=1.e-6)
    assert panels[3]["unit"] == "°/h"
    assert panels[3]["y_shift"] == pytest.approx(1.4/334.)
    assert figure_comparison("hg5700aa01", sensor="gyro") is None
####


def test_hg4930_shape_has_no_grade_or_time_mapping() -> None:
    from examples.catalog.family_studies import hg4930_figure, related_coefficients

    review = hg4930_figure()
    raw = review["readings"]
    assert raw["tested_suffix"] is None and raw["x_unit"] is None
    assert load_ledger().source(raw["url"].split("#")[0], raw["sha256"]).captures
    assert {c["source_sha256"] for c in related_coefficients()} == {raw["sha256"]}
    assert review["expected_ratio_limit"] == pytest.approx(np.sqrt(10**(8*174/929.5)))
    assert review["shifted_limit"] > review["expected_ratio_limit"]
    gyro, accel = review["figures"]
    assert [gyro["unit"], accel["unit"]] == ["rad/s", "m/s²"]
    assert [len(points) for f in (gyro, accel) for points in f["series"].values()] == [29, 26, 30, 21, 28, 30]
    for f in (gyro, accel):
        assert f["discrete"] and f["x_unit"] is None
        for axis, stats in f["growth"].items():
            values = dict(f["series"][axis])
            first, last = review["printed_interval"]
            assert stats["ratio"] == pytest.approx(values[last]/values[first])
            assert stats["exceeds_after_shift"] and stats["shifted_min"] > review["shifted_limit"]
        ####
    ####
    assert gyro["growth"]["X"]["ratio"] == pytest.approx(11.63, abs=.01)
    assert accel["growth"]["Z"]["ratio"] == pytest.approx(64.08, abs=.01)
####


def test_hg5700_bias_residuals_stay_separate_from_timing() -> None:
    from examples.catalog.family_studies import grade_calibration
    from research.allan.models.run_scenarios import bias_review

    panels = grade_calibration()["hg5700aa01"]["panels"]
    assert [p["figure"] for p in panels if p["bias_bands"]] == [5, 8]
    for panel in (panels[0], panels[3]):
        bands = panel["bias_bands"]
        assert bands["difference_shift"] == 2*panel["y_shift"]
        for axis, pair in bands["axes"].items():
            points = np.array(panel["series"][axis])
            cold = points[points[:, 0] < -panel["x_shift"], 1]
            warm = points[points[:, 0] > 40+panel["x_shift"], 1]
            assert pair["difference"] == pytest.approx(np.median(warm)-np.median(cold))
        ####
    ####
    assert panels[3]["bias_bands"]["axes"]["Bx"]["difference"] == pytest.approx(.1907, abs=.0001)
    for grade in ("aa01", "ba01", "ca01"):
        result = bias_review(catalog["hg5700"+grade].resolve("nominal").config)
        assert result["averaging_s"] == [7200, 86400]
        for name, seconds in (("gyroscope", 300), ("accelerometer", 250)):
            channel = result["channels"][name]
            assert channel["correlation_s"] == seconds
            assert set(channel["variance_terms"]) == {"W", "G"}
            assert not np.any(channel["thermal_bias_coefficient"])
            assert all(a > b > 0 for a, b in channel["deviation_xyz"])
        ####
    ####
####
