# IMU evidence ledger

Start with the [decision ledger](evidence/results/ledger.csv). Filter by device or
profile. Each row says what was checked, which input the model uses, and
why a fit was kept separate, withheld or skipped. [Source retrieval](evidence/results/sources.csv)
lists the live links and the recovery options for the reviewed tables and curves.

## Find one IMU

Run these commands from the checkout with the package installed. They read
the saved evidence offline and leave both the models and the review untouched.

```sh
python -m research --list
python -m research ADIS16475-1 --sensor accel
python -m research intel_realsense_l515
python -m research livox_avia --profile m3dgr_experimental --json
```

The lookup starts with the decision for one profile (default `nominal`).
It locates its YAML, the relevant catalog entry and the original readings
where available. After `#`, follow the JSON Pointer from the root of the
file. Array indices start at zero. Run the lookup again after editing a file
because a new row can move those indices.

- **Shared figures.** The ADIS16475 accelerometer panel applies to all
  three variants. Its gyroscope panels are distinct. Check the device list
  on the particular figure before changing any readings.

- **Borrowed parameters.** The L515 uses BMI085 coefficients. The donor
  record explains their origin. Its characterization curves belong to the
  component. Run `python -m research bmi085` to find dependent profiles.

- **Different conditions.** Livox Avia's experimental profile uses an
  assembly study. Its nominal profile uses a component estimate. A shared
  device name alone gives no reason to update both.

