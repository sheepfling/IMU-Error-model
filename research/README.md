# IMU evidence and model decisions

Start with one hardware identity and one question about its use. The
[ingestion review](ingestion.py) follows every advertised profile from
the source to the resolved `ImuConfig`. The website consumes the result.
An archive, a close fit and a successful simulation answer different questions.

## Close intake in four stages

Work forward from the saved evidence. Each checkpoint identifies the
files owned by that stage and their SHA-256 digests. Keep the checkpoint
with the corresponding Git revision or evidence bundle. The receipt alone
cannot restore the evidence bytes. Rechecking saved data is offline and
requires no fresh downloads, picture extraction or refitting.

| Stage | What to preserve | What can remain open |
| --- | --- | --- |
| Research | Family scope, [edition keys](evidence/data/editions.json), live URLs, dated captures and [recovery exceptions](evidence/data/retrieval.json) | An explicit retrieval gap. Keep a partial response or a matching rendering distinct from a complete byte match. |
| Capture | Original table text and units, source coordinates, paths, clips, conditions, axes and missing spans | An unreadable point or unresolved grade. Keep the source data even if no fit follows. |
| Digitization | Decoded figures, original-to-SI conversions and unresolved quantities | Unknown time units or unsupported parameter mappings. Leave them unassigned. |
| Qualification | Exact runnable profile, model comparisons, limitations, alternatives and evidence-supported scope | A rejected fit or unverified physical duration is a valid recorded decision. |

From the repository root, save one receipt per stage. Each command checks
the supplied earlier receipt before starting the next stage.

```sh
mkdir -p artifacts/intake
python -m research --through research > artifacts/intake/research.json
python -m research --through capture --against artifacts/intake/research.json > artifacts/intake/capture.json
python -m research --through digitization --against artifacts/intake/capture.json > artifacts/intake/digitization.json
python -m research --through qualification --against artifacts/intake/digitization.json > artifacts/intake/qualification.json
```

Use a new output path each time. Check the exit status before keeping a
receipt. For new evidence awaiting ledger review, add `--candidate` to the
first three commands. A candidate records a proposed handoff. It cannot
change the accepted ledger, qualify a model or authorize publication.
After accepting reviewed inputs, use the same receipt with `--against`
to confirm the handoff is unchanged.

If a fit changes, compare through digitization against the old receipt
and review the new qualification. If a unit interpretation changes, start
at digitization. A corrected original reading starts at capture. A replacement
edition starts at research. Preserve earlier editions. The tool names
the first changed stage and affected inputs. Checkpoints cover the catalog
as a whole, so inspect the named changes and retain unrelated work.

A file belongs to one stage. Original evidence defaults to `capture` in the
[manifest](manifest.json). Set `stage` explicitly for research, derived
digitizations and qualification outputs. Keep numerical decisions out of
original readings. Stage checks compare the overlapping prefix, so a
previous complete receipt also works with `--through capture`.

### Accept a review

The [intake lock](intake.lock) records the reviewed inventory and the
dependencies of each built-in offering. After reviewing the evidence ledger,
inspect the affected family and prepare a separate proposal.

```sh
python -m research --intake-status --family adis1647x
python -m research --propose-intake
git diff --no-index research/intake.lock artifacts/research/proposed/intake.lock
```

The diff returns 1 for differences. Review the whole proposal before copying
it to `research/intake.lock` in the same change as the evidence. Run
`python -m research --check` and regenerate the bundle. Builds never update
acceptance. The family filter limits the offering list. The input inventory
and publication check always cover the entire catalog, including unassigned
observations. For portable comparisons the lock uses 12 significant digits
for the recomputed short-noise diagnostic and white-noise crossing times.
Source digests, saved fits, executable configuration hashes and exported
numerical values retain their original precision. The status command requires a consistent evidence ledger.
Use candidate stage receipts while that earlier review is pending.

- A changed archive for the same edition reopens research. Changing the
  edition used by a profile also reopens the downstream work.

- A changed reading reopens capture, digitization and qualification.
  A new fit alone reopens qualification.

- Pending and removed offerings require explicit review. An accepted
  limitation records a known gap, such as missing physical run validation.
  A plugin can display its own models without inheriting built-in approval.

Fits consume saved ADIS and Pulse samples. To review a new ADIS decoding,
run `python -m research.allan.capture.figure_paths` and compare the proposed
`adis_samples.json` with [the saved points](evidence/data/adis_samples.json).
The evidence check independently replays the coordinates. Keep the original
paths and figure conditions alongside the decoded data.

