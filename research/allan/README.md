# Catalog model audit and Allan figure study

Run `python -m research.prediction` for the [forward and source-group tests](docs/prediction.md).
The review reports both low and high errors and keeps the original
engineering scenarios separate from predictions on withheld evidence.
The [field studies](docs/independent.md) in the same export test
the ring-laser assumptions and four Boxi sensor streams separately.

See the [axis-level agreement audit](docs/agreement.md) for residuals, held-out tests and the Pulse-40 startup interpretation.

Start with [what each time scale supports](../../examples/imu_profiles/scale-review.md) for the
full review, per-profile restrictions, external tests and source records.
The original manufacturer fit below uses a frozen set of 24 devices.
Use the [decision ledger](../README.md) to follow a specific offering from
its source to the paired screen, including candidates that were withheld.

The [coverage file](../README.md#curve-and-fit-reports) records the 162 existing profiles for
81 physical devices and two reference models. Each profile has separate
gyro and acceleration rows. The [score table](../README.md#curve-and-fit-reports) and
[fit data](reviewed/fits.json) describe additional experimental candidates.
They do not change the 160 physical-device profiles.

## Baselines and reference models

Use the [table reader or spreadsheet export](../README.md#read-or-export-the-review-tables)
to expand [coverage.jsonl](../README.md#curve-and-fit-reports). Filter by profile `nominal`
for every device and channel. For each baseline, both channels enable the same
subset of the five stochastic mechanisms. All 81 physical devices have white noise.
The following 20 also have turn-on bias and stationary Gauss–Markov drift.

- ADIS16470 also has a finite-band flicker bank.
- ICM-42688-P and the original SBG Pulse-40.
- Honeywell HG1700 AG58, AG59, AG60, AG61 and AG71, the three HG5700
  grades and HG9900.

- The five Caterpillar assemblies, Trimble EC520, GS510 and GS520 use
  estimates that do not independently verify the hardware dynamics.

The other 61 have only white noise among these five mechanisms.
No physical baseline enables a free bias walk. The ideal reference has none
of the five. The human reference has white noise,
startup spread and stationary drift. The synthetic gyro in the
Methodology guide enables all five and is separate from catalog hardware.
Its configuration is available under **Figure data and controls**.

The iPhone 4 and 13 Pro use the [study interpretations](../evidence/README.md#phone-studies).
The 13 Pro has an optional scalar bias walk on each axis.
The iPhone XR isolates the reported per-axis white coefficients
in its baseline. Its optional `bias_walk` study interprets the reported K
coefficients as independent bias diffusion. The reported instability B
does not establish a flicker band or a stationary correlation time.

### Human vestibular approximation

The motion detection study (PMC2934934) linked in the profile
examines discrimination under particular motion stimuli. A threshold in
a psychophysical task cannot directly specify white rate density,
stationary stochastic drift or startup dispersion. The [profile](../../packages/imu-catalog/src/imu_catalog/data/example_profiles/hardware_estimates/human.yaml)
assumes an approximately 1 Hz noise bandwidth to choose 0.08 m/s²/√Hz
and 0.0175 rad/s/√Hz. Its stationary spreads of 0.08 m/s² and
0.0175 rad/s and 10 s and 7 s correlation times are illustrative.
Canal mechanics do not identify a Gauss–Markov noise time constant.

Use this 100 Hz approximation for engineering comparisons of rate noise
on short motion sequences. The first averaging interval is 10 ms.
No averaging-time range is validated for physiological inference.
In particular, the long analytical tail describes averaging a stationary
model. It omits adaptation, sensory fusion and gravity-dependent otolith
responses. No source here identifies a diffusion coefficient.

## Reading the audit

The two channels have the same counts of enabled terms across the hardware profiles.
All 160 include white noise. Of those, 45 include startup spread and
Gauss–Markov bias, two also include finite-band flicker, 41 include scale
error, 37 include nonlinearity, four enable clipping and one has nonzero
thermal bias and gain coefficients. The BMI088 board study, two iPhone profiles
and two Livox profiles enable wandering bias. None enable thermal
noise scaling, misalignment, off-diagonal covariance or quantization.
The schema has no separate fixed-offset or stochastic gain-drift field.
A startup draw is constant during a run. A profile called random_walk
uses published angle and velocity walks to set white noise.

The hardware-specification audit found reported nonzero stability
with no dynamic bias in 86 hardware profiles across 51 devices.
Of these, 45 are baselines. The [scale register](../README.md#curve-and-fit-reports) also
includes two phone-study baselines with reported amplitudes, bringing
the wider comparison to 88 profiles across 53 devices. Some phone
readings and unit conventions remain provisional.

| Baselines with omitted dynamics | Devices | Interpretation |
| --- | ---: | --- |
| ADIS16475, 16477, 16500, 16501, 16505, 16507, 16575, 16576, 16577 variants | 19 | White noise from published walks. Experimental figure comparisons below. |
| HG1120, HG1125, HG1930, HG4930 variants | 21 | Parameter tables describe grade and conditions. They do not fix the process spectrum. |
| Pulse-20, Pulse-40 V2, Pulse-80 and Pulse-80 OEM | 4 | White contribution only. Published figures recovered. No fitted dynamics applied. |
| Xsens MTi-630 | 1 | White noise only. The three-hour study is a separate figure comparison. |

The other six are ADIS16470, HG5700AA01, BA01 and CA01, HG9900 and
Pulse-40 V1. Their noise isolation options omit dynamics included in
the baseline. HG1700 has a combined stability and repeatability budget,
so it is excluded from the separate-stability count. A blank stability
field means no separate value established here. This audit covers the
catalog evidence and 22 local PDF captures. It makes no completeness
claim about documents outside those sources.

Filter by device, profile and channel. The source fields preserve the
available catalog specifications, original units where recorded, revisions
and links. HG5700 uses the grade table on page 1 of N61-2474-000-001.
The model fields describe the resolved configuration in SI and the
evidence for using each term. A zero coefficient disables that effect
even if the physical quantity is unknown. Unset means absent or null.
A diagonal covariance may encode different white densities with no
correlation. A published clipping range provides a limit only. The actual
overload response remains unspecified. Estimate and assumed denote
engineering choices. For example, equating stability with stationary
standard deviation is an assumption. Stochastic device draws use seed 117.

## Figure sources and digitization

[Points and source hashes](../README.md#curve-and-fit-reports) record the exact figure, page,
revision, temperature, device applicability, plot rectangle in PDF points,
logarithmic bounds, original units and extracted ordinates. The source
documents are linked in the catalog bibliography and audit. Repeated
family traces are shared evidence. No raw numerical records accompanied
the archived plots.

| Analog Devices sheet | Gyroscope | Accelerometer |
| --- | --- | --- |
| 16470 C | 8 | 11 |
| 16475 D | 8–10 | 11 |
| 16477 E | 8–10 | 11 |
| 16500 A, 16501 B | 7 | 15 |
| 16505 C, 16507 A | 7–9 | 23 |
| 16575/76/77 Rev. 0 | 7–8 | 21–23 |

The extractor selects solid mean traces from vector paths, omitting
sigma envelopes. It uses X, Y and Z colors except for 16470, whose
single trace is axis-unspecified. That trace constrains a common model
and counts as one source. Sampling uses quarter decades inside the
common plotted support. Some 165xx graphs print −10 at a logarithmic
endpoint. Interior ticks 1, 10 and 100 establish the lower
endpoint as 0.1. The extractor uses that interpretation. A one-point reading offset
corresponds to roughly 3–7% vertically and 7–11% horizontally on these
plots, from ten raised to the number of decades per PDF point.
This is a sensitivity estimate. Line overlap, vector simplification,
ambiguous labels and unknown estimator variability add uncertainty.
The plotted 10-hour settling period where stated is separate from
record duration. The generic example on ADIS16501 page 15 is excluded.

### Recovering the numerical paths

The [path register](data/adis_paths.json) covers eight Analog Devices PDFs,
27 panels and 77 traces. It retains the selected curve geometry before
binning. Each record contains the original PDF digest, revision, page,
figure, associated devices, sensor, units, condition, frame and base-10
axis limits. Join the digest to [source links](../README.md#source-and-decision-tables).

Run `python -m research.allan.capture.figure_paths` to verify [the 1,485 original
samples](../README.md#curve-and-fit-reports) and [endpoint coordinates](../README.md#curve-and-fit-reports) offline.
Only re-extraction needs PyMuPDF and the matching PDFs. Use
`python -m research.allan.capture.digitize --paths` to capture the coordinates
after verifying both previous tables.

```python
from research.allan.capture.figure_paths import load_paths

plot = next(p for p in load_paths() if "ADIS16477-2" in p.devices and p.sensor == "gyro")
log_seconds, log_deviation, endpoints_pt = plot.coordinates("Y")
print(plot.page, plot.figure, plot.unit, endpoints_pt)
```

Coordinates are absolute PDF points from the upper left. Each axis
maps to a list of strokes in drawing order. A segment contains its kind
and coordinate pairs. The kinds are line (`l`), quadrilateral (`qu`) and
cubic Bézier (`c`, including both control points). Figure 10 in the
16475 and 16477 documents has three overprints per axis. Keep each
stroke and use the last for the historical extraction. Repeated strokes
do not constitute more measurements.

The [loader](capture/figure_paths.py) samples cubic paths at 41 parameter values,
takes the median ordinate per 0.1 point horizontal bin, then maps to log
scales. The [additional checks](../README.md#curve-and-fit-reports) distinguish white and
slow fits, intermediate readings and the 7,200 s check. These numerical
traces preserve the drawing's resolution, not the manufacturer's raw
sensor samples. See [the bounded study](docs/horizon.md#bounded-figure-check).

## Fitting and checks

We preserve each baseline's configured white density, including diagonal
axis differences. We fit one stationary contribution jointly across axes.
Candidates use either a single Gauss–Markov process or the implementation's
normalized 16-component flicker bank with assumed time constants spanning
1–10,000 s. The latter band is a modeling choice. The search uses 25
log-spaced correlation times from 1 s to half the largest extracted time
and 201 positive amplitudes from one tenth of the training minimum to
ten times the median of the final three training ordinates across axes.
The fit minimizes RMS log10 deviation error. Variances add before the
square root. An isolated upturn does not identify a random-walk driver.
Startup bias cancels. No extra drift budget was stacked on top of flicker.

Even-indexed points train the candidate. Odd-indexed points screen it.
These correlated points from the same printed curve cannot validate a
population of sensors. The engineering screen requires RMS below 0.15
decades and at least a 20% improvement over both current and white-only
models. A time constant at either search boundary fails. Thirteen Analog Devices models
pass on both channels. The acceleration fits for 16500, 16501, 16507-1/-2/-3
and 16577-2/-3 reach the upper bound. Their diagnostics remain visible
and profile exports are withheld.

For Analog Devices the simulation columns compare the median of 21 independent native-block
runs per scale against the figure and analytical candidate at the same
averaging times, using log interpolation of the references inside their
support. See [the estimator and covariance contract](../../docs/catalog.md#reading-the-multiscale-allan-plots).
The study seed is CRC32 of the device ID followed by /figure-fit.
Scores are in decades. A score of 0.1 corresponds to a multiplicative
factor of about 1.26. Short and long time residuals can differ substantially.

- **ADIS16470** uses a fitted gyro flicker target of 8.78 °/h over
  0.0316–3,162 s of extracted support. The current baseline assigns the
  same 8 °/h magnitude to both stationary drift and flicker, risking
  overlap. The candidate uses flicker alone with white noise.

- **ADIS16475-1** uses a fitted gyro stationary spread of 4.72 °/h and
  correlation time of about 2,459 s over 0.01–10,000 s. Its published
  stability remains 2 °/h. The shared fit does not reproduce all axis
  differences or the final X-axis downturn.

- **Pulse-80** retains 0.010 °/√h and 0.1 °/h from the selected support
  data and current sheet.
  The earlier local MK062EN v1.2 (March 2025) reports 0.012 °/√h and
  0.05 °/h. No August 2025 edition was verified here. Neither combination
  identifies a correlation time or flicker band. The figure study uses the current baseline.

## Pulse mean traces

[Pulse readings](data/pulse_points.json) retain the image URL, hash, log ticks,
original pixel rows in x, X, Y, Z order and calibrated values in seconds
and °/h or µg. The extraction samples every 72 horizontal pixels, seeking a
jointly visible point within 28 pixels. Each mean must have at least two
colored pixels and near-linear support in 21 of 25 adjacent columns.
This rejects dotted spread curves. Overlap removes some short-time
observations, especially for the Pulse-80 gyro. The selected times are
uneven. Each retained training point has equal weight.

| Figure | XYZ times | Sampled range (s) | Baseline → candidate held-out log RMS |
| --- | ---: | ---: | ---: |
| Pulse-20 acceleration | 24 | 0.0076–3235 | 0.455 → 0.080 |
| Pulse-20 gyro | 15 | 0.102–3297 | 0.951 → 0.046 |
| Pulse-40 V2 acceleration | 18 | 0.00837–4821 | 0.669 → 0.136 |
| Pulse-40 V2 gyro | 16 | 0.00992–5735 | 0.383 → 0.179 |
| Pulse-80 acceleration | 24 | 0.165–13256 | 0.647 → 0.078 |
| Pulse-80 gyro | 13 | 10.7–13290 | 0.779 → 0.078 |

The gyro screen fails for Pulse-40 V2. At 0.00992 s the configured
0.08 °/√h walk predicts about 48 °/h. The three plotted means are
approximately 33, 35 and 21 °/h. White noise alone exceeds 28 of 48
readings. Independent additive bias cannot close that gap. The available
figure does not establish filtering, test settings or a replacement walk.
Pulse-20 gyro also shows a short-time mismatch despite passing overall.
For Pulse-80 the shared images cannot independently validate both packages
or establish complete gyro XYZ coverage below 10.7 s from this extraction.
Later work recovered separate Y/Z observations there. The shorter
axis traces remain separate from the common fitting grid.

All passing channels selected the same assumed flicker band. This does
not establish a physical mechanism. For Pulse simulation-to-figure scores
we log-interpolate simulation medians at retained times within the simulated
domain. We never interpolate missing manufacturer readings. The simulation
uses 21 runs per scale. Shifting all readings by ±2 pixels horizontally
and vertically in all four combinations preserves each screen decision.
This checks coordinate sensitivity only. Trace identification, line width,
shared data and unreported test conditions add uncertainty.

## Characterization clips

The [crop manifest](data/clips.json) records the source SHA-256, edition, direct
URL, archived copy where available, and the exact image or PDF rectangle.
Page numbers start at one. Both rectangles use the original top-left origin.
The crop includes labels. The frame identifies the inner plotting area
where recorded. The SBG log ticks pair a source pixel coordinate with a
printed value. The two-pixel reading allowance concerns grid placement
only. It does not quantify uncertainty in a digitized trace.

With PyMuPDF installed, run from the repository root.

```sh
python -m research.allan.capture.clip --fetch
```

Omit `--fetch` for offline use with cached files under `artifacts/source-pdfs`
and `artifacts/source-images`. A changed edition fails hash verification.
Open `artifacts/characterization-clips/index.html` or unpack the adjacent
ZIP. Its copy of the manifest adds output hashes. PDF rendering at 216 dpi
can vary by renderer version. Native attachments are copied byte for byte.

- **SBG** supplies separate gyro and accelerometer Allan deviation figures
  in the Pulse-20, Pulse-40 OEM and Pulse-80 guides. The Box and OEM
  Pulse-80 guides link to the same files. Count those figures once.
  These are mean and spread traces by axis. Test records and the statistical
  population behind the spread remain unverified. Two archived Pulse-40
  V1 leaflets are separate legacy evidence. Their variance heading and
  unsquared units require clarification.

- **Honeywell** tables cover the 21 related catalog variants across HG1120,
  HG1125, HG1930 and HG4930. A device list indicates relevance only.
  The June 2017 HG4930 guide figures 2–5 show gain and phase versus
  frequency. They cannot identify bias dynamics. No grade-specific Allan
  curves were verified in these sources.

- **Analog Devices** crops use the original frames in [points.json](../README.md#curve-and-fit-reports).
  The figure study above documents interpretation and fitting limits.

## Reproduction

Run from the repository root in the project environment with the package
installed. The first two commands regenerate readings from hash-matched
PDFs and images using PyMuPDF and Pillow respectively. Run the clip
step above first to populate the caches. Inspect the marked points under
`artifacts/pulse-review`. With committed readings, start at the audit step.
Each extraction and fit writes a **proposal** under
`artifacts/research/proposed/`. Each subsequent stage reads the last
accepted input. Compare a proposal with its original, check the
coordinates and units and accept only the reviewed changes before
continuing. See the [ingestion sequence](../README.md#from-a-family-to-an-offline-page).

```sh
python -m research.allan.capture.digitize
python -m research.allan.capture.pulse
python -m research.allan.audit
python -m research.allan.models.fit
python -m research.allan.models.growth
```

Device charts display the figure points as diamonds. Under **Error
contributions and reference data**, select **Toggle experimental fit**.
Under **Manufacturer curves and experimental fits**, download the study
or a screened candidate in the existing profile JSON format.

## Testing long-term growth

Review [fits.json](reviewed/fits.json) before generating the growth
proposal. Run `python -m research --export` to repeat the screens and
rebuild the reports without accepting changes. Refitting requires SciPy.
The catalog checks the input digests before rendering the results.
The [scores](../README.md#curve-and-fit-reports) compare 48 channel configurations from 24 devices
using 33 distinct figures. Shared figures are not independent replications.
The [study](reviewed/growth.json) contains input references, seeds, candidate configurations,
component deviations and empirical quantiles. The original single-process
experiment and hardware specifications remain separate.

### Fit and validation

- W holds the configured white term fixed in every model. Other letters
  indicate additions to W. F uses 16 flicker components over an assumed
  1–10,000 s correlation band, normalized at 100 s. G is stationary
  Gauss–Markov drift. R is a wandering bias. F and G use the figure's rate
  units, R uses those units per square root second. Times are seconds.

- Fit common additional amplitudes across the labeled axes, preserving the
  baseline white coefficients by axis. An unlabeled trace counts once.
  Add independent variances before taking the square root. Minimize squared
  log deviation ratios with positive magnitudes. Each component's peak
  deviation on the training interval is bounded between exp(−16) and 10
  times the median over the final three training times. A near-zero term
  provides little evidence. Profile G over 25 log-spaced times from the
  larger of 1 s and the first training time to ten times the last training
  time. A boundary optimum or an unobserved turnover leaves the time uncertain.

- Scores are RMS log₁₀ deviation ratios in decades. Fit even indices starting
  at zero and score odd indices. Separately fit the first floor(0.75 × n)
  points and predict the rest. Also repeat FR with a 1–1,000 s bank.
  Adjacent figure readings share records. Neither check estimates confidence.

- For FR, FG, GR and FGR use the catalog's exact block sampler before clipping and
  rounding. Each scale uses 21 independent seeded runs of 1,024 native
  block averages and an overlapping estimator. Compare the median to theory
  at simulated times inside figure support, and interpolate medians in log
  coordinates only for figure readings inside simulation support. P10 and
  P90 describe realization spread, not uncertainty in the fitted parameters.

- Display FR initially on a baseline when its alternating error is below
  0.15 decades and improves by over 20% against both baseline and best
  W/F/G/R. Tail error must be at most 0.15 and no worse than the best
  W/F/G/R tail. Median simulation error against theory must be below 0.06.
  This exploratory screen passed 11 comparisons from eight figures. It
  tests usefulness for interpolation, not superiority to FG or identification
  of a physical walk.

### ADIS16470 gyroscope

The printed trace spans 0.0316–3,162 s. The baseline uses 0.34 °/√h white
noise, 32 s stationary drift and a 1–1,000 s flicker bank. Both stationary
terms eventually fall. Constant startup bias cancels in adjacent differences.
At the last training point, the figure reads about 11.09 °/h versus 5.38
for baseline, 11.12 for FR and 11.08 for FG. Alternating errors are 0.0710,
0.0156 and 0.0155 decades respectively.

FR fits a 7.736 °/h flicker target and 0.256 (°/h)/√s walk strength.
Truncating training at 100 s gives 0.433, while shortening the bank alone
gives 0.310. FG fits 7.706 °/h flicker and 27.37 °/h stationary spread
at a correlation time around 20,535 s, beyond figure support. Neither
long-term extrapolation is established.

### Joint drift and walk check

The independent walk state now allows both GR and FGR to run directly.
The [scores](../README.md#curve-and-fit-reports) include their simulation residuals. Across the
48 channel comparisons, the largest simulation median versus analytical
RMS log₁₀ error was 0.0175 decades for GR and 0.0148 for FGR. This checks
the sampler against the configured processes. On held-out manufacturer
points the largest relative reduction from the better of GR and FGR
against the best simpler model was 19.993%, below the 20% screen.
The rounded percentage is close to the screen and the figure readings
are correlated. These results do not establish independent physical
diffusion or warrant a change to any baseline.
