# Supplementary hardware evidence

For the catalog-wide outcome, open the [decision ledger](../README.md#source-and-decision-tables),
[source links](../README.md#source-and-decision-tables) or [loader and completion guide](../README.md).

The [register](data/register.json) preserves the 2026-12-25 research package
independently of runtime profiles. All 1,410 parameter records are retained.
The package covers 66 identifiers. Of these, 55 match catalog devices
(1,268 records). Eleven historical HG1700 identifiers have no match.
A null match keeps their 142 records out of the generated device pages.

Regenerate with `python -m research.evidence.ingest /path/to/imu_research_package.zip`
and review `artifacts/research/proposed/register.json` against the accepted
register. Follow the [review steps](../README.md#correct-or-extend-the-evidence)
before regenerating the website. The importer reads only
imu_research_evidence.json. The CSV files repeat subsets of that data.
The input digest covers the JSON bytes. Each row inherits the device label
from its group and joins to sources by source_id. The importer verifies
the repeated citation fields before removing duplicates and discards
session-specific search tokens. The original classification belongs to the
contributor. It does not constitute independent qualification.

Of 47 sources, 12 carry supplied PDF digests. Six matched local PDF bytes
during review (h1930, h4930m, h1700, s80, trimcross and gs520).
The 25 supplied archive entries are index matches. None arrived with verified
replay. The catalog joins nine of these URLs to independent capture checks.
The GS520 and HG4930 PDF digests match. Pulse-80 returns the earlier
March 2025 preliminary edition. Six checks identify an archived edition
without a supplied digest for comparison. The other 16 URLs lacked a
matching replay check at import. The source register retains the supplied
flags. For subsequent checks, alternate copies and work still outstanding,
see the [catalog archive register](../README.md#archive-work-list).

The HG1120 and HG4930 PDFs have July 2017 filenames and creation dates.
Both printed footers read 06/17. Catalog citations use June 2017
and the printed document numbers N61-1777-000-000 and N61-1775-000-000,
respectively.

## Reconciliation

- HG5700 N61-2474-000-001, June 2021, page 1. The CA01 entry is
  0.006 °/√h followed by footnote 2. This corrects the previous 0.0062
  transcription in both profiles. The shared gyro coefficient becomes
  1.745329252 × 10⁻⁶ rad/s/√Hz. Equal axes remain a modeling assumption.
  The historical 30 µg acceleration stability entry does not replace 35 µg.

- HG1930 N61-1637-001-002, December 2018, page 2. Footnotes 4 and 5
  separate roll from pitch and yaw. The standard BA50 and CA50 profiles
  already implement 0.125, 0.09, 0.09 °/√h. Typical profiles remain separate.

- HG4930 AA51, BA51 and CA51 retain separate factory-fresh and ten-year
  profiles. The June 2017 document, page 6, table 5, corroborates the
  0.175, 0.125 and 0.09 °/√h navigation maxima. Its separate CA51 typical
  entry at 25 °C is 0.05 °/√h. Preserve these conditions.

- HG1700 N61-1619-000-001 and -002, page 2, disagree by a factor of ten
  on maximum velocity random walk. The 2018 value is 0.65 ft/s/√h.
  Honeywell-based coefficients follow 0.065 ft/s/√h from February 2022.
  AG58 baseline uses the integrator's 0.020 m/s/√h.

- ADIS16500 Rev. A, page 4. The 10–40 Hz unfiltered accelerometer
  densities and the walk-derived coefficients differ by 35.4% on X/Y
  and 33.1% on Z. Retain both parameterizations. The data do not establish
  that spectral sidedness alone explains this difference. The [figure
  study](../allan/README.md) already covers Figure 15 on page 13.

- Cat 563-0598 already lists PWM. The sensor protocol remains unconfirmed.
  GS520 proxy ranges stay separate from missing native measurements.

No time constants, process distributions, clipping behavior or independent
axis performance are inferred from this import. Dataset leads and proposed
changes remain research items.

See the [baseline review](../allan/docs/review.md) for the characterization
matrix, digital output checks and the disposition of all 24 figure fits.

## Calibration review

Run `python -m examples.studies.calibration` to regenerate the [review matrix](../README.md#source-and-decision-tables).
Use the [table reader](../README.md#read-or-export-the-review-tables) or
`python -m research --csv calibration > calibration.csv` to inspect it.
The catalog invokes the same Python function at build time. Open **Detailed
specifications** and **Calibration evidence and sensitivity** on a reviewed
device. Choose a profile to see the applicable source conditions and export
the individual checks. The raw research register remains unchanged.

The matrix covers 41 devices and 80 profile selections. Its 605 rows include
repeated specifications when different profiles share hardware. The 137 gain
checks each exercise both signs in the production rate transformation with
all other effects off. Positive inputs are 1 °/s or 1 g, converted to SI
before applying the gain. Output errors are in rad/s or m/s². These are
sensitivity calculations, with no probability assigned to either sign.
The normalized columns convert units without asserting that the simulator
has a matching coefficient. Empty error columns indicate no applicable
gain check.

### Decisions by family

- HG4930 uses N61-3380-000-000, page 2, with separate grade and lifetime
  columns. The source specifies gyro repeatability and acceleration accuracy.
  Static gyro scale sensitivity to acceleration is separate from fixed gain.
  The existing mapping to grades covers nine configurations. It does not
  extend to the three S-Class configurations.

- HG1120 uses the June 2017 tables on pages 5–7. The retrieved PDF matches
  the h1120m digest in the register. The 25 °C column says CA51 in a table
  covering AA50, BA50 and CA50. The profiles keep the later brochure
  values. The acceleration linearity row prints
  percent of full scale alongside a conflicting units column. Preserve the
  stated test conditions and leave the radial coefficient disabled.
  HG1930 retains historical grade evidence with unresolved applicability.
  HG9900 nominal uses the positive boundaries of strict limits as stress
  cases. No individual calibration is established by these bounds.

- ADIS16500, ADIS16501, ADIS16505 and ADIS16507 distinguish error over
  temperature from repeatability. The ADIS16575/76/77 values use the
  checked Rev. 0 PDF, pages 4–7. The supplementary register cites a
  different revision. No equivalence between editions is assumed.

- Pulse uses each configuration’s performance table. On Pulse-80 the
  current Box and OEM tables agree. Earlier brochures remain available
  separately. Pulse-40 V1 nominal retains its existing positive gain and
  radial assumptions. Other profiles do not inherit those settings.

### Why there are no new baseline coefficients

For a single-axis stimulus at fraction f of range, the isolated radial term
produces an error of k × f³ relative to full scale. Setting k to the
ADIS16576-2 gyro full-scale figure of 0.45% would give 0.05625% at half
scale. The table gives 0.035% against a best-fit line. The reference
lines differ, so this comparison illustrates the risk of direct substitution.
Fitting would require signed residuals and the reference-line procedure.

A rigid reset rotation preserves angles between axes. Non-orthogonality
cannot be reproduced by that rotation. A package alignment magnitude alone
does not establish a distribution over the three rotation components.
Scale repeatability gives no fixed gain sign. Temperature-span errors give
no signed coefficient per degree. These distinctions also apply to the
hardware evidence shown alongside white-noise-only profiles.

The optional `AxisCalibration` block can represent signed pair angles,
independent Gaussian reset gain spreads and signed response coefficients.
A tolerance alone supplies neither the signs nor the distribution. The
Methodology sweep uses illustrative inputs. No catalog device inherits them.

### Qualifying the optional calibration fields

The CSV records the candidate field, disposition and source per selection.
Counts include repeated hardware across profiles. Blank trial fields mean
no applicable experiment. No trial is part of the exported hardware profile.

- 99 scale repeatability rows support a sensitivity calculation. Assign
  the entire quoted spread to an independent Gaussian gain per axis for
  one run. Use the stateless marginal covariance at the same X input as
  the signed gain check. The square root of its X variance gives
  `trial_x_rate_std_si` in rad/s or m/s². The other 118 scale statistics
  describe accuracy, upper limits or environmental changes.

- 98 angular magnitudes support a single-pair perturbation. Report the
  dimensionless Y response per unit X for a positive XY departure, with
  the other two departures zero. No pair or sign is identified by this test.

- 194 linearity results lack signed residuals for a quadratic or cubic
  response fit. The remaining 96 rows address other calibration terms.

HG1120 performance definitions on pages 8–9 and the older HG4930
definition on page 7 combine power cycling with time and temperature.
The historical HG4930 definition supplies context only for the newer
grade table. ADIS16575/76/77 Rev. 0 sensitivity footnotes include thermal
hysteresis, cycling and operating life. ADIS16475 Rev. D and ADIS16477
Rev. E footnotes describe bias aging. They do not identify the reset
component of scale repeatability. The ADIS16505 Rev. C plots on page 13
show mean and spread across axes, without a signed triplet for a unit.

The ADIS1647x entries retain the distinct test spans in ADIS16470 Rev. C
page 3, ADIS16475 Rev. D page 3 and ADIS16477 Rev. E page 4. In particular,
ADIS16475 full-range acceleration residuals differ between X and Y/Z.
No gain spread is inferred from ADIS16470 error over temperature.

## Signed thermal response and independent power-on evidence

The offline catalog reads `traces.json` and `hg1930_runs.json`. To repeat
the optional extraction, use NumPy and PyMuPDF with the exact PDFs stored
as `artifacts/source-pdfs/<sha256>.pdf`. Each trace has a source URL and
digest. Run `python research/evidence/trace.py` from the repository root.
Keep the documents outside Git. The checksums guard the edition-specific
path selections. Review rendered legends and frames before changing editions.

Each figure records its PDF page, plot frame in points from the top left,
drawing indices, axis bounds and units. Linear paths retain their vertices.
Cubic Bézier segments use 16 subdivisions. These points describe ink,
not independent samples. The half-stroke displacement in each coordinate
gives a reading scale, in decades for log axes. It excludes experimental
uncertainty and rounding of the original artwork.

### Analog Devices sensitivity

The six editions supply 22 mean curves. The 14 percent curves support a
descriptive least-squares fit of error in ppm against temperature relative
to 25 °C. Use equal weighting at 5 °C steps over the common interior
interval −20 to +60 °C. This avoids weighting by PDF vertex density.
The line describes the mean over the selected interval. RMS residual is
a measure of departure from linearity, with no claim of statistical
significance below the reading scale.

| Gyro model | Mean slope (ppm/°C) | RMS residual (ppm) |
| --- | ---: | ---: |
| ADIS16475-1 | 5.3 | 17 |
| ADIS16475-2 | 10.6 | 25 |
| ADIS16475-3 | 8.8 | 53 |
| ADIS16477-1 | 5.3 | 19 |
| ADIS16477-2 | 10.6 | 26 |
| ADIS16477-3 | 8.9 | 53 |

The corresponding variants have nearly identical printed traces. Treat
them as separate documents without claiming independent replication.
The ADIS16500/01/05/07 gyro axes read °/second. A fractional gain fit
would require a known input rate or clarification from ADI. The
accelerometer percent figures retain separate heating and cooling traces.
For ADIS16505 the two fitted errors at 25 °C differ by about 119 ppm.
A single temperature coefficient cannot preserve that path dependence.

### HG1930 power cycles

FFI 2014/01970 reports testing in 2012. The [run table](data/hg1930_runs.json)
links to the publisher and the [digitized figures](data/traces.json) include
the direct PDF links with page numbers. The retrieved document
has two pages before printed page 1. Tables 3.27 and 3.28 report five
runs, with fixed orientation and no temperature sweep. The first record
followed extended storage. Norms of mean vectors discard axis signs.
Within-run standard deviations cannot establish across-reset gain variance.
Reference 7 cites AA90 documentation. The exact test suffix remains open.

The same record preserves the text estimates from PDF pages 110 and
119, including the disputed Z walk. Figures 3.140–142 and 3.153–155
show one-minute averages after power-on with the X accelerometer down.
The captions identify HG1930. The introductory gyro paragraph on
printed page 113 says MinIM, so retain that attribution conflict.

Run `python -m research.evidence.trace` with the cached editions to
check the six paths and regenerate the separate Allan and thermal traces.
Each panel stores its PDF frame in points, path indices and vertical
vertices by drawing column. The linear grid has 434 horizontal and
342 vertical divisions. The final occupied column is 427 of 434 over
a 2,500 minute frame, or about 41 hours. Several readings share each
column. The figure cannot recover the original samples or exact elapsed
duration. Do not run an Allan estimator on these columns.

The [family calculation](../../examples/catalog/family_studies.py) takes
the plotted ranges in hours 1–2 and 25–26. Include columns touching
the window within half a grid division and expand the vertical extrema
by half a division. Subtract the earlier high from the later low and
the earlier low from the later high. These ranges describe displayed
output changes over two windows a day apart. They include any warm-up
and environmental effects. They cannot establish accumulated angle,
velocity error, an uncertainty bound or a drift law.

Figures 3.143 and 3.156 show Allan deviation after one-second pre-summing.
The acceleration abscissa uses seconds and the gyro abscissa hours.
The original paths include repeated and slightly reversing abscissas
at the resolution of the artwork. Preserve the drawing order for display.
Do not fit the tail or equate its minimum to a bias coefficient.
The text on printed page 117 gives Z angular random walk of 0.60 °/√h
while describing compliance with a maximum of 0.125 °/√h or less.
The discrepancy remains unresolved. No AA50, BA50 or CA50 parameters
were taken from this study.

### Evidence still needed

For a reset-gain estimate, obtain signed responses at known positive and
negative inputs for each axis, repeated after independent restarts of the
same identified unit at matched temperature and warm-up time. Retain
individual runs and reference uncertainty. Fit bias and slope separately
per restart. Multiple input levels and independent triad directions are
needed to distinguish curvature and angular coupling. A startup bias
plot at zero input gives no gain sensitivity.

## Phone studies

See the [study sources](../../examples/imu_profiles/qualification.md#phone-study-sources)
for the original publications and unit conventions.
[Phone evidence](data/iphone.json) contains the 123 Apple records from
reference_model_evidence.json in imu_reference_model_research.zip.
The digest covers the original JSON bytes. Rows retain the source,
axis, conditions, units and qualifications. The three source IDs are
phone2023, lago2023 and niu2015.

The source entries record the December 25 Wayback replays. The individual
rows retain the archive fields as supplied in the research package.
The two journal replays include the study titles and coefficient tables.
The thesis capture matches the reviewed PDF digest. These checks establish
source availability, independent of the model assumptions below.

The iPhone XR uses the N coefficients from Capuano et al. (2023),
Tables 4 and 5. Its optional study treats K as independent bias diffusion.
All 606 XR predictions in reference_allan_predictions.csv agree with
the analytical N and K combination to floating-point precision. These
predictions come from the same coefficients. The package contains no raw
recordings for independent validation. The published tables
give separate X, Y and Z values. We assume a 100 Hz simulation rate.

### iPhone 4

Niu et al. (2015) used the Sensor
Data app at 100 Hz for eight hours at 25 °C. Table 2 gives a white Allan
variance of N²/τ. Figure 2 plots the −1/2 slope of deviation with cluster
time in seconds. At one second the curves are near 6 m/s/h and 100 °/h.
Table 3 labels the corresponding numbers per square root hour. Taken
literally, those units predict values 60 times higher on the plot.

The baseline interprets the Table 3 numbers as one-second readings in
Figure 2 units. Divide [5.7, 6.1, 7.7] by 3600 for acceleration density.
Convert [94.2, 106.3, 123.1] to radians and divide by 3600 for gyro density.
For example, gyro X gives 1.57 °/√h. This interpretation remains provisional.
The archive retains the printed labels. The acceleration minimum gives
insufficient information to choose a correlation time. The study reports
no gyro minimum and no K, so this model isolates white noise.

PDF
reviewed 2026-12-25, SHA-256
`cefa689dfb03731bbe9aa66057b24d37be6174a76c429c89af8f66ee7c8bc698`.

### iPhone 13 Pro

Lago (2023)
§3.1 reports nominal 100 Hz logging. Table 5.2 follows an eight-hour
stationary calibration. The acceleration row prints radians, while
Appendix B Table B.1 specifies m/s² inputs. Following the
Kalibr convention,
we interpret acceleration and gyro N as 8.705e-4 m/s²/√Hz and
1.439e-4 rad/s/√Hz. The optional K values are 2.640e-4 m/s²/√s and
4.030e-6 rad/s/√s. Each scalar applies independently to all axes.
This assumes equal amplitudes because the aggregation method is unclear.
The interpretation has no independent raw-log confirmation.

Thesis PDF reviewed 2026-12-25, SHA-256
`21af16762ba3963a5c1c207f2839d016ee1f22b8e5c48e55000cc46392eb3c1f`.

All three baselines use diagonal SI covariance with entries N². Fixed
offsets from individual specimens do not establish startup distributions.
Clipping, quantization, thermal effects and filtering remain unmodeled.

## HG5700AA01 at different temperatures

The [IPNT 2023 record](data/yu_2023.json) retains the publisher and
attachment addresses, digest and page references. Download the
attachment on the [conference page linked here](../../examples/imu_profiles/scale-review.md#additional-figure-sources)
in the same browser session. A request for the file alone may return an
HTML error page. To verify a local copy, run
`python -m research.evidence.ipnt --pdf "$YU_PDF"`.
The verifier checks the embedded image hashes, page boundaries and
marker colors. Run without `--pdf` for the retained counts.

The second page identifies HG1700AG90 and HG5700AA01. Page 3, printed
page 189, shows calibration residuals. Keep the 47 locations in
Figures 3–4 separate. The ordinate units are unspecified and the
HG1700 grade differs from all five in the catalog. On the HG5700AA01
page, open **Temperature calibration** for Figures 5–10 and download
the marker coordinates and decoded values.

The text describes testing at −20 to 60 °C. Retain the plotted sensor
temperatures, including readings outside those set points. A total of
338 visible marker centers survived a two-pixel color check on those
six panels. Another 34 candidate locations remain in `excluded_px`.
The markers sample the drawings. They do not recover the complete
acquisition sequence or its timing. For Figure 7, use only the legible
Axy and Axz groups. Multiple alignment components cannot be interpreted
as one mounting rotation.

For example, the Bx point near −12.4 °C in Figure 8 reads about
−0.387 °/h. A two-pixel displacement changes the reading by about
0.54 °C or 0.0042 °/h. This describes coordinate sensitivity only.
Applying a single slope or a warm-up time to a particular unit would
require more than these residuals. The data give no averaging-time
support and do not replace any manufacturer specification.

```python
from examples.catalog.family_studies import calibration_record, grade_calibration

source = calibration_record()
study = grade_calibration()["hg5700aa01"]
print(study["panels"][3]["series"]["Bx"])
```

### What the bias residuals can test

Figures 5 and 8 report compensated residuals at different sensor
temperatures. Compare the medians of selected markers below 0 °C and
above 40 °C, excluding any within two pixels of either threshold.
These are descriptive groups chosen for this review. Marker overlap
and the selection of legible points affect both medians.

| Residual | Cold | Warm | Warm minus cold |
| --- | ---: | ---: | ---: |
| Gyro Bx (°/h) | −0.228 | −0.037 | +0.191 |
| Gyro By (°/h) | −0.008 | −0.026 | −0.018 |
| Gyro Bz (°/h) | +0.144 | −0.013 | −0.157 |
| Acceleration Ax (µg) | 82.8 | 131.4 | +48.5 |
| Acceleration Ay (µg) | −68.6 | −174.0 | −105.3 |
| Acceleration Az (µg) | −104.1 | −76.3 | +27.8 |

Opposing two-pixel shifts of both medians change the difference by
up to 0.0084 °/h or 4.74 µg. This checks reading sensitivity only.
The exported `bias_bands` include the zero-based indices, extrema and
medians for each group. The nominal AA01 model omits thermal bias.
Do not interpret the residual differences as a time trend, a thermal
coefficient or evidence for BA01 or CA01. The test supplies no
time-ordered residuals to check the 300 s gyro or 250 s acceleration
correlations, nor the alternative assumption of persistent drift.

## HG4930 late rise

[Luong (2025), Figure 6.16(a)](../../examples/imu_profiles/scale-review.md#what-the-honeywell-measurements-show)
shows an unspecified HG4930. Use the upper image on printed page 166.
The lower image concerns the ICM20600. The ordinates label Allan
deviation despite the variance caption. The [coordinate record](data/hg4930_figure.json)
retains the crop, checksums, ticks, color selection, visible pixel runs
and gaps. The [extractor](luong.py) samples near quarter decades and
the right endpoint. It recovers 85 gyro and 79 acceleration readings,
including points on drawn segments between the original estimates.

With PyMuPDF installed, run
`python -m research.evidence.luong --pdf "$LUONG_PDF"` to replay all
164 readings. The offline loader needs only the retained coordinates.

```python
from examples.catalog.family_studies import hg4930_figure

review = hg4930_figure()
print(review["figures"][0]["growth"]["X"])
```

Section 6.3.1 reports about 30 hours of static data. Two adjacent
clusters require an averaging time below about 54,000 s. Even as
sample counts the corresponding limits are about 32.4 million at
600 Hz or 5.4 million at 100 Hz. The plot runs past 400 million.
Its horizontal units and exact calibration stream remain unresolved.
Keep the printed coordinate separate from every time-indexed trace.

### Does white noise plus bias walk explain the rise?

If printed coordinates are proportional to time, the ratio of two
averaging times is known without choosing the conversion. For white
noise and independent Brownian bias, expected Allan variance divided
by averaging time equals N²/τ² + K²/3. This decreases or stays constant.
The square root of the time ratio therefore limits the increase in
the analytical deviation for **any** N and K, including the factory-fresh
sensitivity models. The same recording supplied K in Table 6.3.

Compare columns 796 and 970, near 3.16 × 10⁶ and 10⁸ on the printed scale.
All axes are visible at both columns. The maximum analytical increase
is 5.61×. The plotted gyro X, Y and Z increase 11.6×, 23.4× and 26.7×.
The acceleration factors are 35.2×, 62.9× and 64.1×. Shifting both
coordinates at both ends by up to two pixels in the most favorable
directions leaves the smallest observed increase at 10× and raises
the analytical limit to 5.84× at most.

This comparison describes one interval selected to examine the rise.
The gyro Z trace turns down again near the end. Finite records can
produce estimates above the model expectation. The result establishes
neither a missing mechanism nor an independent test of the borrowed
coefficients. A fit requires the time mapping, actual grade, calibration
stream and a record with enough independent intervals to assess variability.
No assignment to the full-life or S-Class cases follows from this figure.