## From a family to an offline page

1. **Research the family.** Write one [short purpose](evidence/data/families.json)
   for the group. Preserve ordering suffixes, revisions, hardware ranges and
   the specific conditions of each test. Describe exceptions on the device.
   Share evidence only when the source names the variants or the configuration
   is established independently. Leave an unassigned family trace unassigned.

2. **Secure the source.** Keep the canonical live URL, date, edition,
   locator, digest and dated archive links. [Check the actual file](#retrieve-a-source).
   Separate a matching file, matching rendered pages, a landing page and an
   unverified lead. Record a failed recovery with its reason and alternatives.
   Keep PDFs and images out of Git.

3. **Transcribe the observation.** Preserve the printed value, original
   unit, axes, statistic and conditions before any conversion. Record a PDF
   page and coordinates, HTML table and row, or author file and line. For
   figures keep the frame, scale, original paths or pixels, missing spans and
   reading limitations. Store the digits even if the model fails the comparison.

4. **Normalize and compare.** The [cell checker](allan/capture/cells.py)
   reproduces the SI input for each axis and checks the selected configuration.
   For example, ADIS16470's 0.34 °/√h becomes
   `0.34 × (π / 180) / 60` rad/s/√Hz. Preserve the printed walk, any
   separately specified spectral density and stability as different quantities.
   Keep a donor's identity on borrowed inputs. Record missing evidence as null.

5. **Decide the scope.** Compare the baseline with readings on the
   available axes and check held-out times for any proposed fit. Record
   failures, separate studies, assumed processes and limits. Keep a longer
   [comparison or stress model](#choosing-a-model) separate with its rationale,
   donor, changed terms and usable comparison times. A falling Allan curve
   can be consistent with the configured stationary terms. It cannot rule out
   slower drift. Do not add a random walk solely to create an upturn.

6. **Resolve and publish.** Check a runnable baseline for each variant and
   expose alternatives only with an explicit basis. Validate a seeded draw
   separately from the measurement noise seed. Run the checks below before
   distributing the HTML and its local assets. A new or changed built-in
   profile needs its own review. A plugin supplies its own documentation
   and never inherits a built-in decision by matching a name.

```sh
python -m research --check
python -m research ADIS16470 --flow
python -m scripts.ci catalog
```

The first command is read-only. The catalog command repeats the review
before writing any charts, including for a standalone build. It uses
the accepted fits and verifies their inputs offline. Run the full
[fit replay](#reproduce-the-decision) when changing a model or observation.
A successful check establishes consistency with the saved research.
**No physical elapsed run duration is qualified by this review.**

Use `--flow` for a single JSON record. The Python equivalent works offline.

```python
from research.ingestion import review
from imu_error_model import ImuConfig

checked = review()
record = checked.describe("hg1930ca50", "standard")
config = ImuConfig.model_validate(record["model"]["config"])
print(record["normalization"]["gyro"][0])
print(record["comparison"]["horizon"]["physical_run_limit_s"])
```

Within `sources`, `references` contains the profile's citations. The
`documents` list gives the role of each pinned edition for this profile.
`other_device_research` can help locate other studies and carries no
implication that their data entered this configuration. Source numbers
stay in `evidence.source_inputs`. The XYZ vectors in `normalization` compare
the converted original with the selected coefficient. A missing original,
an ideal zero and a mechanism left out of a simulation have different meanings.

On the device page, **Model revision and research notes** → **Download
model evidence** gives the same record as `--flow`. The selected
`model.config` loads directly as an `ImuConfig`. Any alternative in
`comparison.opt_in` keeps its own loadable profile document, rationale,
scope and limitations. A seeded profile also carries the original
`model.parameter_distribution` for replay with `Characterization`.
Use each document's own sample period. The BMI088 and ICM-20948
short-window board studies use 100 Hz and the catalog defaults use 200 Hz.

## Reviewed evidence bundle

Run `python -m research --bundle` to create
`artifacts/catalog-review/model-evidence.zip`. Start with `index.csv`.
Each row links to one checked JSON record and its SHA-256. The bundle
contains no source PDFs. `inputs.json` lists the digests of the original
ledger inputs under `inputs/`, including digitized coordinates and
reviewed fits. `registers/` retains unassigned labels and contextual
observations. The JSON schemas under `schemas/` describe the exported
records. The Python readers additionally check relationships between fields.

Use `stages.json` as a full checkpoint. `sources.json` includes the
unassigned studies and archive gaps. `digitization.json` preserves the
converted XYZ readings, input panels, separate family curves and temperature
markers. Each `source_row` is a zero-based index into the `rows` array in
`inputs/source_cells.json`. Original units and masks remain available
in the underlying inputs. Keep HG4930's unscaled horizontal coordinates
out of time-based comparisons.

```python
from zipfile import ZipFile
from research.contracts import ModelQualification

with ZipFile("artifacts/catalog-review/model-evidence.zip") as archive:
    row = ModelQualification.load(archive.read("families/adis1647x/ADIS16470/nominal.json"))

print(row.identity.purpose, row.comparison.restriction)
config = row.model.config
```

Version 2 adds `evidence.contextual_studies` and `evidence.calibration`.
An older export can be regenerated from the checkout. The runnable
`ImuConfig` format is unchanged. Loading a file checks its internal
consistency. Rerun `--check` in the checkout to compare against the
approved ledger and the advertised configurations.

### Adding a family or observation

1. Give the [family record](evidence/data/families.json) its exact catalog
   ID, purpose and complete device list. [FamilyResearch](intake.py)
   checks membership against the catalog. Each device needs a nominal model.

2. Enter each new canonical URL and digest once in the
   [edition inventory](evidence/data/editions.json). Check the archive or
   record its retrieval exception. The final check matches these pairs
   against the actual document uses, including unassigned studies.
   Declare contextual registers in the [manifest](manifest.json). Use
   `register_by` to select an explicit `matches` map, `models` map or
   exact catalog `aliases`. Source IDs are local to their register.
   [SourceRecord and EvidenceObservation](intake.py) retain the original
   citation, reading and conditions. A null match leaves the label available
   for research without assigning a model.

3. Add unit spellings and conversion rules once in [units.py](units.py).
   `NormalizedParameters` preserves the multiplier, offset and reported
   axis order. Unknown, descriptive and ambiguous inputs have no numeric
   result. The model input allowlist separately checks each quantity.
   Only a reviewed entry in the source cells selects a printed noise input.

4. Add calibration groups to [calibration.json](evidence/data/calibration.json).
   Name exact device and profile pairs in `applies_to`. Choose one origin
   per reading, either a literal, a published field or a register parameter
   with its source ID. The [sensitivity checks](../examples/studies/calibration.py)
   leave the selected configuration untouched.

5. Use the [fit replay](#reproduce-the-decision) to review any change to
   a pinned input. [ModelQualification](contracts.py) joins the decision,
   evidence and executable model before publication. A new PDF layout may
   need a capture adapter. A new performance grade using the same readings
   only needs an explicit assignment and its own model review.

## Find one IMU

Run these commands from the checkout with the package installed. They read
the saved evidence offline and leave both the models and the review untouched.

```sh
python -m research --list
python -m research hg1930ca50 --profile standard --flow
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

## Generated reports

The [manifest](manifest.json) separates durable datasets from exports.
Files under `data/` are evidence inputs. Files under `reviewed/` retain
fit decisions, residuals and selected numerical checks. The installed
package carries the accepted model documents and qualification records.
All other views below can be rebuilt in the ignored `artifacts/research/`
directory. No generated CSV or local PDF is a prerequisite for browsing.

```sh
# Recheck the fits with the development dependencies and write all 23 reports
python -m research --export

# Or request just one table on standard output
python -m research --csv ledger
python -m research --csv adis_window
```

### Source and decision tables

Under `evidence/`, use `sources.csv` for original URLs and backup status,
`ledger.csv` for decisions, `family_coverage.csv` for variant counts and
`scale_coverage.csv` for individual profiles. The `curve_limits.csv`,
`short_windows.csv` and `walk_times.csv` tables record whole-trace
checks, actual short-window comparisons and model crossover times.
`calibration.jsonl` records calibration evidence by device and channel.

### Curve and fit reports

Under `allan/`, `points.json` and `adis_edges.json` sample the same
archived ADIS strokes on different grids. `adis_window.csv` identifies
the 960 fit and check readings in the bounded comparison. The
`scores.csv`, `growth.csv`, `axis_sensitivity.csv`, `long_profiles.csv`
and `review.csv` tables cover the original screen, competing processes,
axis constraints, paired decisions and overall hardware comparison.
`coverage.jsonl` and `horizons.jsonl` retain model terms and time support.

### Diagnostic reports

Under `allan/`, `family_transfer.json`, `endpoint_checks.json`,
`hg1700_checks.json` and `stress_checks.json` include the full comparison
and replay details. `lidar/xsens_guides.json` records the Xsens guide
comparisons. The [selected checks](allan/reviewed/verification.json) and
[axis screens](allan/reviewed/axis_fits.json) stay in the repository so
a rerun can reveal changes in decisions or numerical behavior.

## Read or export the review tables

Run the Python modules from the repository root. The [manifest](manifest.json)
lists the file, its producer or checker, and whether the ledger pins its
digest. The optional `context_for` lists explicit device links for studies
without their own catalog keys. It has no effect on parameter selection.

All 18 Allan collections use the same [observation schema](captures.py).
The common index identifies method, document digest and extent, devices,
sensor, page, figure and unit. The `observation` object keeps the original
representation, including the differences between a table cell, a PDF stroke
and a pixel trace. The loader verifies the index against these observations.

```python
from research.captures import DATA, book

panels = book(DATA / "adis_paths.json")
for item in panels.records:
    print(item.devices, item.sensor, item.page, item.figure, item.unit)
```

### Add a reading without a new reader

Use one panel list for observations that share a method. The
[manifest](manifest.json) entries for `adis_paths`, `pulse_points` and
`related` declare their method and keep the original extraction tools.
For a new collection of transcribed cells, add an entry under `datasets`.

```json
{
  "allan.device_study": {
    "path": "allan/data/device_study.json",
    "owner": "research.captures",
    "ledger": true,
    "panel_method": "table"
  }
}
```

Prepare a list of readings. Each needs the live `url`, `edition`,
`sha256`, `locator`, test `condition`, `quantity`, `sensor` (`gyro` or
`accel`), `axes`, `unit` and an exact `devices` list. If only the family is
known, supply `family` and leave `devices` empty. Include page, figure,
coordinate frame and reading uncertainty wherever available.

| Method | Preserve |
| --- | --- |
| `table` | `printed` as the original text, including significant zeros |
| `trace` | Increasing `tau_s` and paired `values` in the printed units, with null for a gap |
| `path` | Original PDF `strokes` and the axis calibration |
| `pixels` | Original image `pixels` and the axis calibration |

Run `captures.propose(captures.DATA / "device_study.json", readings)`
after `from research import captures`. Review the proposed record and
copy it to the declared path. Link its digest in the
[recovery register](evidence/data/retrieval.json) with a checked backup
or explicit exception. The reader indexes the record as contextual
evidence. Only the separate SI and fit review can make it a model input.
The [round-trip test](../tests/test_ingestion.py) exercises this path
using a published ADIS16470 table cell.

### Review the generated tables

Three wide tables share a [JSON Lines reader](tables.py). Each line records one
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
   separately from changes to transcriptions. Generators for the reviewed
   fits, scenarios, qualification index and imported register write to
   `artifacts/research/proposed/`. Inspect each proposal before copying
   just the accepted file into the corresponding reviewed location.

4. [Reproduce the decision](#reproduce-the-decision) and inspect the
   proposal before replacing a reviewed snapshot. Run
   `python -m research.allan.ledger --refit` and
   `python -m pytest tests/test_ingestion.py tests/test_research_records.py tests/test_research_index.py`.
   A new catalog plugin can supply a model without inheriting a review.

## Where are the transcriptions?

Keep the numerical evidence in the repository. Retain external PDFs and
images by URL, archive status and document digest in [sources.csv](#source-and-decision-tables).
A recovery link alone does not count as a verified copy.

| Material | Recorded evidence |
| --- | --- |
| Analog Devices Allan figures | [Numerical paths](allan/data/adis_paths.json), [original samples](#curve-and-fit-reports), [endpoints](#curve-and-fit-reports) and [ADIS16475/77 check readings](#curve-and-fit-reports) |
| SBG Pulse figures | [Mean readings and pixel coordinates](allan/data/pulse_points.json), [axis assignments](allan/data/pulse_axes.json) and [additional readings](allan/data/supplement.json) |
| Other device and family figures | [Repeat studies](allan/data/replication.json), [family readings](allan/data/related.json), [BMI088](allan/data/bmi088.json), [ICM-20948](allan/data/icm20948.json) and [MTi-630](lidar/data/xsens_measured_figure_digitized.csv) |
| Additional readings | [BMI085 wavelet plots](allan/data/bmi085.json), [Oxford accelerometer paths](allan/data/bmi085_oxford.json), [fitted guide coordinates](allan/data/bmi085_guides.json), [Kos iPhone 4 points](allan/data/iphone4_kos.json) |
| Two levels of coverage | [By group](#source-and-decision-tables), [by profile](#source-and-decision-tables), [extrapolation study](allan/docs/stress.md) and [per-axis diagnostics](#diagnostic-reports) |
| Bias timing | [Stationary variance test](allan/docs/horizon.md#sensitivity-to-the-assumed-time-scale), [walk transition times](#source-and-decision-tables) and [calculation](allan/docs/horizon.md#when-a-bias-walk-becomes-important) |
| Readings from 0.1 to 1 s | [All trace comparisons](#source-and-decision-tables), [Pulse column visibility](allan/data/pulse_columns.json) and [interpretation](allan/docs/stress.md#short-time-figure-check) |
| Limits of the fit | [Whole-trace checks](#source-and-decision-tables), [Pulse-80 pixels](allan/data/pulse_interleaved.json), [boundary-error trial](#diagnostic-reports), [IILABS fit coordinates](lidar/data/xsens_guides.json) and [axis results](#diagnostic-reports) |
| Temperature calibration | [HG5700AA01 residual markers](evidence/data/yu_2023.json), [study conditions](evidence/README.md#hg5700aa01-at-different-temperatures) and [PDF checks](evidence/ipnt.py) |
| Printed coefficient tables | [146 source cells](allan/data/coefficients.json), [HG1700 study comparison](#diagnostic-reports) and [reproduction](allan/docs/stress.md#hg1700-acceleration-walk) |
| External simulation choices | [Values and locations](allan/data/simulation_inputs.json), [HG9900 sensitivity](allan/docs/stress.md#hg9900-correlation-time) and [reader](allan/capture/simulation_sources.py) |
| Scalar specifications | [Source cells](../src/imu_error_model/qualification/source_cells.json), [research register](evidence/data/register.json), [phones](evidence/data/iphone.json) and [LiDAR](lidar/data/register.json) |
| Use in the model | [Decisions](#source-and-decision-tables), [original fits](allan/reviewed/fits.json), [candidate comparisons](allan/reviewed/growth.json) and [sensitivity diagnostics](#diagnostic-reports) |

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
recording and two hours of operation pose different questions. Among the ten experimental fits, only the two
Pulse-80 variants pass the current two-channel comparison at
7,200 s. They share the same figures. See the [time-scale review](../examples/imu_profiles/scale-review.md)
for the remaining restrictions.

### Which configuration can I use for a longer run?

Run `python -m research --check` for the catalog totals and
`python -m research --bundle` for the two CSV files below. Each review
recomputes the native-grid additive projections for every saved run and
stress example. Both the original and alternative integrated standard
deviations must agree with the stored XYZ values under the existing
[native-grid roundoff budget](allan/validation/replay.py), with zero absolute
tolerance. The relative tolerance accounts for sample interval and
stationary correlation time separately for each configuration. A mismatched noise covariance declaration,
sample period, duration grid or configuration digest stops publication.

**Start with run-use.csv.** Look up the device and profile together. The
short basis, donor, conditions, archive counts, parameter draw seed and
one-second check describe the selected profile. The longer-run decision
asks whether a single configuration includes time-varying bias on all
six axes when evaluated at 24 hours. Drift, bias walk and finite flicker
count. Constant startup offsets affect accumulation but cancel in Allan
differences. The decision measures model contents, never physical accuracy.

| Use | Offerings | Interpretation |
| --- | ---: | --- |
| Configured dynamics | 49 | Slow terms are active. Check for assumptions, component transfers and borrowed inputs. |
| Opt-in sensitivity only | 77 | A separate configuration covers all axes. Read its warning and examine any white-noise change before comparing. |
| Noise isolation only | 32 | Follow the separate same-device nominal profile for longer-run choices. Its coefficients may differ. |
| Incomplete dynamics | 1 | MTi-630 acceleration X stays white-only in the existing stress case. See the [separate sensitivity experiment](lidar/README.md#acceleration-x-sensitivity). |
| Reference only | 2 | Software or educational reference, with no physical duration claim. |

**Then inspect run-windows.csv.** Filter by the same identity, profile,
role and axis. The 4,794 rows separate native-grid additive Allan deviation
from accumulated angle or velocity standard deviation at 1 second, 2 hours
and 24 hours. The two bounded cases stop at 2 hours. Elapsed time and
averaging time are separate questions even at the same numerical value.
Neither is the recording length. The integration assumes stationary input
at reference temperature, before clipping and quantization. This calculation
omits navigation feedback and deterministic error accumulation.

The source ratios use the existing continuous additive comparison at the
exact reading or both adjacent readings. Gaps stay open. Each six-axis
agreement requires six named, non-provisional, locally close axes without
sensitive endpoints. Blank cells can mean missing coverage. Check the
individual rows and the separate repeated studies before interpreting a
match. At 7,200 seconds, no configured offering passes this check. Seven
run scenarios (four replays, one component and two experimental cases)
and six figure stress cases do. At 86,400 seconds no role passes. These
are retrospective comparisons including shared and training figures.
They cannot qualify a two-hour or day-long physical run.

### Four-device study from 2 to 24 hours

Run `python -m research.long_runs` to create
`artifacts/catalog-review/long-runs.zip`. Extract the archive and open
`README.md` for comparisons at 2, 4, 8, 12 and 24 hours. Each linked
configuration loads with `imu_error_model.load_profile_document`. Use
the evidence file alongside it. The archive covers HG9900, HG1700AG58,
Pulse-40 V2 and Caterpillar 596-7347, including their existing opt-in
scenarios. These are extrapolations throughout the requested window.

The [generator](long_runs.py) checks the analytical additive results
against 512 seeded paths per channel and duration. It aggregates the
native discrete transitions with persistent bias state across 16 adjacent
windows. The Allan calculation uses all 16 windows. Accumulation uses
only the first. The comparison excludes clipping, quantization, motion,
temperature variation and navigation feedback.

Use `windows.csv` to inspect each contribution to accumulated variance.
Removing startup variance also removes any initial drift that the
persistence case moved to startup. This diagnostic isolates the model
terms. It cannot predict residuals after a real calibration.

### Can a change of time units reconcile the HG4930 study?

Assume the printed coordinate x corresponds to τ = c x seconds, with a
single positive conversion c. Apply the uninflated N and K from Luong
Table 6.3 conditionally to each axis. At a digitized deviation y, each
independent variance contribution must fit within y². White noise requires
c ≥ N²/(x y²). Bias walk requires c ≤ 3 y²/(x K²). Additional independent
positive contributions cannot repair an empty intersection.

| Trace | Largest lower limit (µs per unit) | Smallest upper limit (µs per unit) |
| --- | ---: | ---: |
| Gyro X | 79.23 | 13.11 |
| Gyro Y | 62.64 | 25.87 |
| Gyro Z | 47.68 | 101.53 |
| Acceleration X | 186.12 | 80.00 |
| Acceleration Y | 231.45 | 66.71 |
| Acceleration Z | 80.70 | 49.88 |

Five traces exclude an exact match even if allowed separate conversions.
Gyro Z passes this necessary test alone. If every point can differ by d
decades in deviation, each bound relaxes by a factor of 10^(2d). For
gyro X, at least one discrepancy must therefore reach log10(79.23/13.11)/4
or about 0.195 decades. This is a lower bound on the **peak** discrepancy
at the retained centers. It is distinct from the RMS tests below.

The table does not assign N and K to individual axes. These tests concern
expected deviations, while the figure contains finite estimates with
unknown uncertainty. Retain the points in printed coordinates. Reopen
time calibration with an identified stream, unit and coefficient mapping.
For HG5700AA01 the [temperature contrasts](evidence/README.md#what-the-bias-residuals-can-test)
exceed the opposed two-pixel shifts on all six axes. Both configurations
omit deterministic thermal bias. Testing the assumed 300 s gyro and
250 s acceleration correlations still requires time-ordered residuals.

### Recheck withheld fits

Run the offline diagnostic from the repository root after intake acceptance.

```sh
python -m research.allan.validation.remaining > remaining.json
```

The review ZIP includes the same output at `artifacts/catalog-scales/remaining.json`.
The JSON preserves the limiting HG4930 points, HG5700AA01 contrasts and
the source, thresholds, coefficients and errors for every withheld case.
Use the saved growth fits for white alone (W) or white plus combinations
of finite flicker (F), Gauss–Markov bias (G) and bias walk (R). All eight
keep the selected white input. Each channel uses its own digitized grid.

- `passes` applies the existing alternating-point, final-quarter and
  per-axis late-window checks. The last quarter uses a separate fit to
  the first three quarters. The late check uses available readings from
  300 to 7,200 seconds. These checks overlap and reuse the same source.

- `improves_simple` applies the additional FR selection rule retrospectively
  to other combinations. Alternating log RMS must fall below 80% of the
  best W, F, G or R result and below 0.15 decades. Final-quarter log RMS
  must be no worse than the best simple result and at most 0.15 decades.
  This diagnostic leaves the original selection rule unchanged.

Of 14 withheld devices, 12 lack a passing combination on at least one
channel even before the additional comparison. ADIS16577-2 and -3 share
one accelerometer plot (Rev. 0, p. 13, Figure 23 at 25 °C). GR reduces
final-quarter RMS from 0.359 for F to 0.018 decades. Its alternating RMS
of 0.0516 misses the 0.0497 threshold set by G. FR and FGR also miss
that threshold. Keep both cases withheld. The shared drawing supplies
one comparison, and selecting among eight candidates on that drawing
cannot provide independent validation.

## Choosing a model

Use the [group register](#source-and-decision-tables) to count hardware once.
Use the [profile register](#source-and-decision-tables) to choose an input and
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

### Seeded model selection

The [catalog](../docs/catalog.md) advertises a parameter distribution
only on devices with `supports_sampling`. Check the offering's
`requires_seed` separately from the simulation seed. The eight current
parameter draws explore assumed uncertainty in machine-control models.
They do not establish a measured distribution of production units.

```python
from imu_error_model import catalog
import numpy as np

device = catalog["trimble_gs520"]
examples = device.sample(3, seed=28)
selected = device.resolve("stochastic", seed=117)
model = device.create("stochastic", seed=117, rng=np.random.default_rng(54))
```

The first seed produces three repeatable parameter sets. The second
selects the catalog's example draw. The generator controls measurement
noise for that draw. Keep typical and standard limits as separate
conditions unless there is an explicit basis for a sampling distribution.

### Compare a bounded fit with a stress case

```python
from imu_error_model.qualification import model_coverage, run_scenario, stress_case

print(model_coverage("ADIS16477-2").short_check)
print(run_scenario("ADIS16477-2").allan_window_s)
case = stress_case("ADIS16477-2")
print(case.warning, case.traces[0].tail_rms_decades)
print(case.examples[-1].seconds, case.examples[-1].scenario_gyro_rad)
```

Run `python -m research.allan.validation.closeout` to regenerate both coverage CSVs
and the [whole-trace checks](#source-and-decision-tables) after a reviewed change. Run `python -m research.allan.ledger --refit`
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
| Primary figures | [Page, crop and plot coordinates](allan/data/clips.json), [Analog Devices](#curve-and-fit-reports), [Pulse](allan/data/pulse_points.json) and [independent plot checks](allan/data/pulse_checks.json) |
| Original stationary fit | [Inputs, fitted parameters and simulations](allan/reviewed/fits.json) and [scores](#curve-and-fit-reports) |
| Competing processes | [Candidate coefficients](#curve-and-fit-reports), [curves and sensitivity](allan/reviewed/growth.json), [paired decisions by axis](#curve-and-fit-reports) and [screening rules](allan/docs/horizon.md) |
| Secondary checks | [Repeat studies](allan/data/replication.json), [Xsens diagnostics](lidar/reviewed/xsens_screen.csv), [transfer checks](allan/models/transfer.py) and [forward prediction](allan/models/forecast.py) |
| Unassigned studies | [Honeywell plots](allan/data/related.json) and [family reader](../examples/catalog/family_studies.py). Keep the unknown suffix explicit. |
| Time support | [Per-profile and sensor register](#curve-and-fit-reports) and [packaged readings](../src/imu_error_model/qualification/figures.json) |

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
and revision. To accept a reviewed change, replace only the packaged
`src/imu_error_model/qualification/ledger.json` with the proposed version.
The two CSVs are for comparing decisions and source links.
Run the read-only check again. The regular test suite checks this snapshot.
Recreating the website alone cannot mark a decision complete.

## Archive coverage

On 26 December 2026 all 92 [source records](#source-and-decision-tables) had a
SHA-256 digest. The records refer to 87 distinct byte sequences. A URL can point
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

- **One** SITECH France catalog has a complete live PDF and a partial
  archive. The first 5 MiB match and include the GS520 report rate on
  page 4. Only the live PDF can restore this edition. The separate
  GS520 specification sheet has byte-matched archives from both
  Northern California and Japan.

- **One** Oxford thesis capture ends after 46,349,618 bytes. Its digest
  covers this prefix alone. On 26 December the embedded archive replay
  reproduced Figure 2.5 on PDF page 31 (printed p. 22), including the
  acceleration traces and fitted guide markers. The [extractor](allan/capture/additional_figures.py)
  recovers the original page object in memory. Use `verified_prefix_archive`
  and `prefix_bytes` in the source register to distinguish this result
  from recovery of a complete publication.

The two [MTi-630 plots](lidar/README.md#xsens-mti-630-consistency-check)
now have exact replays of the original IILABS images. The repository
commit and the archived Xsens family datasheet remain separate references.

For the five Pulse specification pages and HG9900 the checksum identifies
the raw archived HTML used to recheck the selected values. A fresh live page
can contain different markup. For the HG4930 study we retain the source,
table and [164 readings from Figure 6.16(a)](evidence/README.md#hg4930-late-rise).
The horizontal scale has no explicit time unit. The figure lacks a
grade assignment and contributes no fitted parameters.

When reviewing a new capture, retrieve the complete file and compare the
SHA-256 with the reviewed input. Record a differing edition separately.
The ledger check rejects a source without an archive or an explicit exception.
It checks the saved evidence offline. It does not poll archive availability.

## Retrieve a source

Keep the numerical evidence, source identities and reproduction code in Git.
Keep downloads, cropped images and review bundles outside Git. The static
catalog and Python readers work without the binaries.

Check the ignored cache and existing downloads by digest. Use the catalog
ID from `--list` to restrict retrieval to a device's source register.
Without flags, the first command is read-only. Use `--cache-local` to
copy only matching files from any supplied downloads, even if they were
renamed. Use `--fetch` to fill gaps from the network after local matches.

```sh
python -m research.recovery
python -m research.recovery --device ADIS16470 --local /path/to/downloads --cache-local
python -m research.recovery --device hg5700aa01 --fetch
```

The [recovery tool](recovery.py) tries byte-matched archives, live
links and registered alternatives. For a public attachment it can
follow the registered link from its publisher's page in the same session.
It saves verified files in `artifacts/source-pdfs`, `source-images`,
`source-pages` or `source-files` and leaves a different cached edition
untouched. A missing complete file gives a nonzero exit. The partial Oxford
capture is excluded. A local match alone does not demonstrate that a
separate backup is available.

### Replay the source readings

When reviewing the whole register, use the optional source tools with
PyMuPDF and Pillow. The final command runs offline, with no changes to
the accepted records, pending proposals or website.

```sh
python -m research.recovery --local /path/to/downloads --fetch
python -m research.recovery --prefixes --fetch
python -m research.allan.capture
```

The [replay](allan/capture/__main__.py) checks condition anchors, table
cells, HTML literals, author values, thermal markers and reproducible
figure extractions against the reviewed readings. It takes calibration,
units and product assignments from the review. A matching stroke cannot
verify the interpretation of its label. Check hand readings and source
conditions separately. The optional `--prefixes` command stores verified
fragments as `.part` files under `artifacts/source-prefixes`. Replay
checks the Oxford fragment when present and reports a skip otherwise.
To check a separately obtained Oxford file, pass `--oxford FILE`. Only
the recorded prefix is checked.

For a single source, use the reader listed in the [manifest](manifest.json).
For instance, `python -m research.allan.capture.tabulated --sources artifacts`
checks the printed study tables. Readers that accept the recovered cache
also accept their original filenames and reject a different edition.

### Check an individual source

1. Use the live URL or an `exact_archives` link in [sources.csv](#source-and-decision-tables).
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
   `python -m research.allan.capture.cells --sources DIRECTORY ...`.
   Use `--html DIRECTORY ...` for original web pages and `--m3dgr FILE`
   for the pinned author file. The HTML check verifies each literal at its
   zero-based byte offset. Table and row numbers start at one. These optional
   byte checks require the referenced editions. The portable
   [review bundle builder](allan/package_review.py) includes text and
   numerical results with checksums, and excludes original binaries.
   Its reading guides retain local links to the accompanying data, paper
   sources and example code. The builder verifies those file links inside
   the archive before replacing a previous snapshot.
