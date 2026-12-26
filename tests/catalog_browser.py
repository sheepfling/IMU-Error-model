"""Optional offline acceptance check. Run after generating the full catalog with plots."""

import argparse
import csv
import json
from importlib import import_module
from io import StringIO
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from zlib import crc32

import numpy as np

from imu_error_model import ImuConfig, catalog, load_profile_document_stream
from examples.catalog_explorer import figure_review, figure_studies
from examples.catalog.data import simulate
from research.ingestion import review
from examples.catalog.experiments import stochastic_reference


def check_projections(page: Any, path: Path) -> None:
    """Check the same controls and underlying arrays with or without optional run reports."""
    root = path.resolve().as_uri() + "#/device/"
    coverage = page.locator(".modelCoverage")
    elapsed = page.locator(".accumulation")
    estimate = elapsed.locator(".sigma")
    page.goto(root + "intel_realsense_l515?model")
    page.wait_for_selector(".principal svg")
    steps = coverage.get_by_role("list", name="From evidence to model")
    assert steps.locator("li").count() == 3
    assert "0.014" in steps.inner_text() and "rad/s/√Hz" in steps.inner_text()
    steps.get_by_text("Source and conversion", exact=False).click()
    origin = page.locator("#profileSource")
    assert origin.locator("summary").evaluate("e => e === document.activeElement")
    assert "Component proxy" in origin.inner_text() and "Converted value" in origin.inner_text()
    with page.expect_download() as downloaded:
        origin.get_by_text("Download source values").click()
    ####
    inputs = json.loads(downloaded.value.path().read_text())
    assert inputs["source_device"] == "bmi085"
    assert inputs["normalization"]["gyro"][0]["source_si"][0] == np.deg2rad(0.014)
    assert "Component proxy · Bosch BMI085" in coverage.inner_text()
    assert "No assembly curve" in coverage.inner_text()
    assert "No duration validated" in coverage.inner_text()
    assert coverage.locator(".timeRuler").count() == 0
    assert coverage.get_by_text("Not modeled", exact=True).count() == 2
    assert estimate.inner_text() == "0.84°"
    assert not elapsed.locator(".relative").count()
    elapsed.get_by_label("Test hypothetical component drift").check()
    comparison = elapsed.locator(".relative")
    assert "6.264°" in comparison.inner_text() and "7.46×" in comparison.inner_text()
    assert "No measured limit or upper bound" in comparison.inner_text()
    elapsed.get_by_role("button", name="10 s", exact=True).press("Enter")
    assert estimate.inner_text() == "0.04427°"
    elapsed.get_by_role("button", name="24 h", exact=True).click()
    assert estimate.inner_text() == "4.115°"
    elapsed.get_by_text("All values and downloads").click()
    with page.expect_download() as exported:
        elapsed.get_by_text("Download projections JSON").click()
    ####
    projection = json.loads(exported.value.path().read_bytes())
    assert projection["profiles"][0]["evidence"]["source_device"] == "bmi085"
    assert not projection["profiles"][0]["allan"]
    assert len(projection["readings"]) == 20
    main, sensitivity = [r for r in projection["readings"] if r["elapsed_s"] == 3600]
    assert main["physical_run_limit_s"] is main["source_record_lengths_s"] is None
    assert main["role"] == "Selected profile" and main["unit_si"] == "rad"
    assert main["sigma"] == np.rad2deg(main["sigma_si"])
    assert "Sensitivity only" in sensitivity["role"]
    np.testing.assert_allclose(sensitivity["sigma"], 6.263917445107685, rtol=1e-13)
    with page.expect_download() as exported:
        elapsed.get_by_text("Download projections CSV").click()
    ####
    csv_rows = list(csv.DictReader(StringIO(exported.value.path().read_text())))
    assert len(csv_rows) == 20
    for row, raw in zip(csv_rows, projection["readings"], strict=True):
        assert float(row["sigma_si"]) == raw["sigma_si"]
        assert row["source_record_lengths_s"] == row["physical_run_limit_s"] == ""
        assert row["role"] == raw["role"] and row["profile"] == raw["profile"]
    ####
    page.get_by_label("Sensor", exact=True).select_option("Accelerometer")
    assert estimate.inner_text().endswith(" m/s") and "24 h" in elapsed.locator(".projectedValue").inner_text()
    assert "m/s²/√Hz" in steps.inner_text() and "rad/s" not in steps.inner_text()
    assert comparison.is_visible()
    page.get_by_label("Axis", exact=True).select_option("Z")
    assert "Accelerometer Z" in elapsed.inner_text()
    elapsed.get_by_role("button", name="1 h", exact=True).click()
    page.goto(root + "bmi085?model")
    assert "Unreported" in coverage.inner_text() and "3 h" not in coverage.inner_text()
    page.get_by_label("Sensor", exact=True).select_option("Accelerometer")
    assert "3 h · separate study" in coverage.inner_text()
    assert "100 Hz" in coverage.inner_text() and "200 Hz" in coverage.inner_text()
    assert coverage.locator(".timeRuler").count() == 3
    page.locator(".principal").get_by_text("◆ Separate study", exact=True).wait_for()
    partial = page.locator("a", has_text="Partial archive · incomplete PDF").first
    assert "20261028141756if_/" in (partial.get_attribute("href") or "")
    page.goto(root + "hg1700ag58?model")
    assert "ordering suffix" in coverage.inner_text()
    assert "No matched curve" in coverage.inner_text()
    assert elapsed.get_by_role("checkbox").count() == 1
    page.get_by_label("Sensor", exact=True).select_option("Accelerometer")
    assert elapsed.get_by_role("checkbox").count() == 2
    page.goto(root + "sbg_pulse_80?model")
    steps.get_by_text("Source and conversion", exact=False).click()
    assert "Table 4, row 7" in origin.inner_text()
    steps.get_by_text("Compare assumptions").click()
    assert page.locator("#model .assumptions").evaluate("e => e.contains(document.activeElement)")
    page.get_by_text("Model revision and research notes", exact=True).click()
    with page.expect_download() as exported_flow:
        page.get_by_text("Download model evidence", exact=True).click()
    ####
    flow = json.loads(exported_flow.value.path().read_text())
    assert flow == json.loads(json.dumps(review().describe("sbg_pulse_80")))
    page.goto(root + "ideal?model")
    assert "No physical source" in steps.inner_text()
    assert estimate.inner_text() == "0°"
    assert "Not applicable" in coverage.inner_text()
    assert not page.locator("#model .intervalReview").count()
    page.locator(".principal").get_by_text("Zero has no position", exact=False).wait_for()
    assert not elapsed.get_by_role("checkbox").count()
####