The file list includes contextual studies. A crop or study in this list
does not establish an accepted fit. Use the [review API](#load-a-decision-and-its-curves)
for the precise fit, the source links and the recorded limitations.

## Read or export the review tables

Each topic keeps original observations and source records in `data/`,
reproducible outputs in `results/`, and longer explanations in `docs/`.
Run the Python modules from the repository root. The [manifest](manifest.json)
lists the file, its producer or checker, and whether the ledger pins its
digest. The optional `context_for` lists explicit device links for studies
without their own catalog keys. It has no effect on parameter selection.

Use JSON for structured studies and CSV for small, flat tables. The three
wide tables share a [JSON Lines reader](tables.py). Each line records one
device. `shared` holds identical fields within that device, `channels` holds
channel-specific fields, and `groups` names profiles with the same remaining
observations. Every field occurs once in a reconstructed row. Lists, units,
booleans, numbers and explicit nulls retain their meanings.

```python
from research.tables import read_table

for row in read_table("horizons", device="ADIS16475-1"):
    print(row["profile"], row["sensor"], row["active_terms"], row["physical_run_limit_s"])
```

For a spreadsheet, export the original column order and full precision
outside the research tree. A blank field in the CSV can represent a null.

```sh
python -m research --csv horizons > horizons.csv
python -m research --csv coverage > coverage.csv
python -m research --csv calibration > calibration.csv
```

## Correct or extend the evidence

1. Locate the device and profile. Check the revision, test conditions,
   units and axis labels against the [retrieved source](#retrieve-a-source).
   Keep an older edition when adding a conflicting one. Preserve the
   numerical transcription, coordinates, digest and retrieval links.

2. Edit the underlying observation or its importer. For a new study add
   its path and owning module to the manifest. Mark inputs to a ledger
   decision with `ledger`. Use explicit device and profile IDs. Leave
   unknown grades unassigned.

3. Rebuild the affected outputs with the owning module. For example,
   `python -m research.allan.audit` rewrites coverage and
   `python -m examples.studies.calibration` rewrites calibration. The
   [time register](allan/docs/horizon.md) also requires numerical reports.
   Check shared panels and dependent assemblies. Review model changes
   separately from changes to transcriptions.

4. [Reproduce the decision](#reproduce-the-decision) and inspect the
   proposal before replacing a reviewed snapshot. Run
   `python -m research.allan.ledger --refit` and
   `python -m pytest tests/test_research_records.py tests/test_research_index.py`.
   A new catalog plugin can supply a model without inheriting a review.

## Where are the transcriptions?

Keep the numerical evidence in the repository. Retain external PDFs and
images by URL, archive status and document digest in [sources.csv](evidence/results/sources.csv).
A recovery link alone does not count as a verified copy.

| Material | Recorded evidence |
| --- | --- |
| Analog Devices Allan figures | [Numerical paths](allan/data/adis_paths.json), [original samples](allan/results/points.json), [endpoints](allan/results/adis_edges.json) and [ADIS16475/77 check readings](allan/data/adis_window.csv) |
| SBG Pulse figures | [Mean readings and pixel coordinates](allan/data/pulse_points.json), [axis assignments](allan/data/pulse_axes.json) and [additional readings](allan/data/supplement.json) |
| Other device and family figures | [Repeat studies](allan/data/replication.json), [family readings](allan/data/related.json), [BMI088](allan/data/bmi088.json), [ICM-20948](allan/data/icm20948.json) and [MTi-630](lidar/data/xsens_measured_figure_digitized.csv) |
| Additional readings | [BMI085 wavelet plots](allan/data/bmi085.json), [Oxford accelerometer paths](allan/data/bmi085_oxford.json), [fitted guide coordinates](allan/data/bmi085_guides.json), [Kos iPhone 4 points](allan/data/iphone4_kos.json) |
| Two levels of coverage | [By group](evidence/results/family_coverage.csv), [by profile](evidence/results/scale_coverage.csv), [extrapolation study](allan/docs/stress.md) and [per-axis diagnostics](allan/results/stress_checks.json) |
| Bias timing | [Stationary variance test](allan/docs/horizon.md#sensitivity-to-the-assumed-time-scale), [walk transition times](evidence/results/walk_times.csv) and [calculation](allan/docs/horizon.md#when-a-bias-walk-becomes-important) |
| Readings from 0.1 to 1 s | [All trace comparisons](evidence/results/short_windows.csv), [Pulse column visibility](allan/data/pulse_columns.json) and [interpretation](allan/docs/stress.md#short-time-figure-check) |
| Limits of the fit | [Whole-trace checks](evidence/results/curve_limits.csv), [Pulse-80 pixels](allan/data/pulse_interleaved.json), [boundary-error trial](allan/results/endpoint_checks.json), [IILABS fit coordinates](lidar/data/xsens_guides.json) and [axis results](lidar/results/xsens_guides.json) |
| Temperature calibration | [HG5700AA01 residual markers](evidence/data/yu_2023.json), [study conditions](evidence/README.md#hg5700aa01-at-different-temperatures) and [PDF checks](evidence/ipnt.py) |
| Printed coefficient tables | [146 source cells](allan/data/coefficients.json), [HG1700 study comparison](allan/results/hg1700_checks.json) and [reproduction](allan/docs/stress.md#hg1700-acceleration-walk) |
| External simulation choices | [Values and locations](allan/data/simulation_inputs.json), [HG9900 sensitivity](allan/docs/stress.md#hg9900-correlation-time) and [reader](allan/capture/simulation_sources.py) |
| Scalar specifications | [Source cells](../src/imu_error_model/qualification/source_cells.json), [research register](evidence/data/register.json), [phones](evidence/data/iphone.json) and [LiDAR](lidar/data/register.json) |
| Use in the model | [Decisions](evidence/results/ledger.csv), [original fits](allan/results/fits.json), [candidate comparisons](allan/results/growth.json) and [sensitivity diagnostics](allan/results/family_transfer.json) |

Run `python -m research.allan.capture.related` to export flat copies in
`artifacts/catalog-scales/`. In `printed_cells.csv`, the `reported` flag
keeps 49 empty cells distinct from the 146 published entries.
In `thermal_markers.csv`, 338 HG5700AA01 markers have units, 47 HG1700AG90
markers have unspecified units and 34 rejected positions have no decoded
values. `simulation_inputs.csv` separates 50 inputs and cited timings from
other simulations, including four borrowed entries. All three exports
retain the original coordinates and document hashes.

Each check or fit should identify its inputs, units, channel, conditions,
source locator, method and limitations. Retain rejected cases. If another
reading grid is needed, add a separate table with its role in the review.
Do not overwrite the readings used by an existing model. Multiple points
read from a plotted line share its uncertainties.

## When is this review complete?

This first review covers published and previously digitized material.
A profile is accounted for when both sensors have an explicit disposition.
A missing curve, conflicting sources or a failed fit can be valid outcomes.
An unexplained omission, a stale configuration or a fit detached from its
original readings keeps the review open.

Run the following from a checkout with the package installed. It needs
neither a network connection nor the original PDFs.

```sh
python -m research.allan.ledger
```

The command compares the current catalog with the saved decisions, rechecks
the original parameter cells and conversions, rebuilds the figure comparisons
and screens, and checks the corresponding CSV registers. It exits unsuccessfully
if the evidence or the catalog has changed. It never updates the ledger.

The current scope is **161 offerings across 81 hardware identities and two
references**, with 322 sensor reviews. A decision is counted once per offering.

| Decision | Count | Interpretation |
| --- | ---: | --- |
| `experimental` | 10 | Both sensor screens passed. A separate `long-fit-v1` candidate is available. |
| `withheld` | 14 | At least one channel failed. The candidate and residuals remain inspectable. |
| `comparison_only` | 32 | A figure or independent panel permits comparison. Keep the selected profile unchanged. |
| `reported_fit` | 4 | Two iPhone and two Livox profiles use coefficients reported by other researchers. |
| `inputs_only` | 57 | The input or its interpretation is documented. No matched curve supports a new fit. |
| `proxy` | 38 | Ten component proxies and 28 borrowed machine-control scenarios. Time support cannot transfer. |
| `assumption` | 4 | GS520 sensitivity settings without an external white-noise coefficient. |
| `reference` | 2 | The ideal control and human approximation carry no hardware claim. |

**The physical run horizon remains unqualified for every hardware profile.**
The check requires no new recordings. A two-hour averaging window, a two-hour
recording and two hours of operation pose different questions. Only the two
experimental Pulse-80 variants pass the current two-channel comparison at
7,200 s. They share the same figures. See the [time-scale review](../examples/imu_profiles/scale-review.md)
for the remaining restrictions.

## Choosing a model

Use the [group register](evidence/results/family_coverage.csv) to count hardware once.
Use the [profile register](evidence/results/scale_coverage.csv) to choose an input and
a separate long-run comparison. A blank physical limit means unknown.
The 24 groups include five separate Caterpillar identities. Shared proxy
coefficients do not establish a hardware family.

All 81 nominal devices have a documented choice for stress testing through
a day. The 27 additional sensitivity cases cover 25 devices, including
three output rates for the L515. For 15 devices the only longer-run alternative is an explicit
extrapolation. The [stress study](allan/docs/stress.md) records the assumptions,
failed checks and independent counterexamples. The 32 profiles intended
to isolate white noise remain isolation exercises.

See the [matched comparisons](allan/docs/stress.md#checking-the-same-readings)
before adopting a longer-run case. Both exports include `case_checks.csv`
and `case_traces.csv` with absolute and directional errors at the actual
plotted times. Use `case_sources.csv` to find devices that share the same
gyro and acceleration publications. Keep the separate studies and
withheld cases in view.

```python
from imu_error_model.qualification import model_coverage, run_scenario, stress_case

print(model_coverage("ADIS16477-2").short_check)
print(run_scenario("ADIS16477-2").allan_window_s)
case = stress_case("ADIS16477-2")
print(case.warning, case.traces[0].tail_rms_decades)
print(case.examples[-1].seconds, case.examples[-1].scenario_gyro_rad)
```

Run `python -m research.allan.validation.closeout` to regenerate both coverage CSVs
and the [whole-trace checks](evidence/results/curve_limits.csv) after a reviewed change. Run `python -m research.allan.ledger --refit`
to check the decisions, diagnostics, registers and sensitivity cases offline.

## Load a decision and its curves

The installed package includes the [versioned index](../src/imu_error_model/qualification/ledger.json),
printed values, source cells and analytical projections. Use the canonical
device name or a catalog alias. Use the profile ID of the offering being
reviewed. The experimental candidate belongs to the nominal review.

```python
from imu_error_model.qualification import load_evidence, load_ledger

ledger = load_ledger()
print(ledger.review("ADIS16475-1").reason)

e = load_evidence("ADIS16470", sensor="gyro")
print(e.scope.source_inputs.cells, e.scope.gyro.density_si)
print(e.figure.title, e.figure_source.url, e.figure_source.captures)
print(e.fit.model, e.fit.changes, e.fit.test_log_rms)
print(e.horizon.alternative_intervals_s)
```

`e.figure` and `e.fit` can each be `None`. An empty comparison or missing
source does not mean zero noise. A profile without a primary curve can
still have separate `e.repeats`. For an example of source reconciliation,
read `load_evidence("hg5700ca01").scope.source_inputs.interpretation`.
The change from 0.0062 to 0.006 °/√h corrects a transcribed footnote.
A statistical fit leaves the published value intact.

This example joins a proposed fit to the original printed values and
selected model by exact averaging time. Later check points can give the
current figure a different length from the fit grid.

```python
if e.figure and e.fit:
    for axis, trace in e.figure.axes.items():
        candidate = dict(zip(e.fit.candidate.tau_s, e.fit.candidate.deviation(axis), strict=True))
        for t, observed, baseline in zip(trace.tau_s, trace.observed_si, trace.predicted_si, strict=True):
            print(axis, t, observed, baseline, candidate.get(t), e.unit)
```

- `printed_values`, `printed_unit` and `printed_statistic` preserve the
  publication. `observed_si` and `predicted_si` are deviations in rad/s
  or m/s². An unassigned source axis stays `unspecified`. A single `XYZ`
  prediction applies equally to all three axes.

- `e.channel.projection` holds the additive analytical model at twelve
  time scales from one second to one day. Read `.tau_s` and
  `.deviation("X")` or `.variance("X")`. These are mathematical projections.
  The separate [finite-sample simulations](allan/docs/horizon.md) include
  native sampling and ensemble checks. Neither series extends source coverage.

- `e.fit.changes` lists original and proposed settings in the corresponding
  `AxisConfig` field units. Time constants are seconds. Bias amplitudes
  use the channel unit and diffusion uses that unit per √s. The component
  count is dimensionless. The selected white term stays fixed.
  `e.fit.training_s` and `validation_s` alternate on the original grid.
  The tail score uses a **separate fit** to the first 75% of that grid.

- `e.review.decision` covers the pair. For example, Pulse-20 gyro passes,
  but the acceleration Z residual blocks the candidate. The original
  ADIS16470 gyro candidate passes the paired screen, but the independent
  tests remove its supported gyro intervals. Use
  [strict resolution](../docs/catalog.md#check-evidence-for-a-requested-time)
  to check a particular interval.

- `e.input_source`, `e.figure_source`, `e.repeat_sources` and
  `e.condition_sources` carry links and available digests. The full profile
  bibliography is available as `e.profile_sources`. The stochastic scenario
  rows use seed 117. Extensions and changed devices do not inherit a review.

## Reproduce the decision

| Stage | Durable inputs and outputs |
| --- | --- |
| Published inputs | [Table cells](../src/imu_error_model/qualification/source_cells.json), [operating conditions](../src/imu_error_model/qualification/conditions.json), [original research](evidence/README.md) and [LiDAR studies](lidar/README.md) |
| Primary figures | [Page, crop and plot coordinates](allan/data/clips.json), [Analog Devices](allan/results/points.json), [Pulse](allan/data/pulse_points.json) and [independent plot checks](allan/data/pulse_checks.json) |
| Original stationary fit | [Inputs, fitted parameters and simulations](allan/results/fits.json) and [scores](allan/results/scores.csv) |
| Competing processes | [Candidate coefficients](allan/results/growth.csv), [curves and sensitivity](allan/results/growth.json), [paired decisions by axis](allan/results/long_profiles.csv) and [screening rules](allan/docs/horizon.md) |
| Secondary checks | [Repeat studies](allan/data/replication.json), [Xsens diagnostics](lidar/results/xsens_screen.csv), [transfer checks](allan/models/transfer.py) and [forward prediction](allan/models/forecast.py) |
| Unassigned studies | [Honeywell plots](allan/data/related.json) and [family reader](../examples/catalog/family_studies.py). Keep the unknown suffix explicit. |
| Time support | [Per-profile and sensor register](allan/results/horizons.jsonl) and [packaged readings](../src/imu_error_model/qualification/figures.json) |

In a checkout, `research.allan.ledger.load_fit_inputs()` loads typed
`Figure` or `PulseFigure` objects keyed by device and sensor. For family
studies use `examples.catalog.family_studies.family_data()`. Repeated
references to one original do not count as independent measurements.

The [solver](allan/models/growth.py) tests eight choices of slow process against
the same white coefficient. W is white alone. F adds a finite flicker bank,
G stationary Gauss–Markov bias and R a free bias walk. A combination such
as FR retains white and uses both indicated terms. The 16-component
1–10,000 s bank is an assumption. The fitted amplitudes do not establish
a unique physical cause. [Paired screening](allan/long_profiles.py) tests
F or FR, replaces the old slow terms for that trial, and checks held-out
scores and late readings. Subsequent checks can narrow or remove intervals.

```sh
# Optional replay with SciPy installed, including withheld fits and Xsens diagnostics
python -m research.allan.ledger --refit

# Inspect the schema and load a standalone snapshot with load_ledger(path)
python -m research.allan.ledger --schema

# Generate proposed files under artifacts/catalog-scales/proposed-ledger/
python -m research.allan.ledger --propose
```

When a source, model or review changes, update the underlying evidence first.
Check the proposed differences, including failed screens, units, axis identity
and revision. To accept a reviewed change, replace the two files
`research/evidence/results/{ledger,sources}.csv` and the packaged
`src/imu_error_model/qualification/ledger.json` with the proposed versions.
Run the read-only check again. The regular test suite checks this snapshot.
Recreating the website alone cannot mark a decision complete.

## Archive coverage

On 26 December 2026 all 91 [source records](evidence/results/sources.csv) had a
SHA-256 digest. The records refer to 86 distinct byte sequences. A URL can point
to several editions, and different URLs can recover the same bytes.
The [recovery records](evidence/data/retrieval.json) supplement the existing
[catalog checks](../examples/imu_profiles/archive_checks.json).
Filter the source register by `retrieval_exception` for the outstanding cases.

- **85** records have a byte-matched archive, including all 14 original
  fitting sources. The Pulse-80 and Pulse-80 OEM analyses share one pair
  of images. The Pulse-40 V1 and V2 images and brochures remain distinct.

- **One** HG1930 brochure has an archive with matching text and rendered
  pages. Its PDF bytes differ.

- **Four** verified live PDFs have no confirmed independent archive.
  KUDOS and FFI serve identical copies of the HG1930 study. The CMU
  thesis for ICM-20948 has a verified live PDF. The archived publication
  pages have separate HTML checksums. Neither replay returned the PDF.
  The IPNT HG5700AA01 paper requires the attachment link on the public
  meeting page. No matching archived PDF turned up in the index.
  The publisher serves ARL-TR-9798 directly. The archive lookup yielded
  no confirmed copy, and a DTIC copy could not be checked.

- **One** Oxford thesis capture ends after 46,349,618 bytes. Its digest
  covers this prefix alone. The [extractor](allan/capture/additional_figures.py)
  recovers page 31, including Figure 2.5 and the caption, from the original
  page object in memory. The saved readings identify this limitation.

The two [MTi-630 plots](lidar/README.md#xsens-mti-630-consistency-check)
now have exact replays of the original IILABS images. The repository
commit and the archived Xsens family datasheet remain separate references.

For the five Pulse specification pages and HG9900 the checksum identifies
the raw archived HTML used to recheck the selected values. A fresh live page
can contain different markup. For the HG4930 study we retain the source,
table and figure locations. Figure 6.16(a) has no explicit time unit or
grade assignment and contributes no fitted parameters.

When reviewing a new capture, retrieve the complete file and compare the
SHA-256 with the reviewed input. Record a differing edition separately.
The ledger check rejects a source without an archive or an explicit exception.
It checks the saved evidence offline. It does not poll archive availability.

## Retrieve a source

Keep the numerical evidence, source identities and reproduction code in Git.
Keep downloads, cropped images and review bundles outside Git. The static
catalog and Python readers work without the binaries.

1. Use the live URL or an `exact_archives` link in [sources.csv](evidence/results/sources.csv).
   Check `e.figure_source.matches(path)` or the corresponding input source.
   The loader rejects changed bytes and unpinned sources.

2. A `rendered_matches` link identifies different PDF bytes with matching
   extracted text and page renderings at 144 dpi. Its own digest is in
   [archive checks](../examples/imu_profiles/archive_checks.json).
   A historical revision, an unverified capture and a calendar search each
   remain separate from a byte match.

3. With PyMuPDF installed, `python -m research.allan.capture.clip --fetch` tries
   the registered captures and live links for the clip manifest. Only
   matching bytes enter the ignored `artifacts/` cache. Omit `--fetch`
   to regenerate locally. The [clip manifest](allan/data/clips.json) retains the
   original page, crop, source digest and coordinate system.

4. For a local collection of PDFs, run
   `python -m research.allan.validation.check_conditions DIRECTORY ...` and
   `python -m research.allan.capture.cells --sources DIRECTORY ...`. These optional
   byte checks require the referenced editions. The portable
   [review bundle builder](allan/package_review.py) includes text and
   numerical results with checksums, and excludes original binaries.
   Its reading guides retain local links to the accompanying data, paper
   sources and example code. The builder verifies those file links inside
   the archive before replacing a previous snapshot.
