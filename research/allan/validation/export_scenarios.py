"""Export the catalog's opt-in sensitivity cases and fixed-grid comparisons without source binaries."""

import csv
from io import StringIO
import json
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np

from examples.qualification.horizon import TIMES
from imu_error_model import catalog
from imu_error_model.qualification import horizon_evidence, model_coverage, run_scenario, short_noise_case, stress_case
from research.allan.capture import bmi085_guides, simulation_sources, tabulated
from research.allan.validation import paired
from research.allan.validation.closeout import snapshot
from research.allan.models.growth import components
from research.allan.horizons import csv_bytes, timing_rows
from research.allan.package_review import OUT, check_rows, ledger, read_csv
from research.allan.capture.pulse_visibility import readings as pulse_readings
from research.records import diagnostic_bytes, manifest
from research.allan.models.window_fit import window_csv

GUIDE = """# Optional error models

Start with coverage.csv for one nominal row per hardware identity. See index.csv for all profiles.
The one-second check tests nearby readings across six axes, including available repeats.
A mismatch can involve just one channel. Blank or inconclusive is not evidence of agreement.
The long-run column describes available assumptions. No case is activated automatically. Quicklook gives the selected profile's evidence at discrete averaging times.
Blank entries have no reviewed value. No elapsed hardware run is qualified.
In curve_limits.csv a conflict flags a necessary condition violated by the printed line.
Each row refers to the whole trace. A blank conflict does not mean that a model fits.
The two bounds allow the reported point ranges and reading uncertainty in the model's favor.

Use each inactive profile alongside its review.json. Short cases isolate white inputs in 100 Hz board studies
or at the configured rate for manufacturer figure approximations. Their 0.1–1 s limits apply
to sampled averaging times only. Figure reproductions cannot forecast later points.
See the replay columns in axis-checks.csv separately from the earlier prediction tests.
For ADIS16475/77 see adis_window.csv for the transcribed points and source digests.
The separate bounded fit replaces white inputs and ends at 7,200 s averaging time.
Full source coordinates are in the companion review.zip.

Check case_checks.csv before choosing an alternative. Join to case_traces.csv by device,
profile, role and averaging_s. Ratios are observed deviation divided by the model.
See case_sources.csv for all, mixed or no matches among cases using the same
gyro and acceleration source files. File counts cannot establish independent trials.
A smaller peak error can still miss the local tolerance. Empty comparisons lack
a complete primary comparison. Separate panels and provisional traces stay separate.
The long_fit_screened_sensors column applies only to the experimental fits.
These comparisons reuse the source figures, including fitting data. No run is certified.
Long comparisons are sensitivity assumptions. The stress folder has one shared machine-control
assumption applied to eight nominal profiles. Those entries have no independent drift measurements.

The separate extrapolation folder holds additional stress profiles for evidence gaps.
Use stress-checks.csv to inspect individual direct fits. Peak errors include the available
ADIS path centers. Tail RMS fits the first three quarters of slow bins and scores the rest
with the same selected model. The full curve informed model choice. This is a sensitivity
test, not independent forecast validation. Terminal stress projections can fail that check.
stress_checks.json holds source indices, other-study comparisons, component transfers and
512-run numerical checks. F denotes finite-band bias, G a stationary correlated bias,
R a bias walk and W no slow term. The different studies use different sample rates.
The physical run limit stays blank even where a stress comparison reaches a day.

Use short_windows.csv to compare readings at 0.1 to 1 s. The first and last columns
of time give the actual extent. Check the gap and endpoint flags. The extra Pulse
samples in pulse_short.csv are independent of the selection grid but share the same
source figures. A missing X trace stays blank even when Y and Z are close.

See coefficients.json or printed_cells.csv for the printed source cells and hg1700_checks.json for two studies
of unidentified HG1700 grades. The extra HG1700 case holds the initial draw constant
and adds an acceleration bias walk. It underpredicts the second study.
See simulation_inputs.csv for choices made in other simulations. Only the HG9900
correlation case uses a value from these rows. Neither study establishes a physical run limit.

The six fitted markers in bmi085_intercepts.csv refer only to the Oxford 100 Hz
accelerometer plot. See bmi085_replay.csv for readings and checks of the individual
and largest-axis interpretations. Neither case is a catalog or assembly model.

For the four reported white-plus-walk profiles, walk_times.csv gives the first native
sample count where the modeled bias walk contributes at least half the variance.
Averaging time applies to adjacent windows. Elapsed time applies to the uncorrected
first integral. A nearby figure check compares levels and cannot verify the crossing.

In bias_timing.csv each basis is evaluated separately. For channels with stationary bias,
replace all stationary drift and flicker with one equally strong OU process. The 1 h
and 12 h time constants are illustrative. Keep startup, white noise and any independent
walk. Compare the Allan deviation and the first-integral standard deviation separately.
The ratios divide the test by its own basis. No column sets a physical accuracy limit.

Scenario trends and stress trends give continuous additive Allan deviations before clipping and quantization.
Components refer to the alternative. A constant startup offset cancels from Allan differences.
Averaging time and elapsed integration time are different quantities. Projections can extend
well beyond source support. The axis checks include failed devices and shared figures.
"""