def check(path: Path, channel: str | None) -> None:
    sync_playwright = import_module("playwright.sync_api").sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel)
        page = browser.new_page(offline=True, viewport={"width": 1360, "height": 940})
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(path.resolve().as_uri())
        page.wait_for_selector("#query")
        devices = list(catalog.devices())
        hardware = [d for d in devices if d not in catalog.debug_devices()]
        links = page.locator(".list tbody a").evaluate_all("items => items.map(a => a.hash)")
        assert len(set(links)) == len(links) == len(hardware)
        assert page.locator(".hero .stats b").all_text_contents() == [
            str(len(hardware)),
            str(len({d.identity.family for d in hardware})),
            str(sum(len(d.profiles) for d in hardware)),
        ]
        page.wait_for_selector(".hero svg")
        assert page.evaluate("echarts.version") == "6.0.0"
        read = "e=>echarts.getInstanceByDom(e).getOption()"
        hero = page.locator(".hero .previewChart")
        featured_ids = ["ADIS16470", "sbg_pulse_40_v2", "sbg_pulse_80"]
        studies = figure_studies()
        selector = page.locator(".hero select")
        assert selector.input_value() == "Gyroscope"
        for sensor, axis, unit in [("Gyroscope", "Gyro X", "°/s"), ("Accelerometer", "Accel X", "m/s²")]:
            selector.select_option(sensor)
            assert page.locator(".hero h3").inner_text() == sensor + " Allan deviation"
            assert f"Allan deviation ({unit})" in hero.locator("svg text").all_text_contents()
            for name, line in zip(featured_ids, hero.evaluate(read)["series"], strict=True):
                fit = studies[name]["fits"][axis.split()[0].lower()]
                figure = fit["figure"]
                label = "unspecified" if name == "ADIS16470" else "X"
                expected = fit["overlays"]["Digitized figure"][label][0]
                assert "Digitized figure" in line["name"] and line["symbol"] == "diamond"
                trace = figure_review(catalog[name].offerings[0])[axis.split()[0].lower()]["traces"][label]
                data = [point for point in line["data"] if point is not None]
                assert len(line["data"])-len(data) == len(trace["gap_indices"])
                np.testing.assert_array_equal(data, np.column_stack((trace["tau_s"],trace["deviation"])))
                # Extra check points never enter the historical fit.
                original = [pair for pair in data if pair[0] in figure["tau_s"]]
                np.testing.assert_array_equal(original, np.column_stack((figure["tau_s"],expected)))
            ####
            toggle = page.locator(".previewLegend button").first
            toggle.click()
            assert len(hero.evaluate(read)["series"]) == 2
            toggle.click()
            assert len(hero.evaluate(read)["series"]) == 3
        ####
        page.locator(".hero .previewActions>a").click()
        page.wait_for_selector(".compareTable")
        assert "#/compare/" + "/".join(name + "~nominal" for name in featured_ids) in page.url
        assert "view=Accel" in page.url
        page.go_back()
        page.wait_for_selector(".hero svg")
        assert selector.input_value() == "Accelerometer"
        selector.select_option("Gyroscope")
        # Start the default comparison workflow without the previous selection.
        page.reload()
        page.wait_for_selector("#query")
        toggle = page.get_by_text("Time horizon evidence", exact=True)
        toggle.click()
        horizons = toggle.locator("..")
        horizons.locator("table").wait_for()
        assert horizons.locator("tbody tr").count() == len(catalog.offerings())
        assert "Figure reproduction" in horizons.inner_text()
        assert "Figure trend stress test" in horizons.inner_text()
        assert "MEMS class stress test" in horizons.inner_text()
        page.fill("#query", "iphone_xr")
        with page.expect_download() as evidence:
            horizons.get_by_text("Download horizon JSON").click()
        ####
        records = json.loads(evidence.value.path().read_text())
        assert {r["profile"] for r in records} == {"nominal", "bias_walk"}
        for row in records:
            assert row["coverage"]["profile"] == row["profile"]
            assert row["coverage"]["physical_run_limit_s"] is None
            source_cells = row["usage"]["source_inputs"]["cells"]
            assert all(c["page"] in (6, 7) for c in source_cells)
            assert any(c["field"] == "gyro_k" for c in source_cells) == (row["profile"] == "bias_walk")
        ####
        assert all(r["source_record_s"] == 14400 and r["physical_run_limit_s"] is None for r in records)
        page.fill("#query", "")
        toggle.click()
        matrix = page.locator(".coverageMatrix")
        matrix.locator("summary").click()
        matrix.locator("table").wait_for()
        assert matrix.locator("tbody tr").count() == len(hardware)
        assert "46 with reported stability" in matrix.inner_text()
        for name, evidence in [
            ("BMI088", "Trace only"),
            ("ICM-42688-P", "Separate study"),
            ("iPhone 4", "Provisional trace"),
            ("HG5700BA01", "No matched trace"),
        ]:
            page.fill("#query", name)
            assert evidence in matrix.inner_text(), matrix.inner_text()
        ####
        page.fill("#query", "")
        matrix.get_by_text("Tail RMS (decades)", exact=True).click()
        matrix.get_by_label("Sensor").select_option("Accelerometer")
        assert "47 with reported stability" in matrix.inner_text()
        page.fill("#query", "ADIS16500")
        assert "Withheld" in matrix.inner_text()
        matrix.get_by_label("Review").select_option("Noise")
        assert "Derived" in matrix.inner_text()
        with page.expect_download() as review:
            matrix.get_by_text("Download coverage JSON").click()
        ####
        (entry,) = json.loads(review.value.path().read_text())
        assert entry["accel"]["review"]["screen"] == "boundary"
        assert entry["gyro"]["terms"]["rate_random_walk"] == "disabled · zero"
        page.fill("#query", "")
        matrix.locator("summary").click()
        headers = page.locator(".list thead th")
        for column in [4, 2, 3, 5]:
            header = headers.nth(column)
            for descending in [False, True]:
                header.locator("button").press("Enter")
                assert header.get_attribute("aria-sort") == ("descending" if descending else "ascending")
                values = page.locator(".list tbody tr").evaluate_all(
                    "rows => rows.map(row => row.cells[" + str(column) + "].sortKey)"
                )
                known = [v for v in values if v is not None]
                assert known and values == sorted(known, reverse=descending) + [None] * (len(values) - len(known))
            ####
        ####
        for term, expected in [
            ("Analog Devices", "ADIS16470"),
            ("adis1647x", "ADIS16475-3"),
            ("95520-10-625", "GS520"),
            ("cat_5630598", "Cat 563-0598"),
            ("Pulse-40 V1", "Pulse-40"),
            ("ADIS16470AMLZ", "ADIS16470"),
        ]:
            page.fill("#query", term)
            assert headers.nth(5).get_attribute("aria-sort") == "descending"
            assert expected in page.locator(".list tbody a").all_text_contents()
        ####
        page.locator(".list tbody a").first.click()
        page.wait_for_selector("#model")
        assert page.locator(".visuals a[href*='mm.digikey.com']").count() == 1
        assert page.locator(".visuals a[href$='#page=36']").count() == 1
        page.go_back()
        page.wait_for_selector("#query")
        assert page.input_value("#query") == "ADIS16470AMLZ"
        page.go_forward()
        page.wait_for_selector("#model")
        chart = page.locator(".plot").first
        chart.scroll_into_view_if_needed()
        host = chart.locator(".chartHost")
        assert page.locator('#model select').last.input_value() == "X"
        host.wait_for()
        summary = page.locator("#model .modelCoverage")
        assert "axis unspecified" in summary.inner_text()
        assert "5 h · separate study" in summary.inner_text()
        assert "No duration validated" in summary.inner_text()
        assert "Gauss–Markov drift" in summary.inner_text()
        assert "Finite-band flicker" in summary.inner_text()
        fit = page.locator(".accumulation").get_by_label("Compare an experimental fit")
        fit.check()
        assert "failed the independent recording check" in page.locator(".accumulation .relative").inner_text()
        fit.uncheck()
        assert all("simulation" not in line["name"].lower() for line in host.evaluate(read)["series"])
        endpoint = figure_review(catalog["ADIS16470"].offerings[0])["gyro"]["traces"]["unspecified"]["tau_s"][-1]
        assert 3590 < endpoint < 3610
        assert max(line["data"][-1][0] for line in host.evaluate(read)["series"]) == endpoint
        page.get_by_text("Chart options", exact=True).click()
        page.get_by_label("Show projections beyond source figures").check()
        page.wait_for_selector(".principal svg")
        assert max(line["data"][-1][0] for line in host.evaluate(read)["series"]) == 86400
        page.get_by_label("Show projections beyond source figures").uncheck()
        page.get_by_text("Chart options", exact=True).click()
        page.wait_for_selector(".principal svg")
        report_panel = page.locator("#model .horizon")
        if report_panel.get_by_text("Download experimental long-duration profile").count():
            traces = host.evaluate(read)["series"]
            assert not any("Long-duration fit" in line["name"] or "Fit simulation · 512" in line["name"] for line in traces)
            assert "no interval passing both" in chart.text_content()
            report_panel.locator("summary").first.click()
            assert "source rises 33% while the selected profile falls 37%" in report_panel.inner_text()
            times = report_panel.locator("table").first.locator("tbody td:nth-child(2)")
            assert times.all_text_contents() == ["2 h", "4 h", "8 h", "12 h", "24 h"]
            report_panel.get_by_text("Sensitivity to an omitted bias walk").click()
            assert "Illustrative stress test" in report_panel.inner_text()
            with page.expect_download() as projection:
                report_panel.get_by_text("Download horizon results", exact=False).click()
            ####
            report = json.loads(projection.value.path().read_text())
            assert report["native"]["duration_s"] == 7200
            assert report["windows"]["gyro"][-1]["record_s"] == 16 * 86400
            assert report["long_fit"]["scores"]["gyro"]["windows"][-1]["requested_s"] == 86400
            with page.expect_download() as alternative:
                report_panel.get_by_text("Download experimental long-duration profile").click()
            ####
            profile = load_profile_document_stream(StringIO(alternative.value.path().read_text()))
            assert not profile.metadata.active
            assert np.all(np.asarray(profile.config.gyroscope.bias_random_walk_density) > 0)
            report_panel.locator("summary").first.click()
        ####
        page.get_by_text("Chart options", exact=True).click()
        page.locator('#model select').last.select_option("All axes")
        page.wait_for_function("document.querySelector('.plot .axes') !== null")
        initial = host.evaluate(read)["series"][0]["data"]
        page.locator("#model select").first.select_option("Band density")
        page.wait_for_url("**/band_density?model&view=Gyro+XYZ")
        chart.scroll_into_view_if_needed()
        assert initial != host.evaluate(read)["series"][0]["data"]
        chart.get_by_role("button", name="━ Y", exact=True).click()
        visible = host.evaluate(read)["series"]
        assert any("X/Z · Analytical prediction" in v["name"] for v in visible)
        assert len([v for v in visible if "Digitized" in v["name"]]) == 1
        chart.get_by_role("button", name="━ Y", exact=True).click()
        assert "0.008" in page.locator("#model tbody:visible").inner_text()
        source_panel = page.get_by_text("Source values for this profile", exact=True)
        source_panel.click()
        source_table = source_panel.locator("..")
        assert "0.008" in source_table.inner_text()
        assert "resolve_for_horizon" in page.get_by_text("Use in Python", exact=True).locator("..").text_content()
        first_page = source_table.locator("tbody th a").first
        assert (first_page.get_attribute("href") or "").endswith("#page=3")
        if "source-pdfs/" not in (first_page.get_attribute("href") or ""):
            assert "web.archive.org/" in (first_page.get_attribute("href") or "")
        ####
        with page.expect_download() as source_values:
            page.get_by_text("Download source values", exact=True).click()
        ####
        source_doc = json.loads(source_values.value.path().read_text())
        assert source_doc["profile"] == "band_density" and source_doc["cells"][0]["field"] == "gyro_density"
        assert source_doc["cells"][0]["printed"] == "0.008" and source_doc["cells"][0]["page"] == 3
        source_panel.click()
        with page.expect_download() as download:
            page.get_by_text("Export profile JSON").click()
        ####
        doc = load_profile_document_stream(StringIO(download.value.path().read_text()), fmt="json")
        assert doc.config == catalog["ADIS16470"].resolve("band_density").config
        chart = page.locator(".plot").first
        chart.locator(".menu summary").click()
        chart.get_by_text("Zoom in", exact=True).click()
        assert host.evaluate(read)["dataZoom"][0]["start"] > 0
        chart.get_by_text("Reset zoom", exact=True).click()
        assert host.evaluate(read)["dataZoom"][0]["start"] == 0
        for kind in ["SVG", "PNG", "CSV", "Arrays"]:
            with page.expect_download() as download:
                chart.get_by_text(kind, exact=True).click()
            ####
            assert download.value.path().stat().st_size > 0
            if kind == "SVG":
                svg = download.value.path().read_text()
                assert "ADIS16470 · Band density · Gyroscope X/Y/Z" in svg
                assert "Angular rate (°/s)" in svg
            ####
        ####
        axes = json.loads(download.value.path().read_text())
        assert axes["ylabel"] == "°/s"
        assert {line["channel"] for line in axes["lines"]} == {"Gyro X", "Gyro Y", "Gyro Z"}
        samples = axes["sources"][0]["samples"]
        result = simulate(catalog["ADIS16470"].resolve("band_density"), crc32(b"ADIS16470"), samples)
        np.testing.assert_array_equal(axes["lines"][0]["x"], result.tau)
        np.testing.assert_array_equal(axes["lines"][0]["y"], np.asarray(result.deviation)[:, 3] * np.rad2deg(1.0))
        rate = page.locator('[data-title="Rate error"]')
        page.locator(".additionalPlots>summary").click()
        rate.scroll_into_view_if_needed()
        rate.locator(".menu summary").click()
        points = np.array(rate.locator(".chartHost").evaluate(read)["series"][0]["data"])
        rate.get_by_text("Zoom in", exact=True).click()
        with page.expect_download() as download:
            rate.get_by_text("Arrays", exact=True).click()
        ####
        values = json.loads(download.value.path().read_text())["lines"][0]["y"]
        assert len(values) == samples
        np.testing.assert_array_equal(values, np.asarray(result.residual)[:, 3] * np.rad2deg(1.0))
        assert points[:, 1].min() == min(values) and points[:, 1].max() == max(values)
        page.goto(path.resolve().as_uri() + "#/device/ADIS16475-1?model")
        chart.scroll_into_view_if_needed()
        chart.get_by_text("Error contributions, fits and simulations").click()
        chart.get_by_text("Toggle experimental fit").click()
        comparison = host.evaluate(read)["series"]
        assert any("Digitized figure" in line["name"] for line in comparison)
        assert any("Fit simulation median" in line["name"] for line in comparison)
        page.get_by_text("Manufacturer curves and experimental fits", exact=True).click()
        with page.expect_download() as candidate:
            page.get_by_text("Export experimental profile JSON").click()
        ####
        study = load_profile_document_stream(StringIO(candidate.value.path().read_text()), fmt="json")
        assert study.config.gyroscope.bias_correlation_time and not study.metadata.active
        page.locator("nav").get_by_text("Compare").click()
        page.wait_for_selector(".compareTable")
        assert page.locator(".compareTable [aria-sort]").count() == 0
        assert "Matches source" in page.locator(".compareTable").inner_text()
        evidence = page.locator(".compareTable details").first
        evidence.locator("summary").click()
        assert evidence.locator("a").first.get_attribute("href").startswith("https://")
        evidence.locator("summary").click()
        page.get_by_text("Add device").click()
        search = page.get_by_label("Search comparison devices")
        search.fill("ADIS16470AMLZ")
        search.press("Enter")
        page.wait_for_function("document.querySelectorAll('.choose').length === 3")
        assert "ADIS16470~band_density" in page.url
        assert page.locator(".choose").first.inner_text() == page.locator(".choose").last.inner_text()
        all_rows = page.locator(".compareTable tbody tr").count()
        page.get_by_label("Show differences only").check()
        assert 0 < page.locator(".compareTable tbody tr").count() < all_rows
        saved_url = page.url
        page.reload()
        page.wait_for_selector(".compareTable")
        assert page.url == saved_url and page.get_by_label("Show differences only").is_checked()
        chart.scroll_into_view_if_needed()
        host.wait_for()
        assert chart.locator("svg").count() == 1
        page.locator(".compareTable .links button").last.click()
        page.wait_for_function("document.querySelectorAll('.choose').length === 2")
        page.goto(path.resolve().as_uri() + "#/compare/ADIS16470~nominal/ADIS16475-1~nominal")
        page.wait_for_selector(".modelCoverage table")
        assert page.locator(".accumulation .sigma").count() == 2
        chart.scroll_into_view_if_needed()
        assert host.evaluate(read)["yAxis"][0]["name"] == "Angular rate (°/s)"
        assert chart.locator(".legend").first.locator("button").all_text_contents() == [
            "━ ADIS16470", "━ ADIS16475-1"
        ]
        page.get_by_label("Sensor", exact=True).select_option("Accelerometer")
        density = page.locator('[data-title="Amplitude spectral density"]')
        page.locator(".additionalPlots>summary").click()
        density.scroll_into_view_if_needed()
        spectral = density.locator(".chartHost").evaluate(read)
        assert spectral["yAxis"][0]["name"] == "Acceleration (µg/√Hz)"
        density.locator(".menu summary").click()
        with page.expect_download() as original:
            density.get_by_text("Arrays", exact=True).click()
        ####
        raw = json.loads(original.value.path().read_text())
        assert raw["ylabel"] == "m/s²/√Hz"
        expected = np.asarray(raw["lines"][0]["y"]) * (1e6 / 9.80665)
        points = spectral["series"][0]["data"]
        assert points[0] is None and raw["lines"][0]["x"][0] == 0
        np.testing.assert_allclose(np.array(points[1:])[:, 1], expected[1:])
        rate.scroll_into_view_if_needed()
        assert rate.locator("h3").inner_text() == "Acceleration error"
        assert rate.locator(".chartHost").evaluate(read)["yAxis"][0]["name"] == "Acceleration (m/s²)"
        page.get_by_text("Chart options", exact=True).click()
        page.get_by_label("Allan variance", exact=True).check()
        chart.scroll_into_view_if_needed()
        assert host.evaluate(read)["yAxis"][0]["name"] == "Acceleration variance ((m/s²)²)"
        page.goto(path.resolve().as_uri() + "#/catalog/TDK%20InvenSense/icm42688p")
        page.wait_for_url("**/device/ICM-42688-P")
        assert "65 / 65 / 70" in page.locator("#model").inner_text()
        assert "Gauss–Markov drift (5 min)" in summary.inner_text()
        page.locator("#model select").first.select_option("Band density")
        page.wait_for_url("**/band_density?model")
        assert "White noise only" in summary.inner_text()
        assert "Gauss–Markov drift" not in summary.inner_text()
        # The record length, published averaging times and physical run
        # qualification are separate, including when another study extends one axis.
        def review_at(name: str, label: str, *, use_accel: bool = False, run: bool = False) -> str:
            page.goto(path.resolve().as_uri() + "#/device/" + name + "?model")
            page.wait_for_selector("#model .axisNote")
            page.wait_for_selector(".principal svg")
            if use_accel:
                page.get_by_label("Sensor", exact=True).select_option("Accelerometer")
            ####
            panel = page.locator("#model .intervalReview" if run else "#model .averagingReview")
            if not panel.evaluate("e => e.open"):
                panel.locator("summary").first.click()
            ####
            panel.get_by_role("button", name=label, exact=True).click()
            return panel.inner_text()
        ####

        day = review_at("icm_20948", "24 h")
        assert "Study 95% limits" in day and "Model low" in day and "2 whole windows of 24 h" in day
        assert "ICM-20948 trend sensitivity" in day and "Close at sampled points" in day
        day_axis = page.get_by_label("Axis", exact=True)
        if not day_axis.is_visible():
            page.get_by_text("Chart options", exact=True).click()
        ####
        day_axis.select_option("Z")
        day_result = page.locator("#model .caseReadings").inner_text()
        assert "Model high" in day_result and "0.2073×" in day_result
        day_axis.select_option("X")
        window_review = review_at("ADIS16477-2", "2 h")
        assert "A source point falls outside the fit window" in window_review
        assert "Figure trend stress test" in window_review
        early_review = review_at("ADIS16477-2", "1 s")
        assert "Short-time fit" in early_review
        repeated = review_at("ADIS16470", "30 min")
        assert "0 of 12 traces close" in repeated and "0 of 20" in repeated
        assert "fails the independent comparison" in repeated
        assert "Unassigned study traces" in review_at("ICM-42688-P", "30 min")
        page.get_by_label("Sensor", exact=True).select_option("Accelerometer")
        assert not page.locator("#model .averagingReview").is_visible()
        assert "Separate study only" in review_at("bmi085", "1 s", use_accel=True)
        secondary = review_at("bmi088", "12 h", use_accel=True)
        assert "Separate study only" in secondary and "Independent comparisons" in secondary
        page.get_by_label("Sensor", exact=True).select_option("Gyroscope")
        assert "Independent comparisons" not in page.locator("#model .averagingReview").inner_text()
        assert "Outside this test window" in review_at("hg1120ca50", "2 h", run=True)
        assert "No physical run duration" in review_at("hg5700aa01", "2 h", run=True)
        assert "Rev. 1.0 lists 0.005" in review_at("iam_20680ht", "2 h", run=True)
        assert "Reviewed archive" in page.locator("#model .intervalReview").inner_text()
        # Conditions and noise use two independently recovered editions.
        density = page.locator("#model .inputCitation a").filter(has_text="Reviewed archive")
        assert "iam-20680ht-v1.1.pdf#page=9" in (density.get_attribute("href") or "")
        condition = page.locator("#model .intervalReview a").filter(has_text="Reviewed archive")
        assert "Rev.1.0" in (condition.first.get_attribute("href") or "")
        # The Livox assembly fit has its own source. Only its component proxy cites TDK.
        review_at("livox_mid_360/m3dgr_experimental", "2 h", run=True)
        assert "M3DGR" in (page.locator("#model .inputCitation").text_content() or "")
        walk = page.locator("#model .intervalReview .walkTiming")
        page.get_by_label("Sensor", exact=True).select_option("Gyroscope")
        assert "39.865 s" in walk.inner_text() and "angle variance after 39.86 s" in walk.inner_text()
        page.get_by_label("Sensor", exact=True).select_option("Accelerometer")
        assert "velocity variance after 51.865 s" in walk.inner_text()
        page.get_by_label("Sensor", exact=True).select_option("Gyroscope")
        for name in ("icm_40609_d", "livox_mid_360/nominal"):
            review_at(name, "2 h", run=True)
            links = page.locator("#model .inputCitation a")
            archive = links.filter(has_text="Reviewed archive").get_attribute("href") or ""
            assert "ds-000330_icm-40609-d_v1.2.pdf#page=10" in archive
            assert not walk.count()
            if name.startswith("livox_"):
                assert "39.865 s" in (page.locator("#model .scenario .walkTiming").text_content() or "")
            ####
        ####
        sensitive = review_at("ADIS16500", "2 h", use_accel=True)
        assert "sensitive to the reading precision" in sensitive and "one-point shift" in sensitive
        page.get_by_label("Sensor", exact=True).select_option("Gyroscope")
        pulse_review = review_at("sbg_pulse_80", "2 h")
        assert "experimental fit passes" in pulse_review and "2-pixel shift" in pulse_review
        fit.check()
        assert "Allan averaging times of 14.42 s" in page.locator(".accumulation .relative").inner_text()
        fit.uncheck()
        assert "selected white noise alone exceeds" in day
        selector = page.get_by_label("Axis", exact=True)
        if not selector.is_visible():
            page.get_by_text("Chart options", exact=True).click()
        ####
        selector.select_option("Y")
        limitations = page.locator("#model .averagingReview").inner_text()
        assert "plotted change is too steep" in limitations and "experimental fit passes" in limitations
        selector.select_option("X")
        assert "plotted change is too steep" not in page.locator("#model .averagingReview").inner_text()
        chart.scroll_into_view_if_needed()
        assert not any("Long-duration fit" in s["name"] for s in host.evaluate(read)["series"])
        chart.get_by_text("Error contributions, fits and simulations").click()
        overlays = ("Long-duration fit", "Fit simulation · 512")
        if report_panel.get_by_text("Download experimental long-duration profile").count():
            for button in overlays:
                chart.get_by_role("button").filter(has_text=button).first.click()
            ####
            pulse = host.evaluate(read)["series"]
            for label in overlays:
                fitted = next(line for line in pulse if label in line["name"])
                assert max(point[0] for point in fitted["data"] if point) >= 7200
            ####
        else:
            # Clean builds have the published points but no optional long-run ensemble.
            assert any(line["symbol"] == "diamond" for line in host.evaluate(read)["series"])
            assert all(not chart.get_by_role("button").filter(has_text=label).count() for label in overlays)
            assert "No physical run duration" in review_at("sbg_pulse_80", "2 h", run=True)
        ####
        page.goto(path.resolve().as_uri() + "#/device/hg5700aa01")
        calibration = page.locator(".gradeCalibration")
        calibration.locator("summary").click()
        calibration.locator(".chartHost svg").wait_for()
        host_cal = calibration.locator(".chartHost")
        assert [len(v["data"]) for v in host_cal.evaluate(read)["series"]] == [26, 24, 22]
        assert "Median residuals by sensor temperature (°/h)" in calibration.inner_text()
        calibration.get_by_label("Calibration figure").select_option("Accelerometer bias")
        assert "Median residuals by sensor temperature (µg)" in calibration.inner_text()
        calibration.get_by_label("Calibration figure").select_option("Accelerometer misalignment")
        assert "Median residuals" not in calibration.inner_text()
        assert [v["name"] for v in host_cal.evaluate(read)["series"]] == ["Axy", "Axz"]
        assert "arcsec" in (host_cal.get_attribute("aria-label") or "")
        with page.expect_download() as export_calibration:
            calibration.get_by_text("Download calibration points").click()
        ####
        calibration_data = json.loads(export_calibration.value.path().read_bytes())
        assert len(calibration_data["panels"]) == 6
        assert calibration_data["panels"][3]["bias_bands"]["axes"]["Bx"]["difference"] > 0.19
        assert {r["part"] for r in calibration_data["readings"]["panels"]} == {"HG5700AA01"}
        page.goto(path.resolve().as_uri() + "#/device/hg5700ba01")
        page.get_by_role("heading", name="HG5700BA01", exact=True).wait_for()
        assert page.locator(".gradeCalibration").count() == 0
        page.goto(path.resolve().as_uri() + "#/device/hg4930ca51?model")
        case = page.locator("#model .scenario")
        case.locator("summary").click()
        assert case.locator("tbody tr").count() == 9
        assert "24 h" in case.locator("tbody tr").last.inner_text()
        with page.expect_download() as exported:
            case.get_by_text("Download scenario profile", exact=True).click()
        ####
        study = load_profile_document_stream(StringIO(exported.value.path().read_text()), fmt="json")
        assert not study.metadata.active and study.config.gyroscope.bias_random_walk_density == 1.0139e-7
        page.get_by_label("Overlay proxy on Allan chart").check()
        chart.scroll_into_view_if_needed()
        host.wait_for()
        assert any("HG4930 family proxy" in line["name"] for line in host.evaluate(read)["series"])
        page.goto(path.resolve().as_uri() + "#/device/sbg_pulse_40_v2")
        page.wait_for_selector("#model .axisNote")
        prior = page.locator('.refs a[href*="20250316063854"]')
        assert "V1 hardware" in prior.inner_text()
        assert "Feb 2022" in (prior.get_attribute("title") or "")
        assert page.locator('.refs a[href*="20261225214045"]').count() == 1
        axis = page.get_by_label("Axis", exact=True)
        assert "same parameters" in page.locator(".axisNote").inner_text()
        assert axis.is_visible()
        page.goto(path.resolve().as_uri() + "#/device/ADIS16505-1")
        page.wait_for_selector("#model .axisNote")
        assert axis.is_visible()
        assert "angular random walk" in page.locator(".axisNote").inner_text()
        reproduction = page.get_by_text("Longer runs · Figure reproduction", exact=True)
        reproduction.click()
        reproduction.locator("..").get_by_role("checkbox").check()
        page.locator("#model .principal").get_by_text("retrospective fit failed forward prediction", exact=False).wait_for()
        assert "Experimental fit screen" not in page.locator("#model .principal").inner_text()
        page.goto(path.resolve().as_uri() + "#/device/ADIS16477-2?model")
        bounded = page.get_by_text("Longer runs · Bounded figure fit", exact=True)
        bounded.click()
        bounded.locator("..").get_by_role("checkbox").check()
        chart.get_by_text("uses the 25 °C figure", exact=False).wait_for()
        chart.scroll_into_view_if_needed()
        fitted = next(line for line in host.evaluate(read)["series"] if "Bounded figure fit" in line["name"])
        times = [point[0] for point in fitted["data"] if point]
        assert min(times) == 0.1 and max(times) == 7200
        # Same identity, two independent choices. Enabling extrapolation must
        # never extend the bounded comparison or promote its qualification.
        title = page.get_by_text("Extrapolation · Figure trend stress test", exact=True)
        title.click()
        drawer = title.locator("..")
        trace_details = drawer.get_by_text("Figure readings and fit errors")
        trace_details.click()
        assert trace_details.locator("..").locator("tbody tr").count() == 6
        with page.expect_download() as exported:
            drawer.get_by_text("Download scenario profile", exact=True).click()
        ####
        study = load_profile_document_stream(StringIO(exported.value.path().read_text()), fmt="json")
        assert "stress_only" in study.metadata.tags and not study.metadata.active
        drawer.get_by_label("Overlay stress test and simulation").check()
        chart.get_by_text("stress test is hypothetical", exact=False).wait_for()
        chart.scroll_into_view_if_needed()
        rows = host.evaluate(read)["series"]
        stress = next(line for line in rows if "Figure trend stress test" in line["name"])
        times = [point[0] for point in stress["data"] if point]
        assert min(times) >= 0.1 and 7200 < max(times) < 20000
        page.get_by_text("Chart options", exact=True).click()
        page.get_by_label("Show projections beyond source figures").check()
        chart.scroll_into_view_if_needed()
        rows = host.evaluate(read)["series"]
        for name, end in (("Bounded figure fit", 7200), ("Figure trend stress test", 86400), ("Stress simulation", 86400)):
            series_item = next(line for line in rows if name in line["name"])
            assert max(point[0] for point in series_item["data"] if point) == end
        ####
        page.goto(path.resolve().as_uri() + "#/device/hg9900")
        page.wait_for_selector(".refs .explain")
        assert "0.0021 °/√h" in page.locator(".refs .explain").inner_text()
        assert "0.0041 °/h" in page.locator("#model").inner_text()
        page.goto(path.resolve().as_uri() + "#/catalog/Analog%20Devices/adis1647x")
        page.wait_for_selector(".variants")
        assert page.locator(".variants tbody tr").count() == 7
        assert page.locator(".variants .rangeScale").count() == 7
        assert page.locator(".variants .bar").count() == 14
        assert page.locator(".previewLegend button").count() == 3
        family_host = page.locator(".previewChart")
        assert len(family_host.evaluate(read)["series"]) == 3
        page.locator(".previewActions summary").click()
        page.get_by_label("Show simulated checks").check()
        page.locator(".previewActions summary").click()
        series = family_host.evaluate(read)["series"]
        assert len(series) == 3 + 2 * 7
        assert {"10⁻²", "10⁻¹", "1", "10¹", "10²", "10³", "10⁴"}.issubset(
            family_host.locator("svg text").all_text_contents()
        )
        assert sum(t["lineStyle"].get("type") == "dashed" for t in series) == 3
        toggle = page.locator(".previewLegend button").first
        toggle.click()
        assert len(family_host.evaluate(read)["series"]) == 14
        toggle.click()
        assert len(family_host.evaluate(read)["series"]) == 17
        page.get_by_label("Expand Gyroscope Allan deviation").click()
        page.wait_for_selector("dialog .previewChart")
        page.keyboard.press("Escape")
        page.locator("dialog").wait_for(state="detached")
        page.locator("nav").get_by_text("Methodology").click()
        page.wait_for_selector("#analysis", state="attached")
        page.locator("#finder").fill("HG5700")
        page.locator("#finder").press("ArrowDown")
        assert page.locator("#suggestions a").first.evaluate("a=>a===document.activeElement")
        page.keyboard.press("Escape")
        assert page.locator("#finder").evaluate("a=>a===document.activeElement")
        page.locator("#finder").fill("68905700-AA01")
        page.locator("#finder").press("Enter")
        photo = page.get_by_role("link", name="© Honeywell · Family photo, p. 1 ↗")
        brochure = urlsplit(photo.get_attribute("href") or "")
        assert brochure.path.lower().endswith(".pdf") and brochure.fragment == "page=1"
        if page.locator(".photo").count():
            page.wait_for_function("document.querySelector('.photo img')?.naturalWidth === 726")
        ####
        page.get_by_text("Supplementary research · 18 records", exact=True).click()
        with page.expect_download() as research_file:
            page.get_by_text("Export research evidence", exact=True).click()
        ####
        assert research_file.value.suggested_filename == "hg5700aa01-research.json"
        citation = json.loads(research_file.value.path().read_bytes())["sources"]["h5700"]
        assert citation["sha256"] is None and not citation["archive_replay_verified"]
        edition = citation["catalog_capture"]["edition"]
        archived = page.get_by_role("link", name=f"Archived edition · {edition} ↗", exact=True)
        assert archived.get_attribute("href") == citation["archive_url"]
        page.locator(".siblings").get_by_text("HG5700BA01").click()
        page.wait_for_url("**/device/hg5700ba01")
        review = page.locator("#model .intervalReview")
        review.locator("summary").click()
        review.get_by_role("button", name="24 h", exact=True).click()
        assert "12.02×" in review.inner_text()
        timing = review.locator(".timingStudy")
        assert "Allan deviation at 24 h (°/s)" in timing.inner_text()
        assert "Angle SD after 24 h (°)" in timing.inner_text()
        assert "4.25×" in timing.inner_text() and "1.023×" in timing.inner_text()
        assert "300 s" in timing.locator("tbody tr").first.inner_text()
        sort_timing = timing.get_by_role("button", name="Bias timing")
        sort_timing.click()
        sort_timing.click()
        assert timing.locator("tbody tr").first.inner_text().startswith("12 h test")
        page.set_viewport_size({"width": 320, "height": 844})
        assert timing.locator(".scroll").evaluate("el=>el.scrollWidth<=el.clientWidth")
        page.set_viewport_size({"width": 1360, "height": 940})
        review.get_by_role("button", name="2 h", exact=True).click()
        assert "1.474×" in timing.inner_text() and "4.25×" not in timing.inner_text()
        review.get_by_role("button", name="1 s", exact=True).click()
        assert "Check startup calibration" in review.inner_text()
        assert "Allan deviation at 1 s" in timing.inner_text()
        review.locator("summary").click()
        page.get_by_role("heading",name="HG5700BA01",exact=True).wait_for()
        page.get_by_text("Chart options", exact=True).wait_for()
        chart.scroll_into_view_if_needed()
        page.get_by_text("Analytical prediction", exact=False).first.wait_for()
        assert len(host.evaluate(read)["series"]) == 1
        chart.get_by_text("Error contributions, fits and simulations").click()
        chart.get_by_role("button").filter(has_text="Simulation at configured rate").click()
        chart.get_by_role("button").filter(has_text="Simulation median ·").first.click()
        curves = host.evaluate(read)["series"]
        assert curves[1]["data"][-1][0] == 86400
        assert curves[0]["data"][-1][0] < 1
        assert curves[2]["type"] == "scatter"
        assert curves[2]["data"][-1][0] >= 23 * 3600
        page.get_by_text("Chart options", exact=True).click()
        page.get_by_label("Allan variance", exact=True).check()
        page.wait_for_selector('.principal[data-title="Allan variance"] svg')
        np.testing.assert_allclose(host.evaluate(read)["series"][0]["data"][-1][1],curves[1]["data"][-1][1]**2)
        chart.get_by_text("Error contributions, fits and simulations").click()
        chart.get_by_role("button").filter(has_text="Simulation at configured rate").click()
        chart.get_by_role("button").filter(has_text="Simulation median ·").first.click()
        chart.get_by_text("Simulation P10–P90",exact=False).first.click()
        assert len(host.evaluate(read)["series"]) == 4
        assert host.evaluate(read)["series"][-1]["type"] == "custom"
        chart.get_by_text("Toggle all contributions").click()
        assert len(host.evaluate(read)["series"]) > 4
        page.get_by_label("Only samples simulated at the configured rate").check()
        page.wait_for_selector('.principal svg')
        assert all(c["data"][-1][0]<1 for c in host.evaluate(read)["series"])
        page.get_by_text("Compare variants →").click()
        page.wait_for_selector(".metric")
        assert page.locator(".metric b").all_text_contents() == ["0.025","0.012","0.006"]
        page.locator("nav").get_by_text("Methodology").click()
        page.wait_for_selector("#analysis", state="attached")
        page.wait_for_selector(".phase")
        assert page.locator(".phase").count() == 3
        assert page.locator(".phase a").count() == 9
        page.get_by_text("Additive errors", exact=True).click()
        page.locator("#signals select").first.select_option("Gauss–Markov")
        page.locator("#signals select").last.select_option("8 s")
        assert "lag 8 s" in page.locator("#signals figcaption").inner_text()
        page.locator("#signals select").first.select_option("White")
        assert page.locator("#signals select:visible").count() == 4
        page.locator("#transfer").scroll_into_view_if_needed()
        page.get_by_text("Ideal response",exact=True).click()
        assert "residual is +0" in page.locator("#transfer figcaption").inner_text()
        page.locator("#analysis").scroll_into_view_if_needed()
        page.wait_for_selector("#analysis .chartHost svg")
        preview = page.locator("#analysis .chartHost").first.evaluate(read)["series"]
        assert "Angular rate (rad/s)" in page.locator("#analysis svg text").all_text_contents()
        traces = {line["name"]: line["data"] for line in preview}
        assert set(traces) == {"Combined", "Simulation", "White", "Gauss–Markov", "Flicker", "Walk"}
        for key in ("Combined", "Simulation"):
            values = [y for x, y in traces[key]]
            assert traces[key][-1][0] == 1024
            assert min(values) < min(values[0], values[-1])
        ####
        page.locator("#analysis summary").click()
        with page.expect_download() as synthetic:
            page.locator("#analysis").get_by_text("Download synthetic IMU config", exact=True).click()
        ####
        assert ImuConfig.model_validate_json(synthetic.value.path().read_bytes()).gyroscope == stochastic_reference()
        page.locator("#analysis select").first.select_option("512 s")
        page.locator("#analysis select").last.select_option("ASD")
        assert "128 s" in page.locator("#analysis figcaption").inner_text()
        windows = page.locator("#analysis .recordWindows span")
        assert windows.all_text_contents() == ["τ = 128 s"] * 4
        assert "Amplitude spectral density" in page.locator("#analysis").inner_text()
        page.locator("#analysis .axes button").first.click()
        assert page.locator("#analysis .axes button").first.get_attribute("aria-pressed") == "false"
        for item in page.locator(".experiment").all():
            item.scroll_into_view_if_needed()
            item.locator("svg").first.wait_for()
        ####
        total = page.locator("#accumulation .chartHost")
        total.scroll_into_view_if_needed()
        components = {v["name"]: v["data"] for v in total.evaluate(read)["series"]}
        assert set(components) == {"Combined", "Turn-on bias", "White", "Gauss–Markov", "Flicker", "Walk"}
        assert components["Combined"][-1][0] == 86400
        assert components["Turn-on bias"][-1][1] == 864
        page.locator("#accumulation").get_by_text("Turn-on bias", exact=False).first.click()
        assert total.evaluate(read)["legend"][0]["selected"]["Turn-on bias"] is False
        page.locator("#triad").scroll_into_view_if_needed()
        page.locator("#triad select").first.select_option("Run gain")
        caption = page.locator("#triad figcaption")
        first_draw = caption.inner_text()
        page.locator("#triad select").last.select_option("33")
        assert caption.inner_text() != first_draw
        page.locator("#triad select").first.select_option("Quadratic")
        assert "both input signs" in caption.inner_text()
        page.wait_for_selector(".paper-index")
        assert page.locator("main math[display=block]").count() >= 8
        page.locator(".paper-index").get_by_text("Scale factor and radial nonlinearity").click()
        page.wait_for_url("**/methodology/scale-factor-and-radial-nonlinearity")
        assert page.locator("main h1").count() == 1
        if page.locator("main a[download]").count():
            with page.expect_download() as paper:
                page.locator("main a[download]").click()
            ####
            assert paper.value.path().read_bytes().startswith(b"%PDF-")
        ####
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        check_projections(page, path)
        page.goto(path.resolve().as_uri() + "#/perception")
        page.get_by_role("heading", name="Integrated perception sensors").wait_for()
        page.locator(".previewChart svg").first.wait_for()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        assert "Hesai QT128" in page.locator("main").inner_text()
        page.get_by_text("Livox Avia · M3DGR", exact=True).click()
        page.wait_for_url("**/livox_avia/m3dgr_experimental")
        page.get_by_text("IMU component · Bosch BMI088 →", exact=True).wait_for()
        assert "independent" in page.locator("main").inner_text().lower()
        for device in ("livox_avia", "livox_mid_360"):
            page.goto(path.resolve().as_uri() + "#/device/" + device)
            page.locator("#model .principal").scroll_into_view_if_needed()
            summary.filter(has_text="M3DGR assembly fit").wait_for()
            selector = page.locator("#model select").first
            assert "M3DGR" in selector.input_value()
            selector.select_option("Component proxy")
            page.wait_for_url("**/" + device + "/nominal?model")
            page.locator("#model .principal").scroll_into_view_if_needed()
            summary.filter(has_text="Component proxy").wait_for()
            assert selector.input_value() == "Component proxy"
        ####
        page.goto(path.resolve().as_uri() + "#/device/xsens_mti_630")
        page.get_by_text("Xsens · three-hour stationary study", exact=True).click()
        page.locator("details[open] .chartHost svg").nth(1).wait_for()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        page.goto(path.resolve().as_uri() + "#/catalog/Apple")
        page.get_by_role("link", name="iPhone (3)", exact=True).click()
        page.wait_for_url("**/catalog/Apple/iphone")
        page.get_by_role("heading", name="Phone studies and profiles").wait_for()
        assert "Apple iPhone 13 Pro · 17 records" in page.locator("main").inner_text()
        assert "Apple iPhone 4 · 48 records" in page.locator("main").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        for name, key in (("iPhone 4", "iphone_4"), ("iPhone 13 Pro", "iphone_13_pro")):
            page.get_by_role("link", name=name + " · White noise (N)", exact=True).click()
            page.wait_for_url("**/device/" + key)
            page.get_by_role("heading", name="Allan coefficients", exact=True).wait_for()
            assert page.evaluate("document.documentElement.scrollWidth") == 390
            page.get_by_role("link", name="Browse all iPhone studies →").click()
        ####
        page.get_by_role("link", name="iPhone XR · White noise (N)", exact=True).click()
        page.wait_for_url("**/device/iphone_xr")
        assert "Allan coefficients" in page.locator("#model").inner_text()
        page.locator("#model select").first.select_option(label="Experimental bias walk (N + K)")
        page.wait_for_url("**/iphone_xr/bias_walk?model")
        assert "Bias random walk" in summary.inner_text()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        for family_id, chart_count, note in (
            ("hg1700", 4, "quadratic temperature trend"),
            ("hg1930", 2, "0.062 °/√h"),
            ("hg4930", 2, "original coefficients"),
        ):
            page.goto(path.resolve().as_uri() + "#/catalog/Honeywell/" + family_id)
            summary = page.get_by_text("Family research · tested grade unknown", exact=True)
            summary.click()
            research_panel = summary.locator("..")
            assert note in research_panel.inner_text()
            if chart_count:
                research_panel.locator(".chartHost svg").nth(chart_count - 1).wait_for()
            ####
            assert research_panel.locator(".chartHost svg").count() == chart_count
            assert page.evaluate("document.documentElement.scrollWidth") == 390
            with page.expect_download() as family_file:
                research_panel.get_by_text("Export family research").click()
            ####
            payload = json.loads(family_file.value.path().read_text())
            assert payload["family"] == family_id and payload["tested_suffix"] is None
            extra = payload.get("coordinate_review", {}).get("figures", [])
            assert sum(len(s["figures"]) for s in payload["studies"]) + len(extra) == chart_count
            if family_id == "hg1930":
                assert "Stationary output across a day" in research_panel.inner_text()
                assert len(payload["runs"]["minute_plots"]["panels"]) == 6
                assert len(payload["studies"][0]["comparisons"]) == 6
            ####
            if family_id == "hg4930":
                assert payload["coefficients"][0]["n_si"] == 1.009e-5
                assert len(extra) == 2 and all(p["x_unit"] is None for p in extra)
                assert "5.61×" in research_panel.inner_text()
                for chart_host in research_panel.locator(".chartHost").all():
                    assert "Printed τ (unit unknown)" in (chart_host.get_attribute("aria-label") or "")
                    assert all(v["lineStyle"]["width"] == 0 for v in chart_host.evaluate(read)["series"])
                ####
            ####
        ####
        page.goto(path.resolve().as_uri() + "#/device/hg4930ca51")
        checks = page.get_by_text("Calibration evidence and sensitivity", exact=True)
        checks.click()
        assert "Factory fresh · grade C" in checks.locator("..").inner_text()
        page.locator("#model select").first.select_option("Ten year table")
        page.wait_for_url("**/ten_year?model")
        checks.click()
        assert "Full life (10 years) · grade C" in checks.locator("..").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        with page.expect_download() as calibration:
            page.get_by_text("Export calibration checks", exact=True).click()
        ####
        exported = json.loads(calibration.value.path().read_text())
        assert exported["profile"] == "ten_year" and exported["rows"][0]["value"] == 600
        assert "If all repeatability came from reset gain" in checks.locator("..").inner_text()
        assert exported["rows"][0]["trial_gain_sigma"] == 600e-6
        assert "trial_gain_sigma" not in exported["rows"][1]
        for device_id, heading, count in (
            ("hg1930ca50", "HG1930 family study · power cycles and Allan deviation", 2),
            ("ADIS16475-1", "Sensitivity error versus temperature", 1),
            ("ADIS16505-1", "Sensitivity error versus temperature", 2),
        ):
            page.goto(path.resolve().as_uri() + "#/device/" + device_id)
            summary = page.get_by_text(heading, exact=True)
            summary.click()
            panel = summary.locator("..")
            panel.locator(".chartHost svg").nth(count-1).wait_for()
            assert page.evaluate("document.documentElement.scrollWidth") == 390
            with page.expect_download() as traces_download:
                panel.get_by_text("Export characterization data").click()
            ####
            data = json.loads(traces_download.value.path().read_text())
            assert bool(data["runs"]) == device_id.startswith("hg")
            if device_id == "hg1930ca50":
                assert "Observed / predicted Allan deviation" in panel.inner_text()
                assert "8.58–9.88×" in panel.inner_text()
                assert data["family_review"]["tested_suffix"] is None
            ####
            assert data["records"][0]["device"] in device_id
            if not device_id.startswith("hg"):
                for trial in data["study"]["trials"]:
                    with page.expect_download() as fitted:
                        panel.get_by_role("button", name="Export experimental gain · " + trial["label"]).click()
                    ####
                    document = json.loads(fitted.value.path().read_text())
                    assert document == trial["document"]
                    assert not load_profile_document_stream(StringIO(json.dumps(document))).metadata.active
                ####
            ####
        ####
        # Exercise the bias downloads independently of the earlier burst of study exports.
        page.close()
        page = browser.new_page(offline=True, viewport={"width": 390, "height": 844})
        page.set_default_timeout(5000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        for device_id, count in (("ADIS16470", 2), ("ADIS16505-1", 0), ("ADIS16507-3", 2)):
            page.goto(path.resolve().as_uri() + "#/device/" + device_id)
            summary = page.get_by_text("Bias error versus temperature", exact=True)
            summary.click()
            panel = summary.locator("..")
            panel.locator(".chartHost svg").nth(1).wait_for()
            assert page.evaluate("document.documentElement.scrollWidth") == 390
            exports = panel.get_by_role("button", name="Export experimental bias")
            assert exports.count() == count
            quadratic = panel.get_by_role("button", name="Export quadratic bias")
            assert quadratic.count() == int(device_id != "ADIS16470")
            for button in quadratic.all():
                with page.expect_download() as saved:
                    button.click()
                ####
                profile = load_profile_document_stream(StringIO(saved.value.path().read_text()))
                assert "quadratic_thermal_bias" in profile.metadata.tags and not profile.metadata.active
            ####
            if device_id == "ADIS16507-3":
                assert "cooling minus warming is 2.19" in panel.inner_text()
            ####
            if device_id == "ADIS16505-1":
                assert "The quadratic fit improved" in panel.inner_text()
            ####
            for button in exports.all():
                with page.expect_download() as saved:
                    button.click()
                ####
                profile = load_profile_document_stream(StringIO(saved.value.path().read_text()))
                assert "thermal_bias" in profile.metadata.tags and not profile.metadata.active
            ####
        ####
        paths = [f"/device/{d.name}/{name}" for d in devices for name in d.profiles]
        result = page.evaluate(
            """async paths => {
          let charts=0;
          const archives=new Set(),local=new Set();
          for(const path of paths){
            await new Promise(done=>{
              window.addEventListener('hashchange',done,{once:true});
              location.hash=path;
            });
            if(!document.querySelector('#model') || document.documentElement.scrollWidth>390 ||
               /NaN|Infinity|undefined/.test(document.querySelector('main').innerHTML))throw Error(path);
            const coverage=document.querySelector('.modelCoverage');
            if(!coverage?.textContent.includes('Physical run validation') ||
               !document.querySelector('.accumulation .sigma') ||
               document.querySelector('.accumulation .relative'))throw Error('Missing or ambiguous scope '+path);
            const inputs=document.querySelector('#model .inputCitation')?.closest('details');
            if(inputs){
              inputs.open=true;
              if(document.documentElement.scrollWidth>390)throw Error('Source disclosure overflow '+path);
              inputs.open=false;
            }
            if(path.startsWith('/device/hg1930')){
              const ppm={a:1000,b:800,c:600}[path.split('/')[2][6]];
              if(!document.querySelector('main').textContent.includes('gyro '+ppm+' ppm'))throw Error(path);
            }
            if(path.startsWith('/device/cat_')&&!document.querySelector('.modelCoverage')?.textContent.includes('proxy'))
              throw Error('Missing proxy warning '+path);
            if(document.querySelector('thead th:not(:has(button))') ||
               document.querySelector('table:not(:has(thead))'))throw Error('Missing sortable headers '+path);
            if(path.startsWith('/device/cat_')&&document.querySelector('.visuals a[href*="#page="]'))
              throw Error('Proxy photograph '+path);
            const plots=document.querySelectorAll('.plot');
            plots[4].closest('details').open=true;
            for(const plot of plots){
              if(!plot.querySelector('.chartHost')){
                plot.scrollIntoView({block:'center'});
                const deadline=performance.now()+5000;
                while(!plot.querySelector('.chartHost')){
                  await new Promise(requestAnimationFrame);
                  if(performance.now()>deadline)throw Error(path+' '+plot.dataset.title);
                }
              }
              if(!plot.querySelector('svg')&&!plot.querySelector('[hidden]'))throw Error(path);
              charts++;
            }
            if(document.documentElement.scrollWidth>390)throw Error('Overflow '+path);
            for(const a of document.querySelectorAll('.refs a')){
              if(a.href.includes('github.com/sheepfling'))throw Error(a.href);
              if(a.textContent.startsWith('Archived PDF'))archives.add(a.href);
              if(a.textContent.startsWith('Local PDF'))local.add(a.getAttribute('href'));
            }
          }
          return {charts,archives:archives.size,local:[...local]};
        }""",
            paths,
        )
        assert result["charts"] == len(paths) * 7
        assert result["archives"] > 0
        for local in result["local"]:
            assert (path.parent / local.split("#")[0]).is_file()
        ####
        assert not errors, errors[:2]
        print(
            len(paths),
            "profiles,",
            result["charts"],
            "plots,",
            result["archives"],
            "PDF captures,",
            len(result["local"]),
            "local PDFs",
        )
        browser.close()
    ####
####




if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, nargs="?", default=Path("artifacts/catalog.html"))
    parser.add_argument("--channel", help="Installed Chromium channel, for example chrome")
    args = parser.parse_args()
    check(args.path, args.channel)
####
