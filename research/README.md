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

See [the stage-four growth check](#stage-four--check-long-run-coverage) before proposing a model.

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
observations.

The lock normally fingerprints recalculated diagnostics to 12 significant
digits. A rounding difference in a decay factor can accumulate over millions
of native samples. For this reason the lock uses seven significant digits
for the two-hour walk anchor and the resulting walk and growth projections.
Perturbing the decay factor by one floating-point step in either direction
changed these calculations by up to about five parts in ten billion.
Releasing the slowest flicker mode also recalculates three amplitudes from
the same calibration. The lock uses ten significant digits for those derived
flicker, startup and walk coefficients. This rounding applies only to the
fingerprint.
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
   Check the [archive work list](#archive-work-list) for every citation,
   including component donors, optional studies and unassigned documents.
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

For the optional experimental overlays, regenerate `python -m research.allan.long_profiles`
before building the catalog after a change to the horizon simulation, fit
generator or reviewed growth study. The builder warns and omits stale curves.
An existing profile remains usable without this optional report.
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
Use each document's own sample period. The BMI088 and ICM-20948 chip
controls use 200 Hz. Their short-window board studies use 100 Hz. The
[BMI088 board profile](lidar/README.md#bmi088-board-study) also uses 100 Hz.
The device page opens on that profile. Python retains the chip default.

## Check every model from two hours through one day

From the checkout with the research dependencies installed, run
`python -m research.characterization`. This offline check first verifies
the accepted intake and exact configuration of every advertised profile,
including the saved draw for each stochastic profile. It writes to
`artifacts/research/characterization/` and packages just those results in
`artifacts/research/characterization.zip`. Start with the enclosed
`README.md`. Running the report leaves the catalog selections unchanged.

1. **Find the evidence.** Start with `offerings.csv`. Look up the exact
   device and profile in `archive_register.csv`. Unresolved retrievals
   remain in `archive_needed.csv`. The `--flow` command above exposes
   source rows, normalization, contexts and the resolved configuration.

2. **Check the comparison.** Use `figures.csv` for source hashes, recording
   durations and actual agreement intervals. The configured and optional
   columns in `offerings.csv` count axes separately at 2, 4, 8, 12 and 24 h
   of Allan averaging. Inspect `replay.csv` for the exact neighboring
   readings and observed/model ratios. A ratio above one means the model
   is low. Each axis retains the existing 0.15-decade screen, reading
   allowance, gap checks and scenario limits. An unnamed axis cannot
   qualify three separate axes. A missing match, a provisional trace and
   a numerical disagreement require different follow-up.

3. **Verify the calculation.** Each block check draws 512 independent
   paths of 16 consecutive native-grid averages using the configured
   additive transitions. Compare ensemble RMS with analytical deviation
   and first-integral standard deviation in SI. The integral uses the
   first block, including startup bias. The Allan estimate uses adjacent
   differences across the full simulated record. These checks exclude
   clipping and rounding. The regression tolerance uses the existing
   Gaussian variance check in [the horizon generator](../examples/qualification/horizon.py).

4. **Decide what remains open.** If the calculation fails, resolve it
   before interpreting residuals. If a matched figure disagrees, check
   conditions and normalization, then compare each predeclared alternative
   on the same readings. Do not pick a different model for each axis or
   duration. A local match cannot establish elapsed-time accuracy. Leave
   `physical_run_limit_s` empty until independent physical runs support it.
   Reference profiles have no hardware claim.

### Choosing the catalog default

The [selection rule](../examples/catalog/recommendations.py) reads the
hash-checked 25 °C path reviews. A candidate must have a runnable
document, pass the full trace and direction checks and reduce late
logarithmic RMS error on every printed axis of both channels. The
review must match the original source, axes and output period. Reject
provisional readings, incomplete devices and sensitivity-only cases.
Compare the entire configuration with the original. Never combine the
best elements of unrelated experiments.

The offline catalog offers the qualifying document as `figure_fit`.
Use `recommendation(device)` from `examples.catalog.recommendations` in
a checkout to access its loaded profile, source review and scope. A
return value of `None` leaves the existing selection in place. This is a
recommendation for reproducing the figure. It does not pass the physical
duration gate. The ADIS16470 figure has no named axis and independent
gyro recordings disagree. The catalog retains that discrepancy even
when the manufacturer curve is reproduced closely.

Where the study authors supply their own model, the device page opens
that profile for comparison with their experiment. For example,
[`bmi088/huang_experimental`](lidar/README.md#bmi088-board-study) uses the
100 Hz board coefficients. The Python default and the Livox component
proxies retain the original 200 Hz chip assumptions. Both registered
profiles appear in the census.

Explicit `nominal` links retain the original profile. Extended sensitivity
scenarios retain their own documents and assumptions. Optional overlays
never change a projection. Use the profile selector to change the model
for the whole page. The research census still counts the original
profiles separately from the experimental recommendations.

### What the two-hour figure fits can predict

A fit can follow the late bend of a published curve and still miss that
bend when calibrated on earlier readings. The [comparison](allan/validation/tails.py)
asks both questions on the same source. The earlier calibration holds
the white coefficient fixed and refits the slow terms using readings
through one quarter of the final averaging time. A separate physical
record would be needed to test another unit.

The original two-hour screen found 39 profiles on 22 devices with at
least one clear underestimate. The 22 nominal and 17 density-based
profiles share some figures. Count each model, channel and axis once.
Of the 234 checks, 216 were low. The remaining 18 lacked a matching
two-hour interval. The table follows the 216 low checks only.

| At τ = 7,200 s | Fit including late data | Earlier calibration |
| --- | ---: | ---: |
| Close | 206 | 65 |
| Below the readings | 0 | 87 |
| Above the readings | 0 | 4 |
| Borderline | 4 | 54 |
| Outside the fitted interval | 6 | 6 |

Of the 206 close matches, 146 use nearby readings. The other 60 use
the intersection of the PDF stroke with the upper boundary at 7,200 s,
interpolated along the line in plot coordinates. These supply no evidence
past the boundary. The four borderline checks are ADIS16477-1 gyro X
and Y under two profile selections. The six excluded checks are BMI088.

Use `underprediction.csv` to find one six-axis comparison per device.
In `tail_axes.csv`, inspect the source, limits and ratio of observed to
predicted deviation. The median late RMS across the 216 low checks
fell from 0.954 to 0.024 log₁₀ decades. Both scores use the same samples
from 300 s to the end of each screened interval, one per occupied
quarter decade. BMI088 contributes only within its shorter interval.
`tail_points.csv` retains the individual SI readings and the original,
fitted and earlier predictions where available.

A single figure model can be compared with two different specification
profiles. Fifteen nominal profiles keep all six white coefficients.
Five ADIS1647x fits and both board studies use coefficients from the
short-time portion of their respective figures. All 17 `band_density`
comparisons also change at least one white coefficient. For these
24 comparisons, the RMS change includes both the new white input and
the fitted bias terms. Check `white_ratio` in `tail_axes.csv` for the
fitted coefficient divided by the selected profile's coefficient.

To isolate the cause, compare four calculations on the same samples.
The middle two rows are diagnostics. They do not create new profiles.

| White coefficient | Time-varying bias | Median late RMS on the 216 low checks (decades) |
| --- | --- | ---: |
| Original | None | 0.954 |
| Figure model | None | 1.023 |
| Original | Figure model | 0.023 |
| Figure model | Figure model | 0.024 |

Adding bias terms with the original white input lowered late RMS on
every axis. But on 77 of 234 axes that combination still missed the
0.15-decade screen somewhere within the full sampled interval. Check
`original_white_fit_bias_worst_s` for that location. The short-time
coefficient matters when reproducing the whole figure.

The [long-window review](allan/models/long_window.py) keeps nominal
white and startup inputs for the 25 °C ADIS comparisons. Alongside
the original fourth-power loss, the [peak-error check](allan/models/peak.py)
minimizes the largest multiplicative discrepancy. At each candidate
correlation time it bounds both the variance ratio and its reciprocal,
with nonnegative contributions. The dense path fit uses alternate
vertices and the final point to capture bends between bin centers.
The sparse fit uses quarter decades and the last pair. An unbounded
walk requires a resolved rise. Added terms must correct a screening
failure or reduce peak error by 20% per extra term. Check the entire
retained path against the 0.15-decade limit and the late direction.

- ADIS16505-1/-2/-3, ADIS16507-1 and ADIS16577-2 now meet the
  [figure selection rule](#choosing-the-catalog-default). In each
  case at least one gyro axis misses or approaches the screening
  limit when the late interval is withheld.

- ADIS16477-1 keeps the rejected 0.1–7,200 s review. A separate
  comparison starts at 1 s and includes a resolved bend near 5,182 s.
  Its restricted scope and borderline margins keep it optional.

- The ADIS16575-2 and ADIS16576-2 acceleration traces and ADIS16577-3
  gyro trace end before two hours. Pulse-80 and Pulse-80 OEM share a
  source. Their gyro comparisons omit unresolved data below 10 s.

- BMI088 and ICM-20948 retain their 200 Hz component models. The
  optional 100 Hz board fits use each study's own short-time white
  estimate and stop within a tenth of the recording. The last eligible
  readings are about 3,528 s and 23,042 s respectively. Both fits
  conflict with other units in `secondary.csv`. These retrospective fits
  are separate from the BMI088 study authors' published coefficients.
  `bmi088.csv` compares both registered profiles at all 291 Figure 9 points.
  `bmi088_records.csv` measures finite-record scatter for two estimator
  strides across 4,096 simulated 12 h records per sensor.
  `bmi088_residuals.csv` tests extra stationary terms with the authors'
  noise and bias walk fixed. `curve_shapes.csv` reports the modeled minima
  or continued decline on each axis of each profile and long-run alternative.

Run `python -m research.allan.models.long_window` with the source files
available to regenerate the proposal under `artifacts/research/proposed/`.
The report reads the [reviewed results](allan/reviewed/long_window.json).
In the archive, `long_window.json` retains rejected trials.
`tail_fits.json` gives the selected parameters and withheld checks, and
`tail_simulations.json` compares each document in `models/` against
512 simulated paths of 16 consecutive blocks per scale.

### Checking later readings

The [continuation check](allan/validation/continuation.py) records the
frozen figure model first. In `later_readings.csv`, only
`in_fit_ratio` uses a pair of readings within the model interval.
`extrapolation_ratio` tests the unchanged model outside that interval.
Each ratio is the reading divided by the prediction. A blank entry
means no corresponding comparison. An edge flag means that uncertainty
in the plotted endpoint can change whether the requested time is covered.

Only the 100 Hz ICM-20948 board study supplies an in-interval comparison
at four hours with these frozen fits. No original figure fit in this
group includes eight hours. The ICM-20948 board has later observations,
but at 24 hours the extrapolated model is high on four axes. The recording
is too short for that averaging time under the study's one-tenth rule.

For ADIS devices, some PDF strokes run past the earlier 7,200 or
10,000 s fit limit. The four-hour study requires all three traces in
a channel to reach 14,400 s. It keeps the white coefficient, sampling
rate, startup settings and deterministic terms fixed. It repeats the
peak-error fit on the stored path coordinates and separately reserves
the final 0.1 decade. The forecast uses only coordinates through the
shortest axis endpoint divided by 10<sup>0.1</sup>. No interpolated cutoff value
can bring a later ordinate into training.

Of 69 device-axis paths, 21 exceeded 0.15 decades beyond the original
fit. All 69 central lines passed after fitting through their ends.
Thirteen forecasts missed the reserved interval. Some devices share
a panel. These counts describe plotted paths, not independent tests.

Use `four_hour.csv` for decisions and `four_hour.json` for the inputs,
withheld coordinates, residuals and ensemble checks. A new comparison
requires a previous miss and six passing axes, including the forecast.
ADIS16475-1 and ADIS16475-2 meet that criterion. Their shared
accelerometer X endpoint is 1.98 times the previous prediction and
1.05 times the revised one. ADIS16475-1 gyro X is sensitive to reading
precision. ADIS16501, all three ADIS16505 variants and ADIS16507-2
fail the forecast on at least one axis. Their earlier, shorter
comparisons remain separate. No result here extends a physical
run-duration qualification.

### Honeywell study checks

The 54 Honeywell profiles span 30 devices. Nine profiles include
time-varying bias on all six axes, nine isolate noise and 36 depend on
optional scenarios for six-axis dynamics. None has a grade-matched
Allan trace covering the requested hours. The
[family studies](allan/reviewed/sparse_figures.json) remain separate
from grade assignments.

Open `honeywell.md` in the characterization archive for the selected
and extended X-axis angle and velocity spreads after two and 24 hours.
Each link opens an inactive model document for that grade and condition.

In `honeywell.csv`, the 30 nominal profiles and 15 condition-specific
profiles each have one six-axis [growth comparison](allan/docs/stress.md#honeywell-growth-comparisons).
The nine noise controls retain their narrower purpose. In
`honeywell_axes.csv`, compare the Allan columns at averaging time τ
with the integral columns at elapsed time T. Both use SI units.

For HG1700AG58 gyro X at two hours, the extended model lowers Allan
deviation from 0.217 to 0.125 °/h while raising accumulated angle
standard deviation from 1.48° to 2.02°. Its persistent initial offset
cancels in the former statistic and integrates throughout the run.
The `other_` columns test a separate assumption on HG1700 and the
nine factory-fresh HG4930 profiles. These alternatives illustrate
sensitivity to the choice of dynamics and supply no error bound.

Use `secondary.csv` to inspect checks against other studies. Where
mounting is unknown, the minimum and maximum covariance eigenvalues
bound the variance along any fixed unit direction at each reading.
A conflict survives every possible direction and the reading allowance.
Overlap with that range cannot establish a common mounting, a grade
match or physical accuracy over a run.

Use `family_floors.csv` to check whether adding independent drift could
even reconcile the configured white noise with the study. The square
root of the smallest noise covariance eigenvalue divided by √τ gives
a lower bound on unfiltered white Allan deviation in any orientation.
Count a conflict only above 0.15 decades plus the reading allowance.
Hou conflicts with all five HG1700 grades at some readings. Yi conflicts
with AG60 and AG61. The FFI gyro readings conflict with five of six
HG1930 profiles. Check grade, filtering and spectral convention before
transferring any of these results to specific hardware. Passing this
necessary check alone cannot establish a match.

For HG1700, `cross_study.json` records both directions of a
[transfer check](allan/validation/family_transfer.py). Hou and Yi omit
the grade and mounting alignment. Pool XYZ equally within the training
study, with one effective coefficient per term. Use the same screened
samples as the sparse review, from 5 s through one tenth of the recording.
Fit nonnegative variance contributions with a fourth-power log loss.
Test white noise alone, optional finite-band flicker and a single
Gauss–Markov or bias walk contribution. Only test a walk if two axes
rise beyond the digitization allowance. Require a 20% loss-norm reduction
per additional amplitude. Score every withheld axis at its original
coordinates within the common training range. Compare frozen grade
baselines separately. Different units and preprocessing can change the
result even if a fitted curve looks convincing in one study.

| Training study | Sensor | Selected contribution beyond white | Training RMS | Other study RMS |
| --- | --- | --- | ---: | ---: |
| Hou | Gyroscope | None | 0.063 | 0.418 |
| Yi | Gyroscope | None | 0.102 | 0.396 |
| Hou | Accelerometer | Bias walk | 0.209 | 0.384 |
| Yi | Accelerometer | Gauss–Markov, about 405 s | 0.077 | 0.443 |

Errors are RMS log₁₀ deviation ratios. All four transfers fail the
pointwise screen. The common samples end by 567 s. No transfer identifies
a grade or establishes multihour behavior. HG1930 has only one eligible
family study, so this test has no second study to hold out.

For HG4930-CA51, the [integrator register](evidence/data/integrators.json)
preserves page 3 of Inertial Labs INS-DH-OEM revisions
1.8 and 1.9.
These repeat one specification. The 0.04 °/√h angular walk agrees
numerically with the nominal coefficient. The 0.03 m/s/√h velocity
walk is a maximum. The system ranges of ±240 °/s and ±15 g differ
from the configured ±400 °/s and ±20 g. The 25 °C stability and
over-temperature repeatability rows supply neither a correlation time
nor a startup distribution. Keep them as context for the named grade.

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

### Load the two configurations

Use `pair_file` in `index.csv` for a compact JSON export. Its digest
is `pair_sha256`. To reproduce the same file for one profile, run

```sh
python -m research sbg_pulse_40 --pair > artifacts/pulse-40.json
```

```python
import json
from pathlib import Path
from imu_error_model import ImuConfig

pair = json.loads(Path("artifacts/pulse-40.json").read_bytes())
selected = ImuConfig.model_validate(pair["selected"]["config"])
dt = pair["sample_period_s"]
print(pair["selected"]["restriction"], pair["time_support"]["physical_run_limit_s"])
if case := pair["extended"]:
    extended = ImuConfig.model_validate(case["config"])
    print(case["source"], case["warning"])
```

The selected configuration preserves the recorded parameter draw when
applicable. Use a separate random seed for a simulation. The alternative
tests sensitivity to continued bias growth and may also change the
white-noise input. Check `changes_white_input` before attributing a difference
to drift. The two estimates supply no upper or lower bounds. A null
`extended` means this profile has no such comparison. See
`separate_comparison_profile` to request a different profile explicitly.
Each source links back to the [archive work list](#archive-work-list)
by `source_key`. Check `roles` to distinguish the model inputs from the
other studies and alternatives discussed in the same record.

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
# Recheck the fits with the development dependencies and write all declared reports
python -m research --export

# Or request just one table on standard output
python -m research --csv ledger
python -m research --csv adis_window
```

### Source and decision tables

Under `evidence/`, use `sources.csv` for pinned sources,
[`archive_register.csv` and `archive_needed.csv`](#archive-work-list) for all citations and backup status,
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

All 22 characterization collections use the same [observation schema](captures.py).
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

### Keep records separate from calculations

Read each source at the boundary. Verify the digest, reject duplicate JSON
keys and validate the record before doing arithmetic. Use a frozen
[`Record`](records.py) with explicit units, checked defaults and named
fields. A missing time stays unknown. An unlabeled sensor trace stays
unlabeled. Keep maps for keys that vary by source, such as device IDs and
printed axis labels.

In Python, pass the `Digitization` returned by
[`stages.digitization()`](stages.py) to `stages.checkpoint(..., digitized=...)`
when exporting the same readings and receipt. The returned `Checkpoint`
holds a typed receipt for each completed stage. With `against`, the reader
validates the entire saved receipt before comparing the shared stages.
Use `model_dump(mode="json")` at the JSON boundary. For the intake lock,
[`acceptance.read()`](acceptance.py) returns an `IntakeLock` and
`acceptance.encode()` preserves its canonical file format.

For saved fits, load [`library()`](allan/models/reviewed.py) once per
review. Pass the selected `FitStudy` to the calculation. Its `interval`
and `reading_times` methods resolve the timing information for each axis.
Use `fits.export(device, study)` only when publishing the original review.
For new reports, keep the result as a typed record through the calculation
and name the columns at the [CSV boundary](run_export.py).

Test exact source digests, units, axis identity and lossless exports. For
simulations, compare a statistic with its analytical expectation or an
independent calculation. State how the sample size and estimator determine
the tolerance. A fixed seed makes a failure reproducible. It does not make
the rounded output of one run a physical specification. See the
[fit archive checks](../tests/test_reviewed_fits.py) and
[projection checks](../tests/test_catalog_projection.py).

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
| Scalar specifications | [Source cells](../packages/imu-catalog/src/imu_catalog/qualification/source_cells.json), [research register](evidence/data/register.json), [phones](evidence/data/iphone.json) and [LiDAR](lidar/data/register.json) |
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

The current scope is **162 offerings across 81 hardware identities and two
references**, with 324 sensor reviews. A decision is counted once per offering.

| Decision | Count | Interpretation |
| --- | ---: | --- |
| `experimental` | 10 | Both sensor screens passed. A separate `long-fit-v1` candidate is available. |
| `withheld` | 14 | At least one channel failed. The candidate and residuals remain inspectable. |
| `comparison_only` | 32 | A figure or independent panel permits comparison. Keep the selected profile unchanged. |
| `reported_fit` | 5 | The BMI088 board study, two iPhone profiles and two Livox profiles use coefficients reported by other researchers. |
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
`python -m research --bundle` for the three CSV files below. Each review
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
| Configured dynamics | 50 | Slow terms are active. Check for assumptions, component transfers and borrowed inputs. |
| Opt-in sensitivity only | 78 | A separate configuration covers all axes. Read its warning and examine any white-noise change before comparing. |
| Noise isolation only | 32 | Follow the separate same-device nominal profile for longer-run choices. Its coefficients may differ. |
| Reference only | 2 | Software or educational reference, with no physical duration claim. |

The original MTi-630 stress comparison still lacks acceleration X dynamics.
Its separate two-hour walk experiment now covers this omission. The
[other Xsens sensitivity study](lidar/README.md#acceleration-x-sensitivity)
remains independent.

**Check run-agreement.csv for primary evidence.** The 508 rows retain named
or unspecified axes, provisional readings and the absence of a primary
figure. The selected and extended columns list consecutive agreeing
readings, their last eligible comparison time and the ratio of observed
to predicted deviation. A final ratio can be outside an agreement interval.
The reading tolerance includes the source envelope and digitization
margin. Gaps, sensitive endpoints and an inadequate recording length break
the interval. These comparisons can reuse the evidence behind a fit.

**Then inspect run-windows.csv.** Filter by the same identity, profile,
role and axis. The 17,880 rows separate native-grid additive Allan deviation
from accumulated angle or velocity standard deviation at 1 s, 1 min,
10 min and 1, 2, 4, 8, 12 and 24 h. The two bounded cases stop at 2 hours. Elapsed time and
averaging time are separate questions even at the same numerical value.
Neither is the recording length. The integration assumes stationary input
at reference temperature, before clipping and quantization. This calculation
omits navigation feedback and deterministic error accumulation.

Compare `integral_sigma` with `known_startup_sigma`. The latter sets
the independent turn-on uncertainty to zero and retains the initial
drift draw. Check `independent_startup_basis` and
`startup_variance_fraction` before attributing growth to drift. The
[model guide](../docs/catalog.md#choose-a-model-and-check-its-limits)
also accepts a measured residual startup standard deviation.

The source ratios use the existing continuous additive comparison at the
exact reading or both adjacent readings. Gaps stay open. Each six-axis
agreement requires six named, non-provisional, locally close axes without
sensitive endpoints. Blank cells can mean missing coverage. Check the
individual rows and the separate repeated studies before interpreting a
match. At 7,200 seconds, no configured offering passes this check. Seven
run scenarios (four replays, one component and two experimental cases)
and six figure stress cases do. Two hypothetical walk comparisons
(ADIS16505-2 and ADIS16577-2) also pass the local check. Agreement at
their chosen crossover is not independent evidence for that setting.
At 86,400 seconds no role passes. These
are retrospective comparisons including shared and training figures.
They cannot qualify a two-hour or day-long physical run.

For a proposed parameter change, run `python -m research.prediction` with
the development dependencies. Use [the forecasting protocol](allan/docs/prediction.md)
to inspect errors in both directions, including predictions on later
readings and separate source groups. The report in
`artifacts/catalog-review/prediction/prediction.zip` keeps these
diagnostics separate from the locked intake and source archive.
Revisit the affected qualification if new evidence changes the decision.

The [independent recordings and ring-laser checks](allan/docs/independent.md)
test the same configurations on separately captured data. They preserve
unknown Honeywell grades, assess a possible step in the ADIS16475-2
recording and compare the magnitude of errors over 2–24 h under different
startup assumptions. Filter `field-checks.csv` by study and axis. Use
`ring-laser.csv` for generated results.

### Stage four — check long-run coverage

For each physical device, [qualification](contracts.py) checks the nominal
offering for one inactive alternative with a bias walk on **all six axes**
and accumulated results at 2, 4, 8, 12 and 24 hours. The same case must
cover every axis. A constant startup offset, positive stationary drift,
or six axes pooled from different models cannot satisfy this check.
Isolation profiles retain their own scope. References are exempt.
This is a requirement for an available engineering experiment. No slope
or range of elapsed physical accuracy is prescribed.

1. Check the normalized noise inputs and the measured or fitted intervals
   first. Preserve gaps, proxy status and any rejected fit.

2. Prefer existing reviewed cases. For the [Honeywell alternatives](allan/docs/stress.md#honeywell-growth-comparisons),
   retain the original grade and the donor limitations. When axes still lack
   walk, review the parent and opt in explicitly in [walk.py](../packages/imu-catalog/src/imu_catalog/qualification/walk.py).
   Never copy another grade's coefficients just to pass the check.

3. Run `python -m examples.qualification.growth` after intake acceptance.
   Inspect `artifacts/growth-checks.json` for ensemble and analytical results.
   The five averaging times use 16 adjacent native-grid blocks per path
   and 512 paths. Integration uses the first block only.

4. Inspect `six_axis_walk_cases` in the qualification receipt, index and
   run-use CSVs. Compare with the separate source-agreement and elapsed
   validation fields. Changes to an alternative reopen qualification.

The 28 explicit `walk_case` experiments retain the parent's coefficients.
Only missing axes receive an independent walk. For native period Δt and
n = round(7200 / Δt), its Allan variance is q² Δt (2n² + 1)/(6n).
Choose q so this equals the parent’s total Allan variance there. The
combined deviation at that point increases by √2. The 2 h setting comes
from the existing sensitivity analysis and the requested use window.
It is **not** a fitted onset, probability distribution or upper bound.
Don't use the experiment to qualify a measured duration.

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
The report pairs the configured model with the same six-axis growth
test used by the model guide. Its known-offset rows use
`known_startup_sigma` and retain initial drift. The separate diagnostic
`integral_sigma_without_startup` also removes any initial drift that
the persistence case moved to startup. Neither operation predicts
residuals after a real calibration.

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
a day. Fifteen additional Honeywell conditions have their own six-axis
growth comparison. The 27 additional sensitivity cases cover 25 devices, including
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
from imu_catalog import catalog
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
from imu_catalog.qualification import model_coverage, run_scenario, stress_case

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

The installed package includes the [versioned index](../packages/imu-catalog/src/imu_catalog/qualification/ledger.json),
printed values, source cells and analytical projections. Use the canonical
device name or a catalog alias. Use the profile ID of the offering being
reviewed. The experimental candidate belongs to the nominal review.

```python
from imu_catalog.qualification import load_evidence, load_ledger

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
| Published inputs | [Table cells](../packages/imu-catalog/src/imu_catalog/qualification/source_cells.json), [operating conditions](../packages/imu-catalog/src/imu_catalog/qualification/conditions.json), [original research](evidence/README.md) and [LiDAR studies](lidar/README.md) |
| Primary figures | [Page, crop and plot coordinates](allan/data/clips.json), [Analog Devices](#curve-and-fit-reports), [Pulse](allan/data/pulse_points.json) and [independent plot checks](allan/data/pulse_checks.json) |
| Original stationary fit | [Inputs, fitted parameters and simulations](allan/reviewed/fits.json) and [scores](#curve-and-fit-reports) |
| Competing processes | [Candidate coefficients](#curve-and-fit-reports), [curves and sensitivity](allan/reviewed/growth.json), [paired decisions by axis](#curve-and-fit-reports) and [screening rules](allan/docs/horizon.md) |
| Secondary checks | [Repeat studies](allan/data/replication.json), [Xsens diagnostics](lidar/reviewed/xsens_screen.csv), [transfer checks](allan/models/transfer.py) and [forward prediction](allan/models/forecast.py) |
| Unassigned studies | [Honeywell plots](allan/data/related.json) and [family reader](../examples/catalog/family_studies.py). Keep the unknown suffix explicit. |
| Time support | [Per-profile and sensor register](#curve-and-fit-reports) and [packaged readings](../packages/imu-catalog/src/imu_catalog/qualification/figures.json) |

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
`packages/imu-catalog/src/imu_catalog/qualification/ledger.json` with the proposed version.
The two CSVs are for comparing decisions and source links.
Run the read-only check again. The regular test suite checks this snapshot.
Recreating the website alone cannot mark a decision complete.

## Archive work list

Run these commands offline in a reviewed checkout. Both tables also ship
in the evidence and prediction bundles and in the catalog under
**Methodology → Catalog evidence → Source archive and open requests**.

```sh
python -m research --csv archive_needed > artifacts/archive_needed.csv
python -m research --csv archive_register > artifacts/archive_register.csv
```

On 28 December 2026 the register covered 228 records at 226 cited URLs.
It includes all 120 [pinned source records](#archive-coverage), the
catalog's hardware and relationship citations, documentation histories,
gallery references, optional scenarios and supplementary research.
A blank `devices` cell means the record has no assigned offering.
**39 records need follow-up**, including the 14
pinned retrieval exceptions, 22 supporting references and three unreviewed
IILABS recording leads. A missing archive can affect a contextual study
without affecting the configuration. The leads carry no model assignments.
Use `roles` to distinguish model inputs from related company or product information.

| Status | Records | What the backup preserves |
| --- | ---: | --- |
| `byte_match` | 110 | Archived bytes match the cited hash. |
| `dated_repository` | 15 | A recorded repository visit contains the pinned revision, path and bytes. |
| `render_match` | 2 | The reviewed pages match despite different file bytes. |
| `reviewed_capture` | 62 | A checked page, document or mirror for a citation without a pinned input digest. |
| `missing` | 26 | No suitable dated copy recorded. |
| `related_only` | 7 | A related page or different edition is available. |
| `partial` or `incomplete` | 4 | Only a fragment, truncated file or unusable page was recovered. |
| `content_only` | 2 | File bytes are recoverable without a confirmed dated repository path. |

Filter `scope` by `pinned`, `supporting` or `recording_lead` to choose
which requests to work on. Use `action` to filter outstanding rows. Follow `original_links` for
the cited pages, `context_links` for the publication or discussion and
`alternate_live` for other download routes.
`search_only` and `discovery_only` identify calendars, submission links or
requests redirected to a different timestamp. The generator never opens them.
For example, the Xsens MT1603P request for 26 December 2026 resolved to
5 December. Only the latter appears under matching captures.
A captured landing page, a partial
file and the wrong revision all leave the original request open. The same
URL can serve multiple revisions, as with the Pulse-40 and Pulse-80
brochures. Keep the URL **and** edition digest together when joining by
`source_key`.

For example, the 2024 NovAtel HG1900/HG1930 study capture stops at 1 MiB.
The 2016 replay at an older address matches all 1,571,768 bytes. Both
checks remain in the register. The recovered document closes the backup
request while the original hardware assignment stays unchanged.

For pinned documents, update the [recovery records](evidence/data/retrieval.json)
and retain earlier editions. For a supplementary check, add a
[receipt](evidence/data/backups.json) with the exact cited URL, retrieval
URL, SHA-256 of the observed response body, check date, outcome and
edition or limitation. For Wayback, check the unrewritten body with the
timestamp's `id_` form. Verify the document revision or the actual page
content as well as successful delivery. Record unsuccessful or partial
matches under their own digests. Rebuild the ledger and inspect the
[intake proposal](#accept-a-review) before publication. The register is
generated from those records, so a newly cited URL without a qualifying
copy appears on the list automatically.

## Archive coverage

On 28 December 2026 all 120 [source records](#source-and-decision-tables) had a
SHA-256 digest. The records refer to 115 distinct byte sequences. A URL can point
to several editions, and different URLs can recover the same bytes.
The [recovery records](evidence/data/retrieval.json) supplement the existing
[catalog checks](../examples/imu_profiles/archive_checks.json).
Filter the source register by `retrieval_exception` for the 14 entries
without a complete dated match. Of these, one is recoverable by content
hash alone.

- **90** records have a byte-matched Wayback archive, including all 14 original
  fitting sources. The Pulse-80 and Pulse-80 OEM analyses share one pair
  of images. The Pulse-40 V1 and V2 images and brochures remain distinct.

- **One** HG1930 brochure has an archive with matching text and rendered
  pages. Its PDF bytes differ.

- **18** [field study inputs](allan/docs/independent.md) use a pinned Git
  revision and an alternate live route. Software Heritage returned **16**
  matching files, **15** of which we traced from dated origin visits through
  snapshots, revisions and paths to the exact file hashes. These include all
  four numerical records. The Livox packet callback was recoverable by hash
  only. The output publisher and protocol still rely on live sources.
  Use `python -m research.software` for an explicit online recheck.

- **Five** public calibration comments have no confirmed replay. Each
  [reading](allan/data/boxi_sources.json) retains an issue permalink,
  update time and separate digests of the API response and comment body.
  An edit or even a reaction can change the complete response.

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
python -m research.recovery --backups --local /path/to/downloads --cache-local
```

`--backups` checks the hashes from supplementary receipts separately.
It skips incomplete responses and other editions. A match verifies
the saved content. Only an explicit `--fetch` can request missing bytes,
and cached copies are checked first. Archive availability can change.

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
cells, HTML literals, author values, thermal markers, Git calibrations and reproducible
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