def trends(writer, case):
    base = catalog[case.device].resolve(case.profile).config
    times = [t for t in TIMES if not case.allan_window_s or case.allan_window_s[0] <= t <= case.allan_window_s[1]]
    tau = np.array(times, dtype=float)
    for field, label, scale, unit in (("gyroscope", "Gyro", 180 / np.pi, "°/s"), ("accelerometer", "Accel", 1, "m/s²")):
        parts = components(getattr(case.document, field), tau)
        total = scale * np.sqrt(sum(parts.values()))
        original = scale * np.sqrt(sum(components(getattr(base, field), tau).values()))
        for i, axis in enumerate("XYZ"):
            for j, t in enumerate(times):
                terms = [scale * np.sqrt(np.broadcast_to(parts[x], total.shape)[i, j]) if x in parts else ""
                         for x in ("W", "G", "F", "R")]
                writer.writerow([case.device, case.profile, case.label, case.source, label+" "+axis, unit, t,
                                 original[i, j], total[i, j], *terms, case.warning])


def export():
    reviewed = ledger.check()
    quick = OUT / "quicklook.csv"
    check_rows(quick, [(r.device, r.profile) for r in reviewed.reviews], "Device", "Profile")
    records = {(r["Device"], r["Profile"]): r for r in read_csv(quick)}
    reports = ledger.replay_diagnostics()
    files = {"README.md": GUIDE.encode(), "quicklook.csv": quick.read_bytes(),
             "sources.csv": ledger.sources(reviewed).encode(), "adis_window.csv": window_csv().encode()}
    for key in ("allan.family_transfer", "allan.stress_checks", "allan.hg1700_checks"):
        files[manifest().exports[key].file.name] = diagnostic_bytes(reports[key])
    files.update({path.name:content.encode() for path,content in snapshot().items()})
    for register in (tabulated.PATH,simulation_sources.PATH):
        files[register.name] = register.read_bytes()
    files["printed_cells.csv"] = csv_bytes(list(tabulated.cell_rows()))
    files["simulation_inputs.csv"] = csv_bytes(list(simulation_sources.rows()))
    files["pulse_short.csv"] = csv_bytes(list(pulse_readings()))
    files["bias_timing.csv"] = csv_bytes(list(timing_rows()))
    files["bmi085_intercepts.csv"] = csv_bytes(list(bmi085_guides.coefficients()))
    files["bmi085_replay.csv"] = csv_bytes(list(bmi085_guides.comparison()))
    for name, rows in paired.tables().items():
        files[name + ".csv"] = csv_bytes(rows)
    index, values, scores, overview = StringIO(), StringIO(), StringIO(), StringIO()
    stress_scores, stress_values = StringIO(), StringIO()
    trace_table, extra_curves = csv.writer(stress_scores), csv.writer(stress_values)
    trace_table.writerow(["Device", "Selected profile", "Sensor", "Axis", "Slow model", "N (SI)", "First sample (s)",
                          "Last fit sample (s)", "White samples (s)", "Slow samples (s)", "Peak error (decades)",
                          "Final quarter RMS (decades)", "Source", "SHA-256"])
    stress_fields = ["Stress case", "Stress donor", "Stress changes white inputs", "Stress assumption",
                     "Stress warning", "Stress review"]
    table, curves, checks = map(csv.writer, (index, values, scores))
    summary = csv.writer(overview)
    summary.writerow(["Manufacturer", "Family", "Device", "Nominal short input", "Input source device",
                      "1 s Allan check", "XYZ agreement at sampled times (s)", "Separate short case", "Longer runs",
                      "Long case type", "White input replaced", "Scope of longer runs", "Source", "Physical run limit (s)",
                      "Long review", *stress_fields])
    table.writerow(["Manufacturer", "Device", "Selected profile", "Intended use", "Limitations", "Elapsed run evidence",
                    "Reported record (s)", "Gyro figure span (s)", "Accel figure span (s)", "Short fit",
                    "Long comparison", "White input replaced", "Basis", "Warning", "Review and profile",
                    "Short input", "1 s Allan check", "Longer runs", "Longer run limitation", *stress_fields])
    trend_columns = ["Device", "Selected profile", "Alternative", "Basis", "Channel", "Unit", "Averaging time (s)",
                     "Selected modeled Allan deviation", "Alternative modeled Allan deviation", "White term",
                     "Gauss-Markov term", "Flicker term", "Bias walk term", "Warning"]
    for writer in (curves, extra_curves):
        writer.writerow(trend_columns)
    checks.writerow(["Device", "Sensitivity case available", "Sensor", "Axis", "Slow model", "Alternating RMS (decades)",
                     "Final quarter RMS (decades)", "Late RMS (decades)", "Extra readings max (decades)",
                     "Late first (s)", "Late last (s)", "Observed change (decades)", "Model change (decades)",
                     "Sensitive to reading allowance", "Failed checks", "Source", "Reproduction available", "Replay terms",
                     "Replay max error (decades)", "Replay sensitive", "Replay failures",
                     "Bounded comparison available", "Window terms", "Figure at 7200 s", "Figure unit",
                     "Window fit over figure at 7200 s", "Worst time (s)", "Window max error (decades)",
                     "Window sensitive", "Window failures"])
    for device, review in json.loads(files["family_transfer.json"])["axis_screen"].items():
        for sensor, panel in review["panels"].items():
            for axis, row in panel["axes"].items():
                model = row["models"][row["model"]]
                replay = row.get("replay", {})
                window = row.get("window", {})
                selected = window["models"][window["model"]] if window else {}
                checks.writerow([device, review["passes"], sensor, axis, row["model"], model["alternating"],
                                 model["last_quarter"], model["late"], model["supplemental_max"], *row["late_s"],
                                 row["change_log10"], model["change_log10"], row["sensitive"],
                                 ", ".join(row["failures"]), panel["source"], review.get("replay_passes", ""),
                                 replay.get("model", ""), replay.get("max_error", ""), replay.get("sensitive", ""),
                                 ", ".join(replay.get("failures", [])), review.get("window_passes", ""),
                                 window.get("model", ""), window.get("at_limit", ""), window.get("unit", ""),
                                 selected.get("endpoint_ratio", ""), selected.get("worst_s", ""),
                                 selected.get("max_error", ""), window.get("sensitive", ""),
                                 ", ".join(window.get("failures", []))])
    for (d, k), row in records.items():
        h = horizon_evidence(d, k)
        case = run_scenario(d, k)
        short = short_noise_case(d) if k == "nominal" else None
        stress = stress_case(d, k)
        paths = []
        for item, folder in ((short, f"short/{d}"), (case, f"{case.kind}/{d}/{k}" if case else ""),
                             (stress, f"extrapolation/{d}/{k}")):
            if item:
                files[folder+"/review.json"] = item.model_dump_json(indent=2).encode()
                files[folder+"/unqualified-profile.json"] = item.document.model_dump_json(indent=2).encode()
            paths.append(folder+"/review.json" if item else "")
        if case:
            trends(curves, case)
        extra = [stress.kind, stress.donor_device, stress.changes_white_input, stress.source,
                 stress.warning, paths[2]] if stress else [""] * len(stress_fields)
        if stress:
            trends(extra_curves, stress)
            for trace in stress.traces:
                trace_table.writerow([d, k, trace.sensor, trace.axis, trace.model, trace.white_si, trace.first_s,
                                      trace.last_s, json.dumps(trace.white_samples_s), json.dumps(trace.slow_samples_s),
                                      trace.peak_decades, trace.tail_rms_decades, trace.url, trace.source_sha256])
        coverage = model_coverage(d, k) if reviewed.review(d, k).decision != "reference" else None
        if coverage and k == "nominal":
            summary.writerow([row["Manufacturer"], catalog[d].identity.family, d, coverage.short_basis,
                              coverage.source_device, coverage.short_check, ", ".join(map(str, coverage.close_xyz_s)),
                              paths[0], coverage.long_basis, coverage.scenario_kind,
                              case.changes_white_input if case else "", coverage.limitation,
                              row["Input document"], coverage.physical_run_limit_s, paths[1], *extra])
        table.writerow([row["Manufacturer"], d, k, row["Use"], row["Limitation"], row["Hardware run duration"],
                        h.source_record_s, *(json.dumps(h.figure_ranges_s[s]) if s in h.figure_ranges_s else ""
                                             for s in ("gyro", "accel")), paths[0],
                        case.label if case else "No reviewed alternative", case.changes_white_input if case else "",
                        case.source if case else "", case.warning if case else "", paths[1],
                        coverage.short_basis if coverage else "", coverage.short_check if coverage else "",
                        coverage.long_basis if coverage else "", coverage.limitation if coverage else "", *extra])
    for name, target, stream in (("coverage", "model-coverage", overview), ("index", "run-index", index), ("scenario-trends", "scenario-trends", values),
                                 ("axis-checks", "axis-checks", scores), ("stress-checks", "stress-checks", stress_scores),
                                 ("stress-trends", "stress-trends", stress_values)):
        data = stream.getvalue().encode("utf-8-sig")
        files[name+".csv"] = data
        (OUT / (target+".csv")).write_bytes(data)
    archive = OUT / "run-scenarios.zip"
    tmp = archive.with_suffix(".tmp")
    with ZipFile(tmp, "w") as z:
        for name, payload in sorted(files.items()):
            z.writestr(ZipInfo(name), payload, compress_type=ZIP_DEFLATED)
    tmp.replace(archive)
    return archive


if __name__ == "__main__":
    print(export())
