"""Optional offline acceptance check. Run after generating the full catalog with plots."""

import argparse
import json
from importlib import import_module
from io import StringIO
from pathlib import Path
from zlib import crc32

import numpy as np

from imu_error_model import ImuConfig, catalog, load_profile_document_stream
from examples.catalog_allan import predictions
from examples.catalog_data import simulate
from examples.catalog_experiments import stochastic_reference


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
        featured_ids = ["ADIS16470", "sbg_pulse_40", "hg5700ba01"]
        selector = page.locator(".hero select")
        assert selector.input_value() == "Gyroscope"
        for sensor, axis, unit in [("Gyroscope", "Gyro X", "°/s"), ("Accelerometer", "Accel X", "m/s²")]:
            selector.select_option(sensor)
            assert page.locator(".hero h3").inner_text() == sensor + " Allan deviation"
            assert f"Allan deviation ({unit})" in hero.locator("svg text").all_text_contents()
            for name, line in zip(featured_ids, hero.evaluate(read)["series"], strict=True):
                profile = catalog[name].resolve("nominal")
                expected, _ = predictions(profile.config, profile.sample_period_s)
                assert "Analytical prediction" in line["name"]
                np.testing.assert_array_equal(line["data"], np.column_stack((expected.tau, expected.values[axis])))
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
        page.get_by_text("Chart options", exact=True).click()
        page.locator('#model select').last.select_option("All axes")
        page.wait_for_function("document.querySelector('.plot .axes') !== null")
        initial = host.evaluate(read)["series"][0]["data"]
        page.locator("#model select").first.select_option("Band density")
        page.wait_for_url("**/band_density?model&view=Gyro+XYZ")
        chart.scroll_into_view_if_needed()
        assert initial != host.evaluate(read)["series"][0]["data"]
        chart.get_by_role("button", name="━ Y", exact=True).click()
        assert len(host.evaluate(read)["series"]) == 6
        chart.get_by_role("button", name="━ Y", exact=True).click()
        assert "0.008" in page.locator("#model tbody:visible").inner_text()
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
        chart.get_by_text("Error contributions and reference data").click()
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
        page.get_by_text("Baseline · Gyroscope X", exact=False).first.wait_for()
        chart.scroll_into_view_if_needed()
        assert host.evaluate(read)["yAxis"][0]["name"] == "Angular rate (°/s)"
        assert chart.locator(".legend").first.locator("button").all_text_contents() == [
            "━ ADIS16470", "━ ADIS16475-1"
        ]
        page.get_by_label("Sensor", exact=True).select_option("Accelerometer")
        density = page.locator('[data-title="Amplitude spectral density"]')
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
        assert "300 s bias" in page.locator("#model").inner_text()
        page.locator("#model select").first.select_option("Band density")
        page.wait_for_url("**/band_density?model")
        assert "300 s bias" not in page.locator("#model").inner_text()
        page.goto(path.resolve().as_uri() + "#/device/sbg_pulse_40_v2")
        page.wait_for_selector("#model .axisNote")
        axis = page.get_by_label("Axis", exact=True)
        assert not axis.is_visible()
        assert "same parameters" in page.locator(".axisNote").inner_text()
        page.get_by_text("Chart options", exact=True).click()
        assert axis.is_visible()
        page.goto(path.resolve().as_uri() + "#/device/ADIS16505-1")
        page.wait_for_selector("#model .axisNote")
        assert axis.is_visible()
        assert "angular random walk" in page.locator(".axisNote").inner_text()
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
        page.wait_for_selector(".photo img")
        assert page.locator(".photo img").evaluate("e=>e.naturalWidth") == 726
        page.get_by_text("Supplementary research · 18 records", exact=True).click()
        with page.expect_download() as research_file:
            page.get_by_text("Export research evidence", exact=True).click()
        ####
        assert research_file.value.suggested_filename == "hg5700aa01-research.json"
        page.locator(".siblings").get_by_text("HG5700BA01").click()
        page.wait_for_url("**/device/hg5700ba01")
        page.get_by_role("heading",name="HG5700BA01",exact=True).wait_for()
        page.get_by_text("Chart options", exact=True).wait_for()
        chart.scroll_into_view_if_needed()
        page.get_by_text("Analytical prediction", exact=False).first.wait_for()
        curves = host.evaluate(read)["series"]
        assert curves[1]["data"][-1][0] == 36000
        assert curves[0]["data"][-1][0] < 1
        assert curves[2]["type"] == "scatter"
        assert curves[2]["data"][-1][0] >= 10000
        page.get_by_text("Chart options", exact=True).click()
        page.get_by_label("Allan variance", exact=True).check()
        page.wait_for_selector('.principal[data-title="Allan variance"] svg')
        np.testing.assert_allclose(host.evaluate(read)["series"][1]["data"][-1][1],curves[1]["data"][-1][1]**2)
        chart.get_by_text("Error contributions and reference data").click()
        chart.get_by_text("Simulation P10–P90",exact=False).first.click()
        assert len(host.evaluate(read)["series"]) == 4
        assert host.evaluate(read)["series"][-1]["type"] == "custom"
        chart.get_by_text("Toggle all contributions").click()
        assert len(host.evaluate(read)["series"]) > 4
        page.get_by_label("Native-rate simulation only").check()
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
            page.get_by_text("Download synthetic IMU config", exact=True).click()
        ####
        assert ImuConfig.model_validate_json(synthetic.value.path().read_bytes()).gyroscope == stochastic_reference()
        page.locator("#analysis select").first.select_option("512 s")
        page.locator("#analysis select").last.select_option("ASD")
        assert "128 s" in page.locator("#analysis figcaption").inner_text()
        assert "Amplitude spectral density" in page.locator("#analysis").inner_text()
        page.locator("#analysis .axes button").first.click()
        assert page.locator("#analysis .axes button").first.get_attribute("aria-pressed") == "false"
        for item in page.locator(".experiment").all():
            item.scroll_into_view_if_needed()
            item.locator("svg").first.wait_for()
        ####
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
        page.goto(path.resolve().as_uri() + "#/device/iphone_xr")
        assert "Reported Allan coefficients" in page.locator("#model").inner_text()
        page.locator("#model select").first.select_option(label="Experimental bias walk (N + K)")
        page.wait_for_url("**/iphone_xr/bias_walk?model")
        assert "independent bias diffusion" in page.locator("#model").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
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
            if(path.startsWith('/device/hg1930')){
              const ppm={a:1000,b:800,c:600}[path.split('/')[2][6]];
              if(!document.querySelector('main').textContent.includes('gyro '+ppm+' ppm'))throw Error(path);
            }
            if(path.startsWith('/device/cat_')&&!document.querySelector('.warn')?.textContent.includes('proxy'))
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
