"""Optional offline acceptance check. Run after generating the full catalog with plots."""

import argparse
import csv
import json
import re
from importlib import import_module
from io import StringIO
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from zipfile import ZipFile
from zlib import crc32

import numpy as np

from imu_error_model import ImuConfig, load_profile_document_stream
from imu_catalog import catalog
from examples.catalog import cases
from examples.catalog.field_studies import cross_checks
from examples.catalog.recommendations import FIT, recommendation
from examples.qualification.horizon import timing_study
from examples.studies.bias_study import bias_studies
from imu_catalog.qualification import figure_comparison, horizon_evidence, model_guide, profile_scope, stress_case
from imu_catalog.qualification.analytical import prediction
from imu_catalog.qualification.transitions import native_moments
from examples.catalog_explorer import figure_review, figure_studies
from examples.catalog.data import simulate
from research.allan.models.reviewed import library
from research.archives import inventory
from research.bundle import model_pair
from research.ingestion import review
from examples.catalog.experiments import stochastic_reference


def exports_for(page: Any) -> Any:
    """Open the device export dialog and wait for channel-specific data."""
    page.locator(".exportButton").click()
    panel = page.locator(".exportDialog")
    panel.locator("button").nth(1).wait_for()
    if panel.locator("details").count():
        panel.locator("details summary").click()
    ####
    return panel
####


def export_file(page: Any, label: str) -> None:
    """Download a named artifact and return to the article."""
    panel = exports_for(page)
    panel.get_by_role("button", name=label).first.click()
    page.keyboard.press("Escape")
    panel.wait_for(state="detached")
####


def has_long_fit(page: Any) -> bool:
    """Determine whether this build includes the long-duration ensemble."""
    panel = exports_for(page)
    available = panel.get_by_text("Download experimental long-duration profile").count() > 0
    page.keyboard.press("Escape")
    panel.wait_for(state="detached")
    return available
####


def plotted_series(chart: Any) -> dict[str, np.ndarray]:
    """Index visible series by full label. Each array holds seconds and displayed ordinates."""
    graph = chart.locator("[_echarts_instance_]").first
    pairs = graph.evaluate("""e=>echarts.getInstanceByDom(e).getOption().series.map(
        s=>[s.name,s.data.filter(p=>p&&p[1]!=null)])""")
    return {label: np.asarray(values, dtype=float) for label, values in pairs}
####


def displayed_values(text: str, unit: str) -> list[float]:
    """Read visible decimal values for a single unit without coupling checks to sentence wording."""
    return [float(v) for v in re.findall(r"(?<![.\d])([0-9]+(?:\.[0-9]+)?)" + re.escape(unit), text)]
####


def check_display(text: str, unit: str, expected: float) -> None:
    """Allow rounding to four significant digits while preserving engineering units."""
    numbers = displayed_values(text, unit)
    assert any(np.isclose(v, expected, atol=0, rtol=5e-4) for v in numbers), (text, unit, expected)
####


def check_family_ratios(panel: Any, comparison: dict[str, dict[str, list[dict]]]) -> None:
    """Compare each displayed range with the matching axis pairings in the exported FFI study."""
    table = panel.locator("table").filter(has_text="Flicker scenario")
    rows = table.locator("tbody tr").all()
    intervals = [(channel, band) for channel in ("gyroscope", "accelerometer") for band in ("below_100s", "from_100s")]
    for row, (channel, band) in zip(rows, intervals, strict=True):
        assert row.locator("th").inner_text().lower() == channel
        for label, cell in zip(("profile", "family_proxy"), row.locator("td").all()[1:], strict=True):
            values = [x["median_observed_over_model"] for x in comparison[channel][label] if x["window"] == band]
            text = cell.inner_text()
            assert text.endswith("×")
            limits = [float(v) for v in re.split("[–—]", text[:-1])]
            # Endpoints are rounded independently to three significant digits.
            np.testing.assert_allclose(limits, [min(values), max(values)], rtol=5e-3, atol=0)
        ####
    ####
####


def check_timing(panel: Any, device: str, elapsed_s: int) -> None:
    """Check both factors for every timing trial, independent of sort order or display precision."""
    selected = model_guide(device).selected
    axis, dt = selected.config.gyroscope, selected.sample_period_s
    native = native_moments(axis, dt, round(elapsed_s / dt))
    trials = timing_study(axis, dt, native)
    assert trials
    rows = panel.locator("tbody tr")
    assert rows.count() == 1 + len(trials)
    for trial in trials:
        hours = trial["correlation_s"] / 3600
        row = rows.filter(has_text=f"{hours:g} h test")
        for col, factor in enumerate((trial["allan_ratio"][0], trial["integral_ratio"][0]), 1):
            assert factor is not None
            check_display(row.locator("td").nth(col).inner_text(), "×", factor)
        ####
    ####
####


def check_readings(chart: Any, device: str, profile: str, *, axis: str = "X", variance: bool = False) -> None:
    """Check plotted gyroscope samples, then compare the displayed gap with eligible readings only."""
    src = figure_comparison(device, profile, sensor="gyro")
    assert src and not src.provisional
    trace = src.axes[axis]
    record_s = horizon_evidence(device, profile).source_record_s
    graph = plotted_series(chart)
    measured = graph["Digitized figure"]
    modeled = graph["Analytical prediction"]
    power = 2 if variance else 1
    np.testing.assert_allclose(measured[:, 0], trace.tau_s, rtol=1e-12)
    np.testing.assert_allclose(measured[:, 1], np.degrees(trace.observed_si) ** power, rtol=1e-10)
    config = catalog[device].resolve(profile).config
    expected = prediction(config, "gyro", axis, tuple(modeled[:, 0]))
    np.testing.assert_allclose(modeled[:, 1], np.degrees(expected) ** power, rtol=1e-10)
    eligible = [i for i, t in enumerate(trace.tau_s) if trace.at(t).usable_for_record(record_s)]
    ratios = np.asarray(trace.observed_si) / trace.predicted_si
    worst = max(eligible, key=lambda i: abs(np.log(ratios[i])))
    note = chart.locator(".readingKey").inner_text()
    check_display(note, "×", max(ratios[worst], 1 / ratios[worst]) ** power)
    if record_s:
        count = int(record_s // trace.tau_s[worst])
        assert count >= 2
        if count < 10:
            assert displayed_values(note, " whole windows") == [count]
        else:
            assert not displayed_values(note, " whole windows")
        ####
    ####
####


def check_curve_choices(page: Any, path: Path) -> None:
    """Keep the board fit, chip control and two opt-in drift scenarios separate offline."""
    root = path.resolve().as_uri() + "#/device/"
    page.goto(root + "bmi088?section=allan")
    chart = page.locator("#allan")
    note = chart.locator(".readingKey")
    alternative = chart.locator(".curveAlternative")
    note.wait_for()
    study = "huang_experimental"
    check_readings(chart, "bmi088", study)
    trace = plotted_series(chart)
    observed, modeled = trace["Digitized figure"], trace["Analytical prediction"]
    t_lowest = observed[np.argmin(observed[:, 1]), 0]
    i = int(np.argmin(modeled[:, 1]))
    assert 0 < i < len(modeled) - 1
    t_minimum, = [t for t in displayed_values(note.inner_text(), " s") if modeled[i-1, 0] < t < modeled[i+1, 0]]
    check_display(note.inner_text(), " s", t_lowest)
    assert "Longer runs · compare Chip" not in page.locator(".modelCoverage").inner_text()
    with page.expect_download() as source:
        export_file(page, "Download source values")
    ####
    raw = json.loads(source.value.path().read_bytes())
    assert raw["profile"] == "huang_experimental" and len(raw["cells"]) == 12
    for sensor in ("gyro", "accel"):
        white, drive = raw["normalization"][sensor]
        assert white["variance_period_s"] == drive["variance_period_s"] == .01
        assert white["multiplier"] is None and drive["multiplier"] is None
    ####
    readings = chart.get_by_role("button", name="◆ Digitized figure", exact=True)
    readings.press("Enter")
    assert "Digitized figure" not in plotted_series(chart)
    assert displayed_values(note.inner_text(), " s") == [t_minimum]
    assert not displayed_values(note.inner_text(), "×")
    readings.press("Enter")
    axis = page.get_by_label("Axis", exact=True)
    axis.select_option("Y")
    check_readings(chart, "bmi088", study, axis="Y")
    axis.select_option("X")
    check_readings(chart, "bmi088", study)
    chart.locator(".allanOptions > summary").press("Enter")
    chart.locator("[data-option=variance]").check()
    check_readings(chart, "bmi088", study, variance=True)
    check_display(note.inner_text(), " s", t_minimum)
    chart.get_by_label("Allan deviation", exact=True).check()
    alternative.locator("a").press("Enter")
    page.wait_for_url("**/bmi088/nominal?section=allan")
    note.filter(has_text="Chip noise").wait_for()
    check_readings(chart, "bmi088", "nominal")
    assert np.all(np.diff(plotted_series(chart)["Analytical prediction"][:, 1]) < 0)
    page.get_by_label("Sensor", exact=True).select_option("Accelerometer")
    page.locator(".accumulation").filter(has_text="Accelerometer X").wait_for()
    page.get_by_label("Axis", exact=True).select_option("Z")
    page.locator(".accumulation").filter(has_text="Accelerometer Z").wait_for()
    alternative.locator("a").press("Enter")
    page.wait_for_url("**/huang_experimental?**")
    note.filter(has_text="Board study").wait_for()
    assert page.get_by_label("Sensor", exact=True).input_value() == "Accelerometer"
    assert page.get_by_label("Axis", exact=True).input_value() == "Z"
    assert "Accelerometer Z" in page.locator(".accumulation").inner_text()
    for name, overlay in (
        ("icm_20948", "Peak error fit · 100 Hz board"),
        ("sbg_pulse_80", "Pulse figure comparison"),
    ):
        previous = chart.locator("[_echarts_instance_]").first.element_handle()
        page.goto(root + name + "?section=allan")
        page.wait_for_function("e => !e.isConnected", arg=previous)
        check_readings(chart, name, "nominal")
        if name == "icm_20948":
            assert "beyond half the reported recording length" in note.inner_text()
        ####
        sigma = page.locator(".accumulation .sigma")
        before = sigma.inner_text()
        alternative.get_by_role("button", name="Compare figure fit").press("Enter")
        chart.get_by_role("button", name=overlay, exact=False).first.wait_for()
        assert "fit=1" in page.url and "unchanged" in alternative.inner_text()
        assert sigma.inner_text() == before
        alternative.get_by_role("button", name="Hide figure fit").press("Enter")
        assert "fit=1" not in page.url
    ####
    for name, label, option in (
        ("hg9900", "drift scenario", "growth"),
        ("hg4930ba51", "family proxy", "proxy"),
    ):
        previous = chart.locator("[_echarts_instance_]").first.element_handle()
        page.goto(root + name + "?section=allan")
        page.wait_for_function("e => !e.isConnected", arg=previous)
        choice = page.get_by_label("Profile", exact=True)
        before = choice.input_value()
        base = plotted_series(chart)["Analytical prediction"]
        assert np.all(np.diff(base[:, 1]) < 0)
        alternative.get_by_role("button", name=f"Compare {label}").press("Enter")
        assert f"{option}=1" in page.url
        curves = plotted_series(chart)
        np.testing.assert_array_equal(curves.pop("Analytical prediction"), base)
        scenario, = curves.values()
        k = int(np.argmin(scenario[:, 1]))
        assert 0 < k < len(scenario) - 1
        assert any(scenario[k-1, 0] <= t <= scenario[k+1, 0]
                   for t in displayed_values(alternative.inner_text(), " s"))
        assert choice.input_value() == before and "unchanged" in alternative.inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        alternative.get_by_role("button", name=f"Hide {label}").press("Enter")
        assert f"{option}=1" not in page.url and not alternative.locator("small").count()
        assert set(plotted_series(chart)) == {"Analytical prediction"}
    ####
####


def check_projections(page: Any, path: Path) -> None:
    """Check the same controls and underlying arrays with or without optional run reports."""
    root = path.resolve().as_uri() + "#/device/"
    coverage = page.locator(".modelCoverage")
    elapsed = page.locator(".accumulation")
    estimate = elapsed.locator(".sigma")
    page.goto(root + "icm_20948")
    assert "±16 g" in page.locator(".identity .specs").inner_text()
    assert "±2000 °/s" in page.locator("#specifications").inner_text()
    assert "accelerometer off" in page.locator("#parameters").inner_text()
    links = page.locator(".profileLinks")
    links.get_by_text("Model configuration").press("Enter")
    page.locator("#parameters:focus").wait_for()
    code = page.locator("#parameters .profileCode")
    code.get_by_text("View profile JSON", exact=True).press("Enter")
    document = json.loads(code.locator("pre").first.inner_text())
    assert document["model_name"] and document["gyroscope"]
    # Offline browsers may deny clipboard access. Keep the full JSON selectable.
    page.evaluate("Object.defineProperty(navigator, 'clipboard', {value: undefined, configurable: true})")
    code.get_by_role("button", name="Copy JSON").press("Enter")
    assert json.loads(page.evaluate("window.getSelection().toString()")) == document
    page.evaluate("delete navigator.clipboard")
    code.get_by_text("View profile JSON", exact=True).press("Enter")
    code.get_by_text("Use in Python", exact=True).press("Enter")
    assert 'catalog["icm_20948"].resolve("nominal")' in code.locator("pre:visible").first.inner_text()
    links.get_by_text("Sources and archives").press("Enter")
    page.locator("#references:focus").wait_for()
    source = page.locator("#ref-1").get_by_role("link", name="Original source")
    assert source.get_attribute("href") == document["metadata"]["sources"][0]["url"]
    assert page.locator("#ref-1 a[href*='web.archive.org/web/20']").count()
    toc = page.locator(".contents")
    if not toc.evaluate("el => el.open"):
        toc.locator("summary").press("Enter")
    ####
    toc.get_by_text("Validation and limitations").press("Enter")
    page.wait_for_url("**?section=validation")
    page.locator("#validation:focus").wait_for()
    assert "66 h" in page.locator(".conclusion").inner_text()
    with page.expect_download() as package:
        export_file(page, "Complete device package")
    ####
    with ZipFile(package.value.path()) as archive:
        assert archive.testzip() is None
        assert json.loads(archive.read("icm_20948-nominal.json")) == document
        assert b"observed_deviation" in archive.read("icm_20948-nominal-readings.csv")
        assert json.loads(archive.read("icm_20948-nominal-plots.json"))["device"] == "icm_20948"
    ####
    page.goto(root + "intel_realsense_l515?model")
    page.wait_for_selector(".principal svg")
    checked = review()
    register = inventory(checked)
    expected = model_pair(checked.profiles["intel_realsense_l515", "nominal"], register)
    with page.expect_download() as paired:
        export_file(page, "Download model pair")
    ####
    pair = json.loads(paired.value.path().read_bytes())
    assert pair == json.loads(json.dumps(expected))
    assert pair["selected"]["input_device"] == "bmi085"
    assert pair["extended"]["role"] == "walk_case"
    assert pair["extended"]["physical_run_limit_s"] is None
    coverage.locator(":scope > details > summary").click()
    assert not page.locator("#model .controls details").count()
    assert page.locator(".allanArea .allanOptions").count() == 1
    help_button = coverage.get_by_role("button", name="Model scope · White noise only")
    help_button.press("Enter")
    dialog = page.get_by_role("dialog", name="Model scope")
    assert "Selected · White noise only" in dialog.inner_text()
    assert "Includes time-varying bias" in dialog.inner_text()
    page.keyboard.press("Escape")
    dialog.wait_for(state="detached")
    assert help_button.evaluate("e => e === document.activeElement")
    with page.expect_download() as classification:
        export_file(page, "Export characterization")
    ####
    record = json.loads(classification.value.path().read_text())
    assert record["summary"]["basis"] == "proxy"
    assert record["summary"]["projection"] == "partial"
    assert record["physical_run_limit_s"] is None and not record["source_traces"]
    assert record["basis"]["gyro"]["turn_on"] == "off"
    assert record["model_guide"]["instrument"]["packaging"] == "embedded LiDAR IMU"
    assert record["model_guide"]["agreement"]["gyro"]["selected"] == {}
    steps = coverage.get_by_role("list", name="From evidence to model")
    assert steps.locator("li").count() == 3
    assert "0.014" in steps.inner_text() and "rad/s/√Hz" in steps.inner_text()
    steps.get_by_text("Source and conversion", exact=False).click()
    origin = page.locator("#profileSource")
    assert origin.locator("summary").evaluate("e => e === document.activeElement")
    assert "Component proxy" in origin.inner_text() and "Converted value" in origin.inner_text()
    with page.expect_download() as downloaded:
        export_file(page, "Download source values")
    ####
    inputs = json.loads(downloaded.value.path().read_text())
    assert inputs["source_device"] == "bmi085"
    assert inputs["normalization"]["gyro"][0]["source_si"][0] == np.deg2rad(0.014)
    assert "Component proxy · Bosch BMI085" in coverage.inner_text()
    assert "No assembly curve" in page.locator(".conclusion").inner_text()
    assert "Not established" in page.locator(".conclusion").inner_text()
    assert coverage.locator(".timeRuler").count() == 0
    assert coverage.get_by_text("Not modeled", exact=True).count() == 2
    guide = model_guide("intel_realsense_l515")
    hour = guide.project(3600)
    drift = stress_case("intel_realsense_l515")
    assert drift and drift.kind == "shape_stress"
    dt = drift.document.sample_period_s
    stress = native_moments(drift.config.gyroscope, dt, round(hour.elapsed_s / dt)).integral_sigma[0]
    check_display(estimate.inner_text(), "°", np.degrees(hour.selected.angle_rad[0]))
    assert not elapsed.locator(".relative").count()
    assert not elapsed.locator(".altOptions").is_visible()
    domain = "e => echarts.getInstanceByDom(e).getOption().series.map(s => s.data.map(p => p?.[0]))"
    host = page.locator(".principal .chartHost")
    original = host.evaluate(domain)
    assert not elapsed.get_by_role("checkbox").count()
    elapsed.get_by_text("Compare alternative assumptions").click()
    assert not elapsed.locator(".relative").count()
    walk_help = elapsed.get_by_role("button", name="How does bias random walk work?")
    walk_help.press("Enter")
    assert "2 h of averaging" in page.get_by_role("dialog", name="Bias random walk").inner_text()
    page.keyboard.press("Escape")
    assert walk_help.evaluate("el => document.activeElement === el")
    assert not elapsed.locator(".relative").count()
    elapsed.get_by_label("Use the component’s drift trend").check()
    assert elapsed.locator(".relative").count() == 1
    comparison = elapsed.locator(".relative")
    check_display(comparison.inner_text(), "°", np.degrees(stress))
    check_display(comparison.inner_text(), "×", stress / hour.selected.angle_rad[0])
    assert "separate estimate" in elapsed.inner_text()
    elapsed.get_by_role("button", name="What does 1σ mean?").press("Enter")
    assert "maximum error" in page.get_by_role("dialog", name="Error spread across runs").inner_text()
    page.keyboard.press("Escape")
    duration = elapsed.get_by_role("combobox", name="Time since startup")
    assert duration.locator("option").count() == 10
    assert duration.input_value() == "3600"
    duration.select_option(label="10 seconds")
    assert duration.input_value() == "10"
    check_display(estimate.inner_text(), "°", np.degrees(guide.project(10).selected.angle_rad[0]))
    elapsed.get_by_label("Time since startup").select_option("86400")
    check_display(estimate.inner_text(), "°", np.degrees(guide.project(86400).selected.angle_rad[0]))
    assert original == host.evaluate(domain)
    page.get_by_text("Allan chart options", exact=True).click()
    assert page.locator(".principal .allanOptions details").count() == 0
    overlay = page.locator(".allanOptions").get_by_label("Add bias random walk")
    overlay.check()
    assert host.evaluate("e=>echarts.getInstanceByDom(e).getOption().series.find(s=>s.name.includes('2 h crossover')).data.at(-1)[0]") == 86400
    overlay.uncheck()
    page.get_by_text("Allan chart options", exact=True).click()
    elapsed.get_by_text("Projection values by duration").click()
    with page.expect_download() as exported:
        export_file(page, "Download projections JSON")
    ####
    projection = json.loads(exported.value.path().read_bytes())
    assert projection["profiles"][0]["source_recovery"] == pair["sources"]
    assert projection["profiles"][0]["evidence"]["source_device"] == "bmi085"
    assert not projection["profiles"][0]["allan"]
    assert len(projection["readings"]) == 30
    main, *alternatives = [r for r in projection["readings"] if r["elapsed_s"] == 3600]
    walk, sensitivity = sorted(alternatives, key=lambda r: r["role"] != "Sensitivity only · walk_stress")
    assert main["physical_run_limit_s"] is main["source_record_lengths_s"] is None
    assert main["role"] == "Selected profile" and main["unit_si"] == "rad"
    assert main["sigma"] == np.rad2deg(main["sigma_si"])
    assert "2 h crossover" in walk["basis"] and walk["physical_run_limit_s"] is None
    assert "Sensitivity only" in sensitivity["role"]
    np.testing.assert_allclose(sensitivity["sigma"], np.degrees(stress), rtol=1e-12)
    assert hour.extended
    np.testing.assert_allclose(walk["sigma_si"], hour.extended.angle_rad[0], rtol=1e-12)
    with page.expect_download() as exported:
        export_file(page, "Download projections CSV")
    ####
    csv_rows = list(csv.DictReader(StringIO(exported.value.path().read_text())))
    assert len(csv_rows) == 30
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
    duration.select_option("3600")
    page.goto(root + "bmi085?model")
    assert "Unreported" in page.locator(".conclusion").inner_text() and "3 h" not in page.locator(".conclusion").inner_text()
    page.get_by_label("Sensor", exact=True).select_option("Accelerometer")
    assert "3 h · separate study" in page.locator(".conclusion").inner_text()
    assert "100 Hz" in coverage.inner_text() and "200 Hz" in coverage.inner_text()
    assert page.locator(".timeCoverage dt").count() == 4
    page.locator(".principal").get_by_text("◆ Separate study", exact=True).wait_for()
    partial = page.locator("a", has_text="Partial archive · incomplete PDF").first
    assert "20261028141756if_/" in (partial.get_attribute("href") or "")
    page.goto(root + "hg1700ag58?model")
    assert "ordering suffix" in coverage.inner_text()
    assert "No matched curve" in page.locator(".conclusion").inner_text()
    field = coverage.locator(".fieldCheck")
    field.locator("summary").press("Enter")
    page.get_by_label("Axis", exact=True).select_option("Z")
    checks = cross_checks(catalog)["hg1700ag58"]
    check_display(field.inner_text(), "×", checks["studies"]["Hou"]["gyro"]["Z"]["configured"]["last_ratio"])
    check_display(field.inner_text(), " s", checks["lag"]["gyro"]["reported_correlation_s"])
    assert (field.locator("a",has_text="Nassar").get_attribute("href") or "").endswith("pdf#page=51")
    assert "Reading (°/s)" in field.inner_text() and "averaging windows" in field.inner_text()
    sort = field.get_by_role("button", name="Sort by Reading")
    sort.press("Enter")
    assert "Hou" in field.locator("tbody tr").first.inner_text()
    sort.press("Space")
    assert "Yi" in field.locator("tbody tr").first.inner_text()
    assert sort.evaluate("btn=>btn===document.activeElement")
    assert field.locator(".scroll").evaluate("x=>x.scrollWidth<=x.clientWidth")
    gyro_url = field.locator("a",has_text="Hou").get_attribute("href")
    elapsed.get_by_text("Compare alternative assumptions").click()
    assert elapsed.get_by_role("checkbox").count() == 2
    page.get_by_label("Sensor", exact=True).select_option("Accelerometer")
    check_display(field.inner_text(), "×", checks["studies"]["Yi"]["accel"]["Z"]["lag_trial"]["last_ratio"])
    check_display(field.inner_text(), " s", checks["lag"]["accel"]["reported_correlation_s"])
    assert "Reading (m/s²)" in field.inner_text()
    assert field.locator("a",has_text="Hou").get_attribute("href") != gyro_url
    assert "reuses" in field.inner_text()
    page.get_by_label("Axis", exact=True).select_option("X")
    assert "Nassar" not in field.inner_text()
    assert elapsed.get_by_role("checkbox").count() == 3
    elapsed.get_by_label("HG1700 acceleration walk · Yi").check()
    page.goto(root + "sbg_pulse_80?model")
    assert not coverage.locator(".fieldCheck").count()
    page.get_by_label("Sensor", exact=True).select_option("Gyroscope")
    page.get_by_label("Axis",exact=True).select_option("X")
    pulse = model_guide("sbg_pulse_80")
    summary = page.locator(".agreementSummary").inner_text()
    selected_ratio = pulse.agreement("gyro")["X"].observed_over_model
    growth_ratio = pulse.agreement("gyro", extended=True)["X"].observed_over_model
    assert selected_ratio is not None and growth_ratio is not None
    np.testing.assert_allclose(displayed_values(summary, "×"), [selected_ratio, growth_ratio], rtol=5e-4, atol=0)
    coverage.locator(":scope > details > summary").click()
    steps.get_by_text("Source and conversion", exact=False).click()
    assert "Table 4, row 7" in origin.inner_text()
    assert "Growth sensitivity · τ" in coverage.text_content()
    assert "No consecutive matches" in coverage.text_content()
    steps.get_by_text("Compare assumptions").click()
    assert page.locator("#model .assumptions").evaluate("e => e.contains(document.activeElement)")
    page.get_by_text("Model revision and research notes", exact=True).click()
    with page.expect_download() as exported_flow:
        export_file(page, "Download model evidence")
    ####
    flow = json.loads(exported_flow.value.path().read_text())
    assert flow == json.loads(json.dumps(checked.describe("sbg_pulse_80")))
    page.goto(root + "ideal?model")
    coverage.locator(":scope > details > summary").click()
    assert "No physical source" in steps.inner_text()
    assert estimate.inner_text() == "0°"
    assert "Not applicable" in page.locator(".conclusion").inner_text()
    assert not page.locator("#model .intervalReview").count()
    page.locator(".principal").get_by_text("Zero has no position", exact=False).wait_for()
    assert not elapsed.get_by_role("checkbox").count()
    assert not exports_for(page).get_by_role("button", name="Download model pair").count()
    page.keyboard.press("Escape")
    page.goto(root + "ICM-42688-P?model&variance=1&stress=1&section=characterization")
    caption = page.locator("#characterization .chartCaption")
    caption.get_by_role("link", name="Why the drift curves separate").click()
    page.wait_for_url("**/methodology/drift-test")
    page.locator("#characterization-guide a[href$='/drift-without-recovery']").click()
    assert page.locator("#drift-without-recovery + p math[display=block]").count() == 2
    page.locator("#characterization-guide a[href$='/a-gyroscope-example-at-1-khz']").click()
    assert page.locator("#a-gyroscope-example-at-1-khz + p + .scroll tbody tr").count() == 4
    page.locator("#characterization-guide").get_by_text("Try the ICM-42688-P stress test", exact=False).click()
    assert page.locator("#characterization [data-option=variance]").is_checked()
    assert page.locator("#characterization [data-option=stress]").is_checked()
    caption.get_by_role("link", name="How the stress dots are calculated").click()
    page.wait_for_url("**/methodology/stress-check")
    page.goto(path.resolve().as_uri() + "#/methodology/evidence")
    page.get_by_text("Source archive and open requests", exact=True).click()
    for label, pending in (("Archive register CSV", False), ("Sources awaiting archiving CSV", True)):
        with page.expect_download() as report:
            page.get_by_role("button", name=label).click()
        ####
        assert report.value.path().read_bytes() == register.csv(pending=pending)
    ####
####


def check(path: Path, channel: str | None) -> None:
    sync_playwright = import_module("playwright.sync_api").sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel)
        page = browser.new_page(offline=True, viewport={"width": 1360, "height": 940})
        page.set_default_timeout(5000)
        page.set_default_navigation_timeout(60000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(path.resolve().as_uri())
        page.wait_for_selector(".hero")
        devices = list(catalog.devices())
        hardware = [d for d in devices if d not in catalog.debug_devices()]
        recommended = {d.name for d in hardware if recommendation(d.name)}
        assert {"ADIS16470", "ADIS16475-1"} <= recommended
        assert page.locator(".hero .stats b").all_text_contents() == [
            str(len(hardware)),
            str(len({d.identity.family for d in hardware})),
            str(sum(len(d.profiles) for d in hardware) + len(recommended)),
        ]
        page.wait_for_selector(".hero svg")
        assert page.evaluate("echarts.version") == "6.0.0"
        read = "e=>echarts.getInstanceByDom(e).getOption()"
        hero = page.locator(".hero .previewChart")
        ranges = page.locator("figure:has(.rangeSort)")
        assert ranges.count() == 2
        for button in page.locator(".rangeSort button").all():
            for descending in (False, True):
                button.press("Enter")
                assert button.get_attribute("data-direction") == ("descending" if descending else "ascending")
                assert ranges.first.locator(".rangeRow a").all_text_contents() == ranges.last.locator(".rangeRow a").all_text_contents()
                endpoints = button.evaluate("""b => [...b.closest('figure').querySelectorAll('.rangeRow:not(:has(.ticks))')]
                    .map(row => Number(row.lastChild.innerText.split(' – ').at(b.textContent==='Min'?0:-1)))""")
                assert endpoints == sorted(endpoints, reverse=descending)
            ####
        ####
        featured_ids = ["ADIS16470", "ADIS16475-1", "ADIS16477-3"]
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
                reading = figure_review(catalog[name].offerings[0])[axis.split()[0].lower()]
                trace = reading["traces"][label]
                assert page.locator(f'.hero .previewActions a[href="{reading["url"]}"]').count() == 1
                data = [point for point in line["data"] if point is not None]
                assert len(line["data"]) == len(data) and not trace["gap_indices"]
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
        assert "#/compare/" + "/".join(name + "~" + FIT for name in featured_ids) in page.url
        assert "view=Accel" in page.url
        page.go_back()
        page.wait_for_selector(".hero svg")
        assert selector.input_value() == "Accelerometer"
        selector.select_option("Gyroscope")
        # Start the default comparison workflow without the previous selection.
        page.reload()
        page.locator("nav").get_by_text("Directory").click()
        page.wait_for_selector("#query")
        links = page.locator(".list tbody td:first-child a").evaluate_all("items => items.map(a => a.hash)")
        assert len(set(links)) == len(links) == len(hardware)
        assert page.locator(".list").evaluate("e => e.scrollWidth <= e.parentElement.clientWidth")
        toggle = page.get_by_text("Time horizon evidence", exact=True)
        toggle.click()
        horizons = toggle.locator("..")
        horizons.locator("table").wait_for()
        assert horizons.locator("tbody tr").count() == len(catalog.offerings()) + len(recommended)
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
        page.get_by_text("Hardware columns", exact=True).click()
        page.get_by_label("Accel range", exact=True).check()
        page.get_by_label("Gyro range", exact=True).check()
        for column in [6, 7, 1, 2, 3, 4]:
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
            assert headers.nth(4).get_attribute("aria-sort") == "descending"
            assert expected in page.locator(".list tbody td:first-child a").all_text_contents()
        ####
        page.locator(".list tbody td:first-child a").first.click()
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
        assert page.get_by_label("Axis", exact=True).input_value() == "X"
        host.wait_for()
        summary = page.locator("#model .modelCoverage")
        assert "axis unspecified" in page.locator(".conclusion").inner_text()
        assert "5 h · separate study" in page.locator(".conclusion").inner_text()
        assert "Not established" in page.locator(".conclusion").inner_text()
        assert "Bias random walk" in summary.inner_text()
        assert "Independent gyro recordings disagree" in page.locator(".pathComparison").inner_text()
        page.get_by_label("Profile", exact=True).select_option("Specification-based")
        page.wait_for_url("**/ADIS16470/nominal?model")
        host.wait_for()
        assert "Gauss–Markov drift" in summary.inner_text()
        assert "Finite-band flicker" in summary.inner_text()
        fit = page.locator(".accumulation").get_by_label("Experimental fit", exact=True)
        page.get_by_text("Compare alternative assumptions").click()
        fit.check()
        assert "failed the independent recording check" in page.locator(".accumulation .relative").inner_text()
        fit.uncheck()
        assert all("simulation" not in line["name"].lower() for line in host.evaluate(read)["series"])
        endpoint = figure_review(catalog["ADIS16470"].offerings[0])["gyro"]["traces"]["unspecified"]["tau_s"][-1]
        assert 3590 < endpoint < 3610
        assert max(line["data"][-1][0] for line in host.evaluate(read)["series"]) == endpoint
        page.get_by_text("Allan chart options", exact=True).click()
        page.get_by_label("Show projections beyond source figures").check()
        page.wait_for_selector(".principal svg")
        assert max(line["data"][-1][0] for line in host.evaluate(read)["series"]) == 86400
        page.get_by_label("Show projections beyond source figures").uncheck()
        page.get_by_text("Allan chart options", exact=True).click()
        page.wait_for_selector(".principal svg")
        assert page.locator(".deviceArticle h2:visible").all_text_contents() == [
            "Hardware specifications", "Error model", "Characterization", "Error accumulation",
            "Validation and limitations", "References",
        ]
        assert page.locator(".assumptions .axisNote").is_visible()
        assert page.locator("#parameters table").is_visible()
        report_panel = page.locator("#model .horizon")
        if has_long_fit(page):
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
                export_file(page, "Download horizon results")
            ####
            report = json.loads(projection.value.path().read_text())
            assert report["native"]["duration_s"] == 7200
            assert report["windows"]["gyro"][-1]["record_s"] == 16 * 86400
            assert report["long_fit"]["scores"]["gyro"]["windows"][-1]["requested_s"] == 86400
            with page.expect_download() as alternative:
                export_file(page, "Download experimental long-duration profile")
            ####
            profile = load_profile_document_stream(StringIO(alternative.value.path().read_text()))
            assert not profile.metadata.active
            assert np.all(np.asarray(profile.config.gyroscope.bias_random_walk_density) > 0)
            report_panel.locator("summary").first.click()
        ####
        page.get_by_text("Allan chart options", exact=True).click()
        page.get_by_label("Axis", exact=True).select_option("All axes")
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
            export_file(page, "Download source values")
        ####
        source_doc = json.loads(source_values.value.path().read_text())
        assert source_doc["profile"] == "band_density" and source_doc["cells"][0]["field"] == "gyro_density"
        assert source_doc["cells"][0]["printed"] == "0.008" and source_doc["cells"][0]["page"] == 3
        source_panel.click()
        with page.expect_download() as download:
            export_file(page, "Selected profile · JSON")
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
        host.wait_for()
        assert "Recommended" in page.get_by_label("Profile", exact=True).input_value()
        with page.expect_download() as selected:
            export_file(page, "Selected profile · JSON")
        ####
        fitted = load_profile_document_stream(StringIO(selected.value.path().read_text()), fmt="json")
        choice = recommendation("ADIS16475-1")
        assert choice and fitted.config == choice.profile.config
        page.goto(path.resolve().as_uri() + "#/device/ADIS16475-1/nominal?model")
        chart.scroll_into_view_if_needed()
        chart.get_by_text("Allan chart options", exact=True).click()
        chart.get_by_text("Toggle experimental fit").click()
        comparison = host.evaluate(read)["series"]
        assert any("Digitized figure" in line["name"] for line in comparison)
        assert any("Fit simulation median" in line["name"] for line in comparison)
        page.get_by_text("Manufacturer curves and experimental fits", exact=True).click()
        with page.expect_download() as candidate:
            export_file(page, "Export experimental profile JSON")
        ####
        study = load_profile_document_stream(StringIO(candidate.value.path().read_text()), fmt="json")
        assert study.config.gyroscope.bias_correlation_time and not study.metadata.active
        page.locator("nav").get_by_text("Compare").click()
        page.wait_for_selector(".compareTable")
        assert page.locator(".compareTable [aria-sort]").count() == 0
        assert "Matches source" in page.locator(".compareTable").inner_text()
        evidence = page.locator(".compareTable .evidence button").first
        evidence.click()
        assert page.locator(".classDialog a").first.get_attribute("href").startswith("https://")
        page.keyboard.press("Escape")
        assert evidence.evaluate("e => e === document.activeElement")
        page.get_by_text("Add device").click()
        search = page.get_by_label("Search comparison devices")
        search.fill("ADIS16470AMLZ")
        search.press("Enter")
        page.wait_for_function("document.querySelectorAll('.choose').length === 3")
        assert "ADIS16470~nominal" in page.url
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
        comparison_grid = page.locator(".characterization")
        assert comparison_grid.locator('th[scope="row"]:visible').count() == 4
        assert comparison_grid.evaluate("e => e === e.closest('table').tBodies[0]")
        comparison_grid.get_by_text("Show all error mechanisms").press("Space")
        assert comparison_grid.locator('th[scope="row"]:visible').count() == 15
        comparison_grid.locator(".classValue").first.press("Enter")
        dialog = page.get_by_role("dialog", name="White noise")
        assert "Gyroscope" in dialog.inner_text() and "Accelerometer" in dialog.inner_text()
        dialog.get_by_text("Close").click()
        comparison_grid.get_by_text("Show fewer mechanisms").click()
        assert page.locator(".comparisonArticle h2:visible").all_text_contents() == [
            "Model characterization", "Hardware specifications", "Configured error model",
            "Characterization", "Error accumulation", "Spectra and time series",
            "Validation and limitations", "References",
        ]
        assert page.locator("#validation .intervals tbody tr").count() == 2
        spreads = page.locator(".accumulation .sigma").all_inner_texts()
        for device_id, text in zip(("ADIS16470", "ADIS16475-1"), spreads, strict=True):
            forecast = model_guide(device_id).project(3600)
            check_display(text, "°", np.degrees(forecast.selected.angle_rad[0]))
        ####
        base = model_guide("ADIS16470").selected
        dt = base.sample_period_s
        window = native_moments(base.config.gyroscope, dt, round(3600 / dt))
        share = 100 * window.variance["startup"][1, 0] / window.integral_sigma[0] ** 2
        dominant = page.locator(".accumulation .dominance").first.inner_text()
        assert "startup" in dominant.lower()
        # The display caps near-unity percentages to avoid rounding them up to 100%.
        check_display(dominant, "%", min(share, 99.9))
        page.locator(".extraInputs").click()
        assert page.get_by_text("Specified gyro density", exact=True).is_visible()
        page.locator(".extraInputs").click()
        page.locator(".compareTable .footnote").first.press("Enter")
        page.locator("#ref-1:focus").wait_for()
        page.locator('.contents a[href$="section=accumulation"]').press("Enter")
        page.locator("#accumulation:focus").wait_for()
        with page.expect_download() as comparison_package:
            export_file(page, "Selected comparison")
        ####
        with ZipFile(comparison_package.value.path()) as archive:
            assert archive.testzip() is None
            assert len(json.loads(archive.read("comparison-variants.json"))) == 2
            assert len(json.loads(archive.read("comparison-plots.json"))) == 2
            assert "accumulated-gyro-x.csv" in archive.namelist()
        ####
        chart.scroll_into_view_if_needed()
        assert host.evaluate(read)["yAxis"][0]["name"] == "Angular rate (°/s)"
        assert chart.locator(".legend").first.locator("button").all_text_contents() == [
            "━ ADIS16470", "━ ADIS16475-1"
        ]
        fits = page.get_by_label("Compare experimental 25 °C figure fits")
        chart.get_by_text("Allan chart options", exact=True).click()
        fits.check()
        chart.scroll_into_view_if_needed()
        host.wait_for()
        fitted = [s for s in host.evaluate(read)["series"] if "25 °C figure fit" in s["name"]]
        assert sorted(s["data"][-1][0] for s in fitted) == [3600, 7200]
        assert "Independent gyro recordings disagree" in page.locator(".pathComparison").inner_text()
        fits.uncheck()
        chart.get_by_text("Allan chart options", exact=True).click()
        page.get_by_label("Sensor", exact=True).select_option("Accelerometer")
        density = page.locator('[data-title="Amplitude spectral density"]')
        assert density.is_visible()
        density.scroll_into_view_if_needed()
        density.get_by_text("Values and assumptions").click()
        help_window = density.get_by_role("button", name="Spectral window · Periodic Hann")
        help_window.press("Enter")
        window_help = page.get_by_role("dialog", name="Spectral window")
        assert "Rectangular" in window_help.inner_text() and "Hamming" in window_help.inner_text()
        page.keyboard.press("Escape")
        window_help.wait_for(state="detached")
        assert help_window.evaluate("e => e === document.activeElement")
        density.get_by_text("Values and assumptions").click()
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
        page.get_by_text("Allan chart options", exact=True).click()
        page.get_by_label("Allan variance", exact=True).check()
        chart.scroll_into_view_if_needed()
        assert host.evaluate(read)["yAxis"][0]["name"] == "Acceleration variance ((m/s²)²)"
        elapsed = page.locator("#accumulation")
        elapsed.get_by_label("Time since startup").select_option("86400")
        values = elapsed.locator(".sigma").all_inner_texts()
        assert "elapsed=86400" in page.url and "variance=1" in page.url
        # Offline browsers can deny clipboard access. The fallback URL must work on reload.
        page.evaluate("Object.defineProperty(navigator, 'clipboard', {value: undefined})")
        elapsed.get_by_role("button", name="Copy link").click()
        link = elapsed.get_by_label("Figure link").input_value()
        assert "section=accumulation" in link and "elapsed=86400" in link
        page.goto(link)
        page.reload()
        page.wait_for_selector("#accumulation:focus")
        page.wait_for_selector("#allan svg")
        assert elapsed.evaluate("el => Math.abs(el.getBoundingClientRect().top) < 150")
        assert elapsed.get_by_label("Time since startup").input_value() == "86400"
        assert elapsed.locator(".sigma").all_inner_texts() == values
        assert page.get_by_label("Allan variance", exact=True).is_checked()
        assert page.get_by_label("Sensor", exact=True).input_value() == "Accelerometer"
        page.goto(path.resolve().as_uri() + "#/catalog/TDK%20InvenSense/icm42688p")
        page.wait_for_url("**/device/ICM-42688-P")
        assert "X 65 · Y 65 · Z 70" in page.locator("#model").inner_text()
        assert "Gauss–Markov drift (5 min)" in summary.inner_text()
        page.locator("#model select").first.select_option("Band density")
        page.wait_for_url("**/band_density?model")
        assert "White noise only" in summary.inner_text()
        assert "Gauss–Markov drift" not in summary.inner_text()
        # The record length, published averaging times and physical run
        # qualification are separate, including when another study extends one axis.
        def review_at(name: str, label: str, *, use_accel: bool = False, run: bool = False) -> str:
            page.goto(path.resolve().as_uri() + "#/device/" + name + ("/nominal" if name in recommended else "") + "?model")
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
            page.get_by_text("Allan chart options", exact=True).click()
        ####
        day_axis.select_option("Z")
        day_result = page.locator("#model .caseReadings").inner_text()
        icm = model_guide("icm_20948")
        assert icm.gyro.figure and icm.extended
        stress_trace, _ = cases.alternative(icm.gyro.figure.axes["Z"], "gyro", "Z", icm.extended)
        day_check = stress_trace.at(86400)
        assert day_check.status == "overpredicts" and "Model high" in day_result
        for ratio in day_check.observed_over_model:
            check_display(day_result, "×", ratio)
        ####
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
        mid = profile_scope("livox_mid_360", "m3dgr_experimental")
        angular = next(row for row in mid.gyro.walk_crossings if row.axis == "X")
        linear = next(row for row in mid.accel.walk_crossings if row.axis == "X")
        assert angular.allan_s and angular.integral_s and linear.allan_s and linear.integral_s
        assert "angle" in walk.inner_text()
        np.testing.assert_allclose(
            displayed_values(walk.inner_text(), " s"), [angular.allan_s, angular.integral_s], rtol=0, atol=0.0005
        )
        page.get_by_label("Sensor", exact=True).select_option("Accelerometer")
        assert "velocity" in walk.inner_text()
        np.testing.assert_allclose(
            displayed_values(walk.inner_text(), " s"), [linear.allan_s, linear.integral_s], rtol=0, atol=0.0005
        )
        page.get_by_label("Sensor", exact=True).select_option("Gyroscope")
        for name in ("icm_40609_d", "livox_mid_360/nominal"):
            review_at(name, "2 h", run=True)
            links = page.locator("#model .inputCitation a")
            archive = links.filter(has_text="Reviewed archive").get_attribute("href") or ""
            assert "ds-000330_icm-40609-d_v1.2.pdf#page=10" in archive
            assert not walk.count()
            if name.startswith("livox_"):
                check_display(page.locator("#model .scenario .walkTiming").text_content() or "", " s", angular.allan_s)
            ####
        ####
        sensitive = review_at("ADIS16500", "2 h", use_accel=True)
        assert "sensitive to the reading precision" in sensitive and "one-point shift" in sensitive
        page.get_by_label("Sensor", exact=True).select_option("Gyroscope")
        pulse_review = review_at("sbg_pulse_80", "2 h")
        assert "experimental fit passes" in pulse_review and "2-pixel shift" in pulse_review
        page.get_by_text("Compare alternative assumptions").click()
        fit.check()
        interval = horizon_evidence("sbg_pulse_80").alternative_intervals_s["gyro"][0]
        check_display(page.locator(".accumulation .relative").inner_text(), " s", interval[0])
        fit.uncheck()
        assert "selected white noise alone exceeds" in day
        selector = page.get_by_label("Axis", exact=True)
        if not selector.is_visible():
            page.get_by_text("Allan chart options", exact=True).click()
        ####
        selector.select_option("Y")
        limitations = page.locator("#model .averagingReview").inner_text()
        assert "plotted change is too steep" in limitations and "experimental fit passes" in limitations
        selector.select_option("X")
        assert "plotted change is too steep" not in page.locator("#model .averagingReview").inner_text()
        chart.scroll_into_view_if_needed()
        assert not any("Long-duration fit" in s["name"] for s in host.evaluate(read)["series"])
        chart.get_by_text("Allan chart options", exact=True).click()
        overlays = ("Long-duration fit", "Fit simulation · 512")
        if has_long_fit(page):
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
        published = page.locator(".valueEvidence:visible .evidence:has(.footnote) button").first
        published.scroll_into_view_if_needed()
        geometry = "e => Array.from(e.closest('tr').cells, c => [c.offsetWidth, c.offsetHeight])"
        before = published.evaluate(geometry)
        published.press("Enter")
        assert page.locator(".classDialog .footnote").first.is_visible()
        assert published.evaluate(geometry) == before
        page.keyboard.press("Escape")
        assert published.evaluate(geometry) == before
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
            export_file(page, "Download calibration points")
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
            export_file(page, "Download scenario profile")
        ####
        study = load_profile_document_stream(StringIO(exported.value.path().read_text()), fmt="json")
        family = model_guide("hg4930ca51").extended
        assert family and not study.metadata.active and study.config == family.config
        page.get_by_text("Allan chart options", exact=True).click()
        page.locator(".allanOptions [data-option=proxy]").check()
        chart.scroll_into_view_if_needed()
        host.wait_for()
        assert any("HG4930 family proxy" in line["name"] for line in host.evaluate(read)["series"])
        page.goto(path.resolve().as_uri() + "#/device/sbg_pulse_40?model")
        pulse40 = model_guide("sbg_pulse_40")
        panel40 = pulse40.gyro.figure
        assert panel40 and panel40.provisional and not pulse40.agreement("gyro")
        unnamed = panel40.axes["unspecified"]
        check_display(
            page.locator(".agreementSummary").inner_text(), "×", unnamed.observed_si[-1] / unnamed.predicted_si[-1]
        )
        assert "growth test" not in page.locator(".agreementSummary").inner_text()
        assert "one-year repeatability" in page.locator(".projectedValue").first.inner_text()
        grid = page.locator(".startupGrid")
        assert not grid.is_visible()
        page.get_by_text("Compare alternative assumptions").click()
        page.locator(".accumulation").get_by_label("Time since startup").select_option("3600")
        assert not grid.count()
        page.locator(".altOptions").get_by_label("Let bias keep drifting").check()
        initial = pulse40.project(3600)
        check_display(grid.locator(".sigma").inner_text(), "°", np.degrees(initial.selected.angle_rad[0]))
        known = grid.locator("tbody tr").filter(has_text="Known offset")
        corrected = pulse40.project(3600, gyro_startup_rad_s=0.)
        assert corrected.extended
        for cell, projection in zip(
            known.locator("td").all_text_contents(), (corrected.selected, corrected.extended), strict=True
        ):
            check_display(cell, "°", np.degrees(projection.angle_rad[0]))
        ####
        grid.get_by_role("button",name="Alternative").click()
        assert "Known offset" in grid.locator("tbody tr").first.inner_text()
        grid.get_by_role("button",name="Alternative").click()
        assert "As modeled" in grid.locator("tbody tr").first.inner_text()
        page.locator(".accumulation").get_by_label("Time since startup").select_option("86400")
        full_day = pulse40.project(86400, gyro_startup_rad_s=0.)
        assert full_day.extended
        for cell, projection in zip(
            known.locator("td").all_text_contents(), (full_day.selected, full_day.extended), strict=True
        ):
            check_display(cell, "°", np.degrees(projection.angle_rad[0]))
        ####
        page.locator(".accumulation").get_by_label("Time since startup").select_option("3600")
        page.goto(path.resolve().as_uri() + "#/device/hg9900?model")
        assert "sample intervals" not in page.locator(".projectedValue").first.inner_text()
        assert "Up to 24 h" in page.locator(".conclusion").inner_text()
        page.goto(path.resolve().as_uri() + "#/device/ADIS16470/random_walk?model&view=Accel+Y")
        page.locator(".siblingGuide").press("Enter")
        page.wait_for_url("**/ADIS16470/nominal?model&view=Accel+Y")
        page.get_by_text("Compare alternative assumptions").click()
        page.locator(".altOptions").get_by_label("Add bias random walk").check()
        grid.wait_for(state="visible")
        assert page.get_by_label("Axis", exact=True).input_value() == "Y"
        assert page.get_by_label("Sensor", exact=True).input_value() == "Accelerometer"
        page.get_by_label("Sensor", exact=True).select_option("Gyroscope")
        page.goto(path.resolve().as_uri() + "#/device/sbg_pulse_40_v2")
        prior = page.locator('.refs a[href*="20250316063854"]')
        assert "V1 hardware" in prior.inner_text()
        assert "Feb 2022" in (prior.get_attribute("title") or "")
        assert page.locator('.refs a[href*="20261225214045"]').count() == 1
        axis = page.get_by_label("Axis", exact=True)
        assert "same parameters" in page.locator(".axisNote").inner_text()
        assert axis.is_visible()
        axis.select_option(label="Y")
        chart.get_by_text("Allan chart options", exact=True).click()
        page.get_by_label("Compare Pulse figure fits").check()
        chart.scroll_into_view_if_needed()
        host.wait_for()
        curve, = [s for s in host.evaluate(read)["series"] if "Pulse figure comparison" in s["name"]]
        fit_v2 = library().sparse.pulse["sbg_pulse_40_v2"]
        assert fit_v2.document
        coordinates = np.asarray(curve["data"])
        expected_y = prediction(fit_v2.document, "gyro", "Y", tuple(coordinates[:, 0]))
        np.testing.assert_allclose(coordinates[:, 1], np.degrees(expected_y), rtol=1e-10, atol=0)
        np.testing.assert_allclose(coordinates[[0, -1], 0], fit_v2.interval("gyro", "Y"))
        assert "poorly predict" in page.locator(".pathComparison").inner_text()
        page.goto(path.resolve().as_uri() + "#/device/hg1700ag58?model&view=Accel+X")
        page.get_by_text("Family readings · tested grade unknown", exact=True).click()
        assert "HG1700 acceleration walk · Yi" in page.locator(".pathComparison").inner_text()
        page.get_by_text("Allan chart options", exact=True).click()
        menu = page.locator(".allanOptions")
        assert menu.locator("[data-option=walk]").is_hidden()
        assert menu.locator("[data-option=growth]").is_visible()
        assert menu.locator("[data-option=stress]").is_visible()
        page.get_by_label("Sensor", exact=True).select_option("Gyroscope")
        assert menu.locator("[data-option=walk]").is_visible()
        assert menu.locator("[data-option=growth]").is_hidden()
        assert menu.locator("[data-option=stress]").is_hidden()
        assert not page.get_by_label("Compare Pulse figure fits").count()
        page.goto(path.resolve().as_uri() + "#/device/ADIS16505-1/nominal")
        assert axis.is_visible()
        assert "angular random walk" in page.locator(".axisNote").inner_text()
        reproduction = page.get_by_text("Longer runs · Figure reproduction", exact=True)
        reproduction.click()
        page.get_by_text("Allan chart options", exact=True).click()
        page.locator(".allanOptions [data-option=proxy]").check()
        page.locator("#model .principal").get_by_text("retrospective fit failed forward prediction", exact=False).wait_for()
        assert "Experimental fit screen" not in page.locator("#model .principal").inner_text()
        page.goto(path.resolve().as_uri() + "#/device/ADIS16477-2/nominal?model")
        bounded = page.get_by_text("Longer runs · Bounded figure fit", exact=True)
        bounded.click()
        page.get_by_text("Allan chart options", exact=True).click()
        page.locator(".allanOptions [data-option=proxy]").check()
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
            export_file(page, "Download scenario profile · Figure trend stress test")
        ####
        study = load_profile_document_stream(StringIO(exported.value.path().read_text()), fmt="json")
        assert "stress_only" in study.metadata.tags and not study.metadata.active
        page.locator(".allanOptions").get_by_label("Continue the published trend").check()
        chart.get_by_text("stress test is hypothetical", exact=False).wait_for()
        chart.scroll_into_view_if_needed()
        rows = host.evaluate(read)["series"]
        stress = next(line for line in rows if "Figure trend stress test" in line["name"])
        times = [point[0] for point in stress["data"] if point]
        assert min(times) >= 0.1 and 7200 < max(times) < 20000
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
        # Six accepted fits plus one specification model have distinct gyro X predictions.
        assert page.locator(".previewLegend button").count() == 7
        family_host = page.locator(".previewChart")
        assert len(family_host.evaluate(read)["series"]) == 7
        page.locator(".previewActions summary").click()
        page.get_by_label("Show simulated checks").check()
        page.locator(".previewActions summary").click()
        series = family_host.evaluate(read)["series"]
        assert len(series) == 7 + 2 * 7
        assert {"0.01", "0.1", "1", "10", "100", "1000", "10⁴"}.issubset(
            family_host.locator("svg text").all_text_contents()
        )
        assert sum(t["lineStyle"].get("type") == "dashed" for t in series) == 7
        toggle = page.locator(".previewLegend button").first
        toggle.click()
        assert len(family_host.evaluate(read)["series"]) == 18
        toggle.click()
        assert len(family_host.evaluate(read)["series"]) == 21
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
        evidence = page.locator(".researchTable").first
        assert evidence.locator("thead th").last.evaluate("th => th.clientWidth >= 150")
        reference = evidence.locator("a.footnote").first
        reference.press("Enter")
        assert page.locator(".studySource:focus").count() == 1
        assert page.locator(".studySource:focus a").first.get_attribute("href").startswith("https://")
        with page.expect_download() as research_file:
            export_file(page, "Export research evidence")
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
        selected = model_guide("hg5700ba01").selected
        rate_axis, dt = selected.config.gyroscope, selected.sample_period_s
        block = native_moments(rate_axis, dt, round(86400 / dt))
        stationary = np.sqrt(block.variance["drift"][1][0])
        frozen = np.broadcast_to(rate_axis.bias_std, 3)[0] * block.tau_s
        check_display(review.inner_text(), "×", frozen / stationary)
        timing = review.locator(".timingStudy")
        assert "Allan deviation at 24 h (°/s)" in timing.inner_text()
        assert "Angle SD after 24 h (°)" in timing.inner_text()
        check_timing(timing, "hg5700ba01", 86400)
        assert "300 s" in timing.locator("tbody tr").first.inner_text()
        sort_timing = timing.get_by_role("button", name="Bias timing")
        sort_timing.click()
        sort_timing.click()
        assert timing.locator("tbody tr").first.inner_text().startswith("12 h test")
        page.set_viewport_size({"width": 320, "height": 844})
        assert timing.locator(".scroll").evaluate("el=>el.scrollWidth<=el.clientWidth")
        page.set_viewport_size({"width": 1360, "height": 940})
        review.get_by_role("button", name="2 h", exact=True).click()
        check_timing(timing, "hg5700ba01", 7200)
        review.get_by_role("button", name="1 s", exact=True).click()
        assert "Check startup calibration" in review.inner_text()
        assert "Allan deviation at 1 s" in timing.inner_text()
        review.locator("summary").click()
        page.get_by_role("heading",name="HG5700BA01",exact=True).wait_for()
        page.get_by_text("Allan chart options", exact=True).wait_for()
        chart.scroll_into_view_if_needed()
        page.get_by_text("Analytical prediction", exact=False).first.wait_for()
        assert len(host.evaluate(read)["series"]) == 1
        chart.get_by_text("Allan chart options", exact=True).click()
        chart.get_by_role("button").filter(has_text="Native-rate simulation").click()
        chart.get_by_role("button").filter(has_text="Simulation median ·").first.click()
        curves = host.evaluate(read)["series"]
        assert curves[1]["data"][-1][0] == 86400
        assert curves[0]["data"][-1][0] < 1
        assert curves[2]["type"] == "scatter"
        assert curves[2]["data"][-1][0] >= 23 * 3600
        page.get_by_label("Allan variance", exact=True).check()
        page.wait_for_selector('.principal[data-title="Allan variance"] svg')
        # Changing the ordinate preserves the native, analytical and median traces.
        variance = host.evaluate(read)["series"]
        assert [v["name"] for v in variance] == [v["name"] for v in curves]
        np.testing.assert_allclose(variance[1]["data"][-1][1], curves[1]["data"][-1][1]**2)
        assert chart.locator(".allanOptions").evaluate("el => el.open")
        chart.get_by_text("Simulation P10–P90",exact=False).first.click()
        assert len(host.evaluate(read)["series"]) == 4
        assert host.evaluate(read)["series"][-1]["type"] == "custom"
        explain = chart.get_by_role("button", name="Explain the median and P10–P90")
        explain.press("Enter")
        help_panel = page.get_by_role("dialog", name="Simulation results")
        assert "11th result" in help_panel.inner_text()
        assert "Gyroscope X" in help_panel.inner_text() and "(°/s)²" in help_panel.inner_text()
        page.keyboard.press("Escape")
        help_panel.wait_for(state="detached")
        assert explain.evaluate("el => el === document.activeElement")
        assert len(host.evaluate(read)["series"]) == 4
        chart.get_by_text("Toggle all contributions").click()
        assert len(host.evaluate(read)["series"]) > 4
        chart.get_by_text("Toggle all contributions").click()
        chart.get_by_text("Simulation P10–P90",exact=False).first.click()
        chart.get_by_role("button").filter(has_text="Simulation median ·").first.click()
        chart.get_by_role("button").filter(has_text="Analytical prediction").first.click()
        assert len(host.evaluate(read)["series"]) == 1
        page.wait_for_selector('.principal svg')
        assert all(c["data"][-1][0]<1 for c in host.evaluate(read)["series"])
        assert "one simulated recording" in chart.locator(".readingKey").inner_text()
        assert "dashed prediction" not in chart.locator(".readingKey").inner_text()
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
        check_curve_choices(page, path)
        check_projections(page, path)
        page.goto(path.resolve().as_uri() + "#/perception")
        page.get_by_role("heading", name="Integrated perception sensors").wait_for()
        page.locator(".previewChart svg").first.wait_for()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        assert "Hesai QT128" in page.locator("main").inner_text()
        page.locator(".contents summary").press("Enter")
        page.locator(".contents").get_by_text("LiDAR assemblies").press("Enter")
        page.locator("#assemblies:focus").wait_for()
        page.locator(".gyroMinima").get_by_text("Livox Avia", exact=True).click()
        page.wait_for_url("**/livox_avia/m3dgr_experimental")
        page.get_by_text("IMU component · Bosch BMI088 →", exact=True).wait_for()
        assert "independent" in page.locator("main").inner_text().lower()
        for device in ("livox_avia", "livox_mid_360"):
            page.goto(path.resolve().as_uri() + "#/device/" + device)
            page.locator("#model .principal").scroll_into_view_if_needed()
            summary.filter(has_text="M3DGR assembly fit").wait_for()
            selector = page.locator("#model select").first
            assert "M3DGR" in selector.input_value()
            profile_sources = page.locator(".activeProfile .footnote")
            assert profile_sources.count() == 1
            profile_sources.first.press("Enter")
            assert page.locator(".refs article:focus a[href*='calibration.md']").count()
            selector.select_option("Component proxy")
            page.wait_for_url("**/" + device + "/nominal?model")
            page.locator("#model .principal").scroll_into_view_if_needed()
            summary.filter(has_text="Component proxy").wait_for()
            assert selector.input_value() == "Component proxy"
            assert profile_sources.count() == 2
            assert "calibration.md" not in page.locator(".profileCode pre").first.text_content()
        ####
        page.goto(path.resolve().as_uri() + "#/device/xsens_mti_630")
        page.get_by_text("Xsens · three-hour stationary study", exact=True).click()
        page.locator("details[open] .chartHost svg").nth(1).wait_for()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        page.goto(path.resolve().as_uri() + "#/directory?references=1")
        assert page.locator(".columnOptions").is_hidden()
        page.get_by_text("Select for comparison", exact=True).click()
        page.get_by_label("Compare Ideal noiseless IMU", exact=True).check()
        page.get_by_label("Compare Human vestibular model", exact=True).check()
        page.get_by_text("Compare 2 devices →", exact=True).click()
        page.wait_for_selector(".compareTable")
        assert "ideal~nominal" in page.url and "human~nominal" in page.url
        assert page.locator(".compareScroll").evaluate("el => el.scrollWidth <= el.clientWidth")
        page.goto(path.resolve().as_uri() + "#/directory?q=Livox")
        page.locator(".list tbody tr").first.wait_for()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        assert page.locator(".list").evaluate("e => e.scrollWidth <= e.parentElement.clientWidth")
        page.get_by_text("Filter by model, evidence or noise").click()
        page.get_by_label("All characterization").select_option("Experimental study")
        assert page.locator(".list tbody td:first-child a").all_inner_texts() == ["Livox Avia", "Livox MID-360"]
        page.get_by_role("spinbutton", name="Max ARW").fill("10")
        assert page.locator(".list tbody td:first-child a").all_inner_texts() == ["Livox MID-360"]
        page.get_by_role("spinbutton", name="Max ARW").fill("")
        page.get_by_text("Select for comparison", exact=True).click()
        page.get_by_label("Compare Livox Avia", exact=True).check()
        page.get_by_label("Compare Livox MID-360", exact=True).check()
        page.fill("#query", "Ouster")
        page.get_by_text("Compare 2 devices →", exact=True).click()
        page.wait_for_selector(".compareTable")
        assert page.url.count("~m3dgr_experimental") == 2
        assert all("M3DGR" in v for v in page.locator(".compareTable select").evaluate_all("es => es.map(e=>e.value)"))
        for picker in page.locator(".compareTable .profilePicker").all():
            assert picker.locator("span").inner_text() == picker.locator("select").input_value()
            assert picker.evaluate("el => el.scrollWidth <= el.clientWidth")
        ####
        page.goto(path.resolve().as_uri() + "#/catalog/TDK%20InvenSense")
        page.locator(".makerArticle #specifications").wait_for()
        assert page.locator(".makerArticle .list tbody tr").count() == 4
        profile = page.locator(".makerArticle .list tbody tr").filter(has_text="ICM-20948")
        profile.get_by_role("link", name="1 profile").press("Enter")
        page.locator("#error-model:focus").wait_for()
        assert page.locator(".profileCode").is_visible()
        assert page.locator(".researchTable .convertedValue").count()
        for width in (390, 768, 1360):
            page.set_viewport_size({"width": width, "height": 844})
            assert page.locator(".researchTable td").evaluate_all(
                "cells => cells.every(td => td.scrollWidth <= td.clientWidth + 1)"
            )
        ####
        page.set_viewport_size({"width": 390, "height": 844})
        page.go_back()
        page.locator(".makerArticle #specifications").wait_for()
        assert page.locator(".makerArticle #evidence summary:empty").count() == 0
        page.get_by_text("Hardware columns", exact=True).click()
        page.get_by_label("Gyro range", exact=True).check()
        assert "±15.625" in page.locator(".makerArticle .list").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        mobile_compare = (
            "#/compare/ADIS16470~nominal/ADIS16475-1~nominal/"
            "ADIS16470~band_density/ADIS16475-1~band_density?section=inputs"
        )
        page.goto(path.resolve().as_uri() + mobile_compare)
        page.locator("#inputs:focus").wait_for()
        assert page.locator(".choose").count() == 4
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        assert page.locator(".compareScroll").evaluate("e => e.scrollWidth > e.clientWidth")
        page.locator(".contents summary").press("Enter")
        page.locator('.contents a[href$="section=validation"]').press("Enter")
        page.locator("#validation:focus").wait_for()
        assert not page.locator(".contents").evaluate("e => e.open")
        page.goto(path.resolve().as_uri() + "#/catalog/Ouster/ouster_os")
        family = page.locator(".familyArticle")
        assert "100 Hz" in family.locator(".sharedSpecs").inner_text()
        assert "Published" in family.locator(".sharedSpecs").inner_text()
        assert "Proxy" not in family.locator(".sharedSpecs").inner_text()
        assert "Component proxy" in family.locator(".variants").inner_text()
        assert "Accel range" not in family.locator(".variants").inner_text()
        assert family.locator(".variants tbody tr").count() == 4
        assert family.locator(".refs").is_visible()
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        family.locator(".variants .footnote").first.press("Enter")
        page.locator(".refs article:focus").wait_for()
        page.locator(".contents summary").press("Enter")
        page.locator(".contents").get_by_text("Characterization").press("Enter")
        page.locator("#characterization:focus").wait_for()
        with page.expect_download() as family_bundle:
            export_file(page, "Family comparison")
        ####
        with ZipFile(family_bundle.value.path()) as archive:
            assert archive.testzip() is None
            assert len(json.loads(archive.read("ouster_os-variants.json"))) == 4
            noise = list(csv.DictReader(StringIO(archive.read("ouster_os-noise.csv").decode())))
            assert len(noise) == 24 and all(float(row["rate_hz"]) == 100 for row in noise)
        ####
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
            page.get_by_text("Allan coefficients", exact=True).click()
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
                export_file(page, "Export family research")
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
                left, right = payload["coordinate_review"]["printed_interval"]
                # At fixed printed coordinates a pure walk sets the largest possible growth ratio.
                assert any(
                    np.isclose(value, np.sqrt(right / left), rtol=0, atol=0.005)
                    for value in displayed_values(research_panel.inner_text(), "×")
                )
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
            export_file(page, "Export calibration checks")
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
                export_file(page, "Export characterization data")
            ####
            data = json.loads(traces_download.value.path().read_text())
            assert bool(data["runs"]) == device_id.startswith("hg")
            if device_id == "hg1930ca50":
                assert "Observed / predicted Allan deviation" in panel.inner_text()
                check_family_ratios(panel, data["family_review"]["comparisons"][device_id + "/nominal"])
                assert data["family_review"]["tested_suffix"] is None
            ####
            assert data["records"][0]["device"] in device_id
            if not device_id.startswith("hg"):
                for trial in data["study"]["trials"]:
                    with page.expect_download() as fitted:
                        export_file(page, "Export experimental gain · " + trial["label"])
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
        page.set_default_navigation_timeout(60000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        for device_id, count in (("ADIS16470", 2), ("ADIS16505-1", 0), ("ADIS16507-3", 2)):
            page.goto(path.resolve().as_uri() + "#/device/" + device_id)
            summary = page.get_by_text("Bias error versus temperature", exact=True)
            summary.click()
            panel = summary.locator("..")
            panel.locator(".chartHost svg").nth(1).wait_for()
            assert page.evaluate("document.documentElement.scrollWidth") == 390
            dialog = exports_for(page)
            exports = dialog.get_by_role("button", name="Export experimental bias")
            assert exports.count() == count
            quadratic = dialog.get_by_role("button", name="Export quadratic bias")
            assert quadratic.count() == int(device_id != "ADIS16470")
            for button in quadratic.all():
                with page.expect_download() as saved:
                    button.click()
                ####
                profile = load_profile_document_stream(StringIO(saved.value.path().read_text()))
                assert "quadratic_thermal_bias" in profile.metadata.tags and not profile.metadata.active
            ####
            if device_id == "ADIS16507-3":
                gaps = [s for s in bias_studies() if device_id in s.devices and s.sweep_gap]
                assert gaps
                for study_gap in gaps:
                    assert study_gap.sweep_gap
                    values = displayed_values(panel.inner_text(), " " + study_gap.trace.unit)
                    assert any(np.isclose(v, study_gap.sweep_gap.at_25, rtol=5e-3, atol=0) for v in values)
                ####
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
        paths.extend(f"/device/{name}/{FIT}" for name in sorted(recommended))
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
            const coverage=document.querySelector('.conclusion');
            if(!coverage?.textContent.includes('Physical duration validated') ||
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
