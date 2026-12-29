# Numerical qualification through 24 hours

Read the [review by time scale](../../../examples/imu_profiles/scale-review.md) before using a result for
hardware selection. The checks here establish simulator consistency.

Open **Projections through 24 hours** beneath a device's Allan chart. The
sensor, axes and profile follow the chart controls. Comparison pages
show the selected records together. Download the JSON for full precision,
process contributions, empirical quantiles and native results.

See the [SBG and Honeywell figure comparisons](sparse.md) for sampled
intervals, study transfer tests and the experimental downloads.

## Honeywell review by time between corrections

Use **Run duration and bias sensitivity** on the manufacturer or family
page for baseline gyro X, or on device and comparison pages for the
selected profiles, sensors and axes. The twelve cases span one second
to one day. Choose the interval over which a residual error can persist
without correction. The catalog does not simulate the correction itself.
A 24-hour mission with frequent updates raises different questions from
a 24-hour continuous integration.

| Planning case | Review first | Evidence to obtain |
| --- | --- | --- |
| 1–60 seconds | HG1120, HG1125, HG1930 and HG4930 omit startup bias in all 36 profiles. Check all seven families after restart. | Repeated starts and residual bias after calibration, with actual output filtering and temperature recorded. |
| 5–60 minutes | HG1700 and HG5700 baseline drift decorrelates on assumed 250 s accelerometer and 300 s gyro scales. The 36 noise profiles omit that mechanism entirely. | Exact-grade stationary records around and beyond those scales. Check residuals across temperatures. |
| 2–24 hours | Prioritize HG1700 and HG5700 for sensitivity to drift persistence, then HG9900 with its assumed 3,600 s scale on both sensors. Exclude noise-only profiles from hardware accuracy claims. | Independent long runs for accumulated errors, plus substantially longer stationary records for Allan analysis. Compare predicted and observed variability on held-out runs. |

These are review priorities. No boundary qualifies a physical run or
establishes how long an application typically operates. The nine
alternative random-walk profiles isolate white measurement noise.
Together with the 36 above, 45 of 54 profiles omit both startup and
evolving bias. The other nine include startup and stationary drift.
None has a matched manufacturer Allan curve. A lifecycle or temperature
condition in a profile name conveys no run-duration evidence.

For each interval T, divide the standard deviation of the integrated
white term by T. A constant residual offset of that size would accumulate
the same error. The result is a sensitivity scale in °/h or µg, independent
of the manufacturer's bias-instability convention.

For configured stationary drift, compare its integrated standard
deviation with the result of holding the initial drift sample fixed
for the entire run. The latter equals the stationary standard deviation
times T. At 24 hours the ratio is 12.02 for HG1700 and HG5700 gyros,
13.16 for their accelerometers and 3.54 for both HG9900 sensors. This
stress test isolates the drift term. It provides neither a total-error
multiplier nor an upper bound. The offset scales, exact elapsed times
and per-axis ratios are available in the directory horizon JSON under
`interval_review`. No stochastic parameters are changed.

## Optional run comparisons

The catalog keeps the selected configuration intact. Each alternative
answers one question about missing or uncertain dynamics. No case
changes strict horizon checks. The nine time points from 1 s to 24 h
are elapsed integration times rounded to the native sample grid.
No elapsed time follows directly from an Allan averaging time.

- **HG4930 factory fresh** uses the two bias-walk coefficients from Luong, Table 6.3,
  p. 188. The reported record lasts about 30 hours. The grade, per-axis
  mapping and fitted averaging interval are unresolved. Retain each
  profile's white inputs and add independent walk drives of 1.0139 × 10⁻⁷
  (rad/s)/√s and 1.5946 × 10⁻⁵ (m/s²)/√s on each axis. With no restoring
  force this assumption can dominate long integrations. The
  [late rise in the same study](../../evidence/README.md#hg4930-late-rise)
  is steeper than this model predicts on a proportional time scale.
  The unknown horizontal unit precludes an absolute time comparison.

- **HG1120, HG1125, HG4930 full life and S-Class** use their own
  grade and condition. The study above identifies neither the S-Class
  electronics nor a service-life state. No technology label establishes a
  common walk coefficient. In this sensitivity test alone, use the
  published stability scale as the total stationary bias RMS. Divide by
  the root sum of squared bank amplitudes for a unit Allan target to obtain
  the configured target. This preserves the chosen variance in SI units.
  The assumed 16 correlation scales from 1 to 10,000 s cause the eventual
  decline. The data do not identify either edge. No startup term or
  unbounded growth is implied.

- **HG1930** uses only the flicker shape suggested by the family analysis.
  Assume the conventional Allan coefficient interpretation in the paper
  and use 0.664 times each grade's reported coefficient at the geometric
  center of the assumed bank. Honeywell does not confirm the normalization.
  Keep typical versus standard inputs separate, including the roll versus
  pitch and yaw split. All three MEMS cases above omit startup error.

- **iPhone XR and 13 Pro** pair the nominal white inputs with their own
  reported bias-walk profiles. Preserve the XR axis differences and the
  13 Pro unit caveat. **Livox Avia and MID-360** compare their component
  proxies with the existing M3DGR fits. These replace the white inputs as
  well as adding walk. They do not transfer to Horizon.

- **HG1700, HG5700 and HG9900** test persistence on the nominal profiles.
  Hold the initial drift draw constant by combining its variance with
  independent startup variance and removing the reverting process.
  This preserves initial variance. A constant offset cancels in Allan
  differences but integrates linearly. The noise isolation profiles
  intentionally stay separate. The five HG1700 models also have an
  [acceleration walk test](stress.md#hg1700-acceleration-walk) based on
  same-family studies. The [HG5700AA01 calibration figures](../../evidence/README.md#hg5700aa01-at-different-temperatures)
  show [different cold and warm residuals](../../evidence/README.md#what-the-bias-residuals-can-test).
  Their timing is unavailable. All three nominal HG5700 gyro models
  predict about a 71% drop in Allan deviation between 2 h and 24 h
  averaging times. That decline relies on the assumed correlation.
  See the HG5700 and HG4930 entries in `family_transfer.json` for all
  27 profiles and their available alternatives. The arrays give
  X, Y and Z separately in SI units. W, G, F and R indicate white
  noise, Gauss–Markov drift, finite-band flicker and bias walk.
  The [HG9900 timing trial](stress.md#hg9900-correlation-time) changes
  correlation time alone, keeping both bias amplitudes fixed.

- **Analog Devices and SBG** use ten existing experimental fits as
  replacements. Keep their axis and interval restrictions. The fit
  already contains its own noise terms. Never stack another proxy on it.

### HG1930 family fit

The [diagnostics](../../README.md#diagnostic-reports) retain FFI 2014/01970 figure
locations, hashes, original point indices and all fit results. Figures
3.143 and 3.156 do not identify a catalog grade. The gyro text conflicts
with the figure. Use the plotted readings for this sensitivity case.
Pool XYZ, selecting the actual observation nearest each occupied
quarter-decade center per axis from 1 s. Each sensor contributes 42
readings spanning roughly 2 to 4,200 s. Compare positive amplitudes
in log deviation with odd bins held out and again with all bins from
about 562 s held out.

| Tail test, RMS log₁₀ deviation residual | White | White + walk | White + flicker |
| --- | --- | --- | --- |
| Gyroscope | 0.174 | 0.402 | 0.080 |
| Accelerometer | 0.647 | 0.619 | 0.174 |

Flicker improves both splits. The refitted absolute amplitudes remain
in the diagnostics only. The 16 components from 1 to 10,000 s
are a choice of basis. The test scores apply to the pooled study fit
including its fitted white coefficient. They do not validate the grade
models with their own coefficients, identify a unique mechanism, or
support extrapolation to 24 h.

#### Transfer to the six catalog configurations

A pooled fit with a free white coefficient answers a different question
from applying the actual grade parameters. The `hg1930` section of
`family_transfer.json` compares each profile and its optional flicker
scenario at the same selected observations. Pair each observed axis
with every distinct modeled axis curve because the test orientation
does not establish an ordering-grade axis mapping. No refitting occurs.

Split the points at 100 s, the assumed bank center. Seven readings per
axis fall on each side. The following ranges span median observed
deviation divided by prediction across grades and axis pairings in
the later interval, about 130–4,200 s. A ratio above one means the
study shows more variation. These ranges are descriptive.

| Sensor and specification | Selected profile | Optional flicker scenario |
| --- | ---: | ---: |
| Accelerometer, typical | 30.15–62.55 | 4.29–9.88 |
| Accelerometer, standard | 15.08–20.85 | 0.34–0.67 |
| Gyroscope, typical | 0.74–1.21 | 0.39–0.71 |
| Gyroscope, standard | 0.34–0.81 | 0.11–0.23 |

Adding flicker decreases the later RMS log residual in every acceleration
pairing and increases it in every gyro pairing. The standard acceleration
case goes from underpredicting to overpredicting this unit. The study
already informed the choice of flicker, so it cannot independently
validate this choice. Retain the original grade values and treat the
alternative as a sensitivity test. The [roughly 41 hours of plotted
output](../../evidence/README.md#hg1930-power-cycles) enter neither the
fit nor the comparison.

### Two-level coverage

The [coverage loader](../../../packages/imu-catalog/src/imu_catalog/qualification/coverage.py)
joins the ledger, repeat checks and available simulation cases for the
selected profile. The following snapshot counts each hardware identity
once using its nominal profile, irrespective of website display order.

- **Short inputs** come from 54 random-walk specifications, eight noise
  density specifications, three study inputs, eight component proxies and
  eight machine-control assumptions. At 1 s, four nominal profiles match
  nearby XYZ readings for both sensors. Nine have a mismatch, one has a
  repeat disagreement, 13 are inconclusive, three are provisional and
  51 have no matching primary figure. This check is stricter than finding
  a scalar input in a document.

- **Longer runs** have 64 separate nominal comparisons. Two of these
  stop at 7,200 s of averaging time and offer a distinct stress test
  through one day. Five HG1700 devices have a second option for testing
  acceleration drift. The HG9900 has a separate correlation-time test.
  Two more devices with existing time-varying bias
  (ICM-42688-P and the original Pulse-40) can test the effect of
  removing the assumed reversion. The remaining 15 devices have
  [explicit stress tests only](stress.md). No hardware run is qualified.

- **All 160 hardware profiles** partition into 77 separate comparisons,
  two bounded comparisons with a separate extrapolation, 32 with their
  own evolving bias, 17 stress-only alternatives and 32 deliberate
  white-input exercises. The 17 include the additional L515 rates.
  The two non-hardware controls are counted separately.

The [family register](../../README.md#source-and-decision-tables) aggregates the
[profile rows](../../README.md#source-and-decision-tables) using the catalog's
hardware groups. A day option means a calculation is available.
Look at the independent duration column for elapsed-time evidence.

| Previously missing nominal alternative | New sensitivity calculation | Evidence still needed |
| --- | --- | --- |
| ADIS16475-1/-2/-3, ADIS16477-1 | Per-axis reconstruction of manufacturer plots | Independent late trends, especially shared acceleration panels |
| Pulse-40 V2 | V2 figure alone | Disambiguate overlapping traces and test length |
| BMI085 | Relative shape from repeated wavelet plots | Absolute scales, rate, other axes and disagreement with the Oxford experiment |
| BMI088 | Chip-board figure at 100 Hz | Transfer to 200 Hz and opposing late directions |
| IAM-20680HT, ICM-40609-D, Ouster OS0/OS1 Rev 7.1 | Same-class component comparison | Part-specific drift, rate and installed response |
| RealSense L515 and Livox Horizon | Relative shape from the identified component study | Filtering, mounting axes and assembled behavior |
| iPhone 4 | Independent Kos figure | Time and amplitude discrepancies between the two studies |
| MTi-630 | Re-estimate each axis separately | X residuals and a matched unit and output configuration |

### Sensitivity to the assumed time scale

A small error at one second can coexist with large uncertainty at
a day. The simulator can test how much of that difference comes
from the timing of a stationary bias, without introducing a larger
bias amplitude or borrowing from a different IMU.

For each eligible axis, sum the stationary variances of its configured
Gauss–Markov process and finite flicker bank. The test **replaces**
those terms with a single Gauss–Markov process of equal total variance.
It leaves white measurement noise, turn-on bias and any independent
walk alone. For a mixture this also changes the shape of the spectrum.
One calculation holds the correlation time at 1 h, another at 12 h.
The two choices put the transition near the 2 h and 24 h windows of
interest. They describe two separate hypothetical models. Neither
duration comes from a hardware test and the two results do not bound
the behavior of the instrument.

For example, the HG5700BA01 nominal gyroscope uses a 300 s time
constant. The following predicted values for X use the nearest
sample count at the configured period of 0.0016666667 s.

| Assumed correlation | Allan deviation at 2 h (°/s) | Allan deviation at 24 h (°/s) | Angle SD after 24 h (°) |
| --- | --- | --- | --- |
| Configured 300 s | 2.823 × 10⁻⁶ | 8.223 × 10⁻⁷ | 1.682 |
| 1 h | 4.160 × 10⁻⁶ | 1.695 × 10⁻⁶ | 1.686 |
| 12 h | 2.930 × 10⁻⁶ | 3.495 × 10⁻⁶ | 1.719 |

The longer assumption increases predicted Allan deviation at one day
by 4.25 times. The standard deviation of accumulated angle increases
by 2.3%. A run-constant startup offset contributes to accumulated error
and cancels from adjacent averages. Inferring angle accuracy from the
Allan curve alone would miss this distinction.

Open **Run duration and bias sensitivity** to check a selected
stationary model. Both review archives include `bias_timing.csv`
at 1 s, 60 s, 2 h and 24 h, with 5,416 comparisons across 77 devices.
The 45 selected and 69 alternative configurations have at least one
axis with stationary bias. A ratio always uses the model in the same
row as its denominator. Columns distinguish requested seconds from
sample count times sample period. A bounded comparison ends at its
own limit. Axes with no stationary bias have no such test. The
[native calculations](../../../examples/qualification/horizon.py) sum independent
variances before clipping and quantization.

### When a bias walk becomes important

The other four devices offer a separate study profile that combines
white input and random-walk bias. It has no assumed time of return
toward a mean. The [walk comparison](../../README.md#source-and-decision-tables)
reports the first native sample count where modeled walk variance
reaches at least the white contribution on each axis. No
measurement curve or fit domain is implied by that transition.

| Study profile | Gyro X / Y / Z averaging time (s) | Accel X / Y / Z averaging time (s) |
| --- | --- | --- |
| iPhone XR | 424.58 / 193.85 / 1,349.10 | 6.52 / 15.81 / 60.44 |
| iPhone 13 Pro | 61.85 on all axes | 5.72 on all axes |
| Livox Avia | 123.64 / 152.18 / 38.07 | 157.73 / 62.96 / 124.11 |
| Livox MID-360 | 39.865 / 43.64 / 51.74 | 51.865 / 56.035 / 68.39 |

For a white coefficient N, walk drive q, sample period Δt and n native
samples, the walk-to-white variance ratio is (q Δt / N)² multiplied
by (2n² + 1) / 6 for Allan variance. The factor for the first integral
is (n + 1)(2n + 1) / 6. These follow by summing squared innovation
weights on the post-update samples. Both ratios increase with n.
The [loader](../../../packages/imu-catalog/src/imu_catalog/qualification/usage.py) checks
the discrete grid through one day. The [regression check](../../../tests/test_time_support.py)
sums weights directly at the reported sample and the preceding one.

The [phone sources](../../../examples/imu_profiles/qualification.md#phone-study-sources)
support different conclusions. The XR has provisional Y readings
near the two predicted Allan transitions. The acceleration levels
are close and gyro levels borderline. Neither observation isolates
the walk. The iPhone 13 Pro uses a shared scalar with an unresolved
acceleration unit. The [Livox assembly fits](../../../examples/imu_profiles/scale-review.md)
replace the chip noise as well as adding walk. Their source gives
no fitting span or record length. Extrapolating the growth term
through a day is a sensitivity exercise in all four cases.

### Short manufacturer figure fits

ADIS16475 Rev. D, p. 10 and ADIS16477 Rev. E, p. 11
([retrieval links](../../README.md#source-and-decision-tables), [figure coordinates](../../README.md#curve-and-fit-reports))
show variant gyros in Figures 8–10 and one shared accelerometer panel in
Figure 11 at 25 °C. Reuse the original five quarter-decade readings per
axis at 0.1–1 s. Estimate the geometric mean of deviation times the square
root of averaging time on four points, predict the omitted point and
repeat for all five. Require the maximum error plus reading allowance
to stay within 0.15 decades on each axis and check the five-point refit.
The largest scores are 0.1424 and 0.112 decades respectively. These are
checks against the same drawing. No extra independent observations
come from sampling a drawn path more densely. The 2 kHz configuration
is a simulation choice. Cross-axis independence is assumed. The visible
short-time departure of ADIS16475 acceleration Z below 0.03 s remains
outside this approximation.

### Component tests at short and long averaging times

Use the [board figures](../../../examples/imu_profiles/scale-review.md#independent-measurements)
at their original 100 Hz. For BMI088 and ICM-20948 the short case fits
a white coefficient separately for each named axis. Over sampled points
from 0.1 to 1 s, take the geometric mean of deviation times the square
root of averaging time. Fit even indices and screen odd indices, then
refit all and check every point. Require six readings per axis and a
maximum absolute log error plus reading allowance of at most 0.15
decades on every axis. These effective coefficients differ from the
200 Hz component profiles. Filtering and time correlation are unresolved.
The independent axes assume zero cross-covariance.

For longer times keep the original component white inputs, independently
of the short fit. Use the recorded SI deviations, taking the square root
of Huang's variances once. Select points from 1 s to one tenth of the
record as a sampling rule. Compare white alone, adding flicker, adding
walk, or adding both. Fit pooled amplitudes across XYZ with identical
late and alternating splits for each candidate. Hold out the last
decade of the selected domain in the late test. Require the combination
to beat all three other candidates in log RMS for both splits and
reproduce positive late log slopes on each measured axis, both in the
prefix fit and in the full refit. This screens for a rising trend only.

- **ICM-20948** passes that directional test. Late errors are 0.187 and
  0.177 decades for gyro and acceleration. Both exceed the 0.15 local
  tolerance. The observed slopes of 0.62 to 0.79 exceed the model's
  limiting +½. Treat the result as an approximate sensitivity test.
  Only OS1 Rev C and D reuse these coefficients, explicitly as a chip
  comparison. Assembly effects and other Ouster revisions remain outside
  the test.

- **BMI088** fails this transfer check. Its gyro axes differ in the
  direction of the tail. The [100 Hz Table III profile](../../lidar/README.md#bmi088-board-study)
  preserves the study's coefficients for the original board. No paired
  long case transfers to Livox Horizon.

The [diagnostics](../../README.md#diagnostic-reports) preserve point indices, splits,
errors and slopes. Selection on those same splits gives no independent
validation. Neither test establishes a continuous time interval.

### ADIS1647x figure comparisons at 25 °C

The [path study](../models/adis_paths.py) uses the [digitized vector
paths](../data/adis_paths.json). It tests an alternative to the original
quarter-decade sampling and leaves earlier rejections intact. The
[review](../reviewed/adis_paths_fit.json) includes every decision,
coefficient, source digest, and fit interval. These are retrospective
comparisons only. Keep the base profiles for their published inputs.

- ADIS16470 uses Rev. C, page 10, Figures 8 and 11 from 0.1 to 3,600 s.
  The single curve per sensor has no axis labels. Apply the same fit
  to all three axes. Keep the original configured white noise.

- ADIS16475 uses Rev. D, page 10, and ADIS16477 uses Rev. E, page 11.
  Figures 8–10 distinguish gyro ranges and Figure 11 supplies one
  shared accelerometer panel per family. Use the existing 0.1–1 s white
  estimates by axis and compare through 7,200 s. Shared panels supply
  one set of observations regardless of variant count.

Fit the slow terms on alternating path bins strictly between 1 s and
the upper limit. Use nonnegative variance amplitudes and minimize the
sum of fourth powers of log deviation residuals to penalize local misses.
Bins follow the plotted path and are correlated. Every axis uses 16
flicker components with assumed time scales from 1 to 10,000 s. Compare
flicker alone against adding stationary Gauss–Markov drift or bias
diffusion. Consider diffusion only when the median of the last three
training ordinates exceeds the final decade minimum by more than twice
the log reading allowance. Require at least 20% reduction in the fourth
root mean fourth power error for either extra term. Test 33 log-spaced
drift times from 1 s through half the fit limit and choose a common
time per sensor by the sum of fourth powers of the axis scores.
No previous drift amplitude is added a second time.

Withhold the profile if any axis misses a checked path bin by more than
0.15 log₁₀ decades or reverses a late change larger than twice the
reading allowance. Check the interval endpoints too. A separate flag
records sensitivity to reading precision. The ADIS16477-1 gyro X miss
of 0.159 decades prevents export of the 0.1–7,200 s fit. The six
remaining profiles reproduce the figure within this tolerance. A
[separate comparison from 1 s](../../README.md#what-the-two-hour-figure-fits-can-predict)
retains the resolved bend on ADIS16477-1. Two gyro axes remain
borderline near two hours. Both checks include data used for fitting.

For a forward check, **reselect** the processes and coefficients from
the first quarter of the time span, then measure RMS error on the rest.
On ADIS16475-1 gyro X, RMS log₁₀ error from 300 to 7,200 s falls from
0.986 to 0.054 with the retrospective model. The forward error is 0.141.
Accelerometer Y and Z exceed 0.15 on the forward check. The ADIS16470
model disagrees with separate gyro recordings even within the shared
time span. The comparison therefore grants no elapsed-time validity.
The same holds for inherited startup bias, calibration and thermal terms.

Run `python -m research.allan.models.adis_paths` with SciPy installed.
Compare `artifacts/research/proposed/adis_paths_fit.json` with the
reviewed file before [intake acceptance](../../README.md#accept-a-review).
The adjacent `adis_comparisons` folder contains inactive profile files
and independent simulation checks. Each check uses 512 paths with 16
adjacent windows, exact additive transitions at the configured output
rate and SI units. Compare the square root of mean simulated Allan
variance to the exact discrete prediction before output processing.
These checks establish numerical consistency only.

### ICM-20948 board fit

[Jain, Figure B.20, printed page 205](../../../examples/imu_profiles/scale-review.md#independent-measurements)
shows a 66 h board test at 100 Hz. The [digitization](../data/icm20948.json)
uses the measured PDF paths and their approximate 95% limits. The
[extractor](../capture/component_studies.py) excludes the author's fit.
There are 95 points per axis. Gyroscope deviation in °/h converts to
°/s by dividing by 3,600. Acceleration uses m/s². Neither ordinate is
variance. The 200 Hz chip configuration uses a different white input
from a density specified at 10 Hz noise bandwidth. Effective filtering
in the study remains unknown.

The [board comparison](../reviewed/board_fit.json) keeps the 100 Hz
short fit described above. Fit slow processes separately by axis, using
the same process types as the study. F denotes the model's finite-band
Allan target with 16 time scales from 1 to 10,000 s. R denotes bias
diffusion in rate units per square root second. G is a stationary
Gauss–Markov alternative. The white term stays fixed. Sum independent
variances and minimize squared log deviation errors, balancing occupied
decades and downweighting wide source intervals. These weights are
heuristics. The 1 s to record/10 screen ends near 23,042 s. For the
withheld check, refit through record/100 and predict the last decade of
the screen. Unweighted RMS errors in log₁₀ deviation follow.

| Axis | Chip | Board F + R | F + R withheld |
| --- | ---: | ---: | ---: |
| Gyro X | 1.048 | 0.073 | 0.296 |
| Gyro Y | 1.073 | 0.072 | 0.289 |
| Gyro Z | 0.979 | 0.059 | 0.263 |
| Accel X | 1.228 | 0.070 | 0.259 |
| Accel Y | 1.129 | 0.039 | 0.169 |
| Accel Z | 1.212 | 0.059 | 0.217 |

Table B.2 gives ranges across axes. The short-window white extraction
gives 0.391–0.412 °/√h and 0.0725–0.0763 m/s/√h, above the study's
0.34–0.36 °/√h and 0.060–0.064 m/s/√h. It uses a fixed short interval
and can absorb other contributions already present there. The specific
cause of the offset is unresolved. The board fit's gyro bias walk is
33.6–48.8 (°/h)/√h against 30–48 in the table. Its finite-band deviation
target is 12.7–14.7 °/h. Compare that scale with the 13–16 °/h instability
range separately from the table's 19–23 °/h flicker coefficient.
No table endpoint is assigned to an individual axis.

All six withheld scores exceed 0.15. Adding G improves some residuals
but cannot resolve the observed slopes or identify a unique physical
mechanism. Keep F + R as an experimental comparison only. Neither the
chip nor any host assembly inherits the board fit. The existing pooled
growth test retains its original inputs.

At 23,042 s gyro X is 1.65 times the board prediction. At 101,367 s
it is 0.943 times the board extrapolation, with room for just two whole
windows. The final digitized abscissa near 119,505 s even exceeds half
the nominal record. Keep it visible for transcription review and
exclude it from the fit and last eligible comparison. No elapsed run
duration is validated.

Run `python -m research.allan.models.board_fit` with SciPy to regenerate
`artifacts/research/proposed/board_fit.json`. Compare the parameters,
source hash, residuals and held-out decisions before replacing the
reviewed file and following [intake acceptance](../../README.md#accept-a-review).
The [catalog build](../../../docs/catalog.md) can simulate independent
native-grid blocks out to the last figure point without extending the
measurement record.

### Separate axis fits for previously withheld profiles

The [screen](../models/axis_transfer.py) revisits all 14 withheld pairs without
changing the original decisions. The [axis results](../../README.md#diagnostic-reports)
under `axis_screen` preserve both training splits, individual time grids,
source hashes, plot conditions and rejected fits. Treat all results as
retrospective sensitivity checks. Multiple drawings may show one test.

Each axis keeps its own configured white coefficient. F fits a positive
finite-band flicker target with 16 time constants from 1 to 10,000 s.
FR adds an independent bias walk. Fit even indices from the original
grid and check odd indices. Separately fit the first three quarters and
test the last quarter. Exclude later digitizations from both fits.

Compare change between the first and last original readings in the
300–7,200 s window. Require a rise larger than twice the axis reading
allowance before adding walk, a positive modeled change, more than 20%
improvement in alternating RMS over F, and lower final-quarter RMS.
Otherwise use F alone. Check the selected model on all axes.

- Alternating RMS must be below 0.15 decades and improve on white alone
  by more than 20%. Final-quarter RMS must be at most 0.15 decades.

- Late RMS must improve on white and be at most 0.15 decades. Each
  supplemental point must also be within 0.15 decades. Reject a wrong
  direction for resolved endpoint changes, including decreases.

- Flag scores that could exceed tolerance after adding the reading
  allowance. Rerun the full screen with 1,000 and 100,000 s upper
  correlation times to check sensitivity. Neither rerun selects a model.

Only **ADIS16577-2 and ADIS16577-3** pass on central readings.
The gyro changes are unresolved. Acceleration rises on all axes in
their shared Rev. 0 Figure 23. Both results depend on reading precision.
The shorter band also disqualifies the -2 case. Conversely, Pulse-20
passes only with the shorter band, and ADIS16507-1 only with the longer
one. There is no evidence to select those bands for those devices.
The Pulse-40 V2 gyro disagrees even with separate axis estimates.

The overlay uses the alternating training parameters. Dots show the
square root of mean simulated Allan variance, or mean variance when
that quantity is selected. Each scale uses 512 independent paths with
seed 37419. The generator restarts that seed across scales, so treat the
scales as dependent. Comparison to analytical results checks simulator
consistency. The separate figure tests assess hardware resemblance.
Neither test establishes a physical run duration.

### Retrospective figure reproduction

A second question applies to the 12 remaining withheld pairs. Can the
model reproduce the sampled curve once its later readings are known?
This exploratory check uses the same fixed white inputs, F and FR
basis and 0.15-decade tolerance. It leaves the forecast veto intact.

1. On each original grid, fit slow amplitudes on alternating points,
   swap halves and refit on the full original grid. Test each half fit
   on the opposite points and the full fit on every point. Check extra
   digitized endpoints every time. They never set the amplitudes.

2. Require every tested absolute log error to stay within tolerance.
   Check the direction of resolved changes from the first original
   reading at or after 300 s to the last original reading through 7,200 s
   and separately to the final digitized point. A change is resolved
   when it exceeds twice the plot-reading allowance.

3. Prefer F if it passes. Consider FR only for a net rise with the final
   point more than two allowances above the late minimum and the preceding
   point above that minimum. This is a shape approximation. A walk can
   compensate for the assumed flicker roll-off. The selected mechanism
   uses the whole curve, including endpoint information, so the checks
   provide no independent validation of model choice.

4. Require both sensors and all six axes. Retain the complete-grid
   amplitudes only in inactive alternatives. Flag results that could
   fail after adding the reading allowance to the largest point error.

| Nominal comparison | Largest tested error, decades | Sensitive to reading allowance |
| --- | --- | --- |
| ADIS16505-1 | 0.124 | Yes |
| ADIS16505-2 | 0.140 | Yes |
| ADIS16505-3 | 0.108 | No |
| ADIS16507-1 | 0.123 | Yes |
| Pulse-20 | 0.109 | No |

At the two plotted grid points bracketing 7,200 s in the four
Analog Devices cases, final fitted deviations range from 0.808 to
1.133 times the digitized ordinates across six axes. Pulse-20 lacks
that bracket. Across all five cases the largest discrepancy between
the simulated and discrete model deviations on the nine comparison
scales was 1.52% or less. The latter tests numerical implementation,
independently of agreement with a source.

The per-axis `replay` entries in [the diagnostics](../../README.md#diagnostic-reports)
keep both candidates, splits, residuals and exact time spans. The plotted
overlay defaults to the available span per axis. A source span can
contain gaps. Tables projecting accumulated errors through 24 hours
are conditional simulations only. Never splice a separate short fit
into these cases or transfer their fitted walks to another grade.

### Bounded figure check

The [window study](../models/window_fit.py) asks a different question for the
six ADIS16475 and ADIS16477 variants. How closely can an illustrative
model reproduce the 25 °C drawing over **0.1–7,200 s of averaging time**?
Both previous screens using the published white coefficient still fail.
This is a retrospective analysis after inspecting the source curves.
It does not qualify two hours of accumulated angle or velocity error.

1. Use the separate five-point white estimate on each axis. Fit F and
   FR using the original 15 quarter-decade readings above 1 s through
   about 5,623 s. Keep the 16-component, 1–10,000 s flicker assumption.
   Add bias walk only if the final training point rises above the
   minimum after 300 s by more than two reading allowances, the preceding
   point exceeds that minimum and FR reduces training log RMS by over 20%.

2. Check the [recorded path](../data/adis_paths.json) at all bin centers inside
   the window, at intermediate eighth decades and at 7,200 s. Read that
   final point from the digitized line in log coordinates. No 7,200 s
   ordinate enters the amplitude fit. The [960 readings](../../README.md#curve-and-fit-reports)
   include 480 calibration and 480 check points on 24 distinct traces.
   The two accelerometer panels are each shared by three variants.

3. Require a maximum absolute log error of 0.15 decades and the right
   direction from about 316 s to 7,200 s for changes larger than twice
   the reading allowance. Smaller trends can have unresolved direction.
   Requiring all six axes leaves **ADIS16477-2 and ADIS16477-3** as
   optional comparisons. Their peak errors of 0.149 and 0.144 decades
   could exceed tolerance under reading uncertainty.

4. Withhold the other cases. The shared ADIS16475 acceleration X and Z
   peaks reach 0.156 and 0.214 decades. The two -1 gyro X curves reverse
   late and yield errors of 0.273 and 0.268 decades near 6,400–6,600 s.
   The tests cannot identify a unique cause. A full-range fit remains
   unsupported even for the two retained alternatives.

Use `python -m research.allan.models.window_fit` to recreate the CSV and
`python -m research.allan.ledger --refit` to verify the archived inputs
and results. The [per-axis records](../../README.md#diagnostic-reports) retain both
candidate amplitudes, peak locations, endpoint ratios and decisions.
The bounded overlays and exported comparisons stop at 7,200 s.

### Machine-control stress test

The five Caterpillar assemblies and Trimble GS510, GS520 and EC520
share the GS520 engineering assumptions for nominal bias. None supplies
a measured long-term drift law. The alternative asks how strongly the
answer depends on recovery toward zero over an assumed 300 s scale.

Move the stationary drift's initial variance into the independent startup
draw. Replace the restoring update with a walk with drive `sqrt(Q / dt)`, where
Q is the original per-step innovation variance and dt the sample period. This preserves the prior variance and
the variance of the fresh random input. It changes state evolution and
long-term error. No extra stationary term remains. Large accumulated
angles are unwrapped. The resulting rise is hypothetical and supplies
no evidence about the eight assemblies or bounds on their performance.
Only nominal settings receive this stress test.

### Reproducing the comparison

`python -m research.allan.ledger --refit` recomputes the fits and
projections without writing them. For an intentional review update,
`python -m research.allan.models.run_scenarios` regenerates both JSON files.
Review changes before proposing new digests in the ledger.
After generating the scale review, run
`python -m research.allan.validation.export_scenarios` for the offline profiles,
per-axis diagnostics and modeled trends in
`artifacts/catalog-scales/run-scenarios.zip`.

Each projection gives the per-axis standard deviation of the first
integral under independent additive processes and configured startup
uncertainty. The discrete transition uses the native sample grid and
is checked against 512 simulated paths. The comparison excludes
clipping, rounding, deterministic motion errors, changing temperature
and external corrections. It gives neither a navigation error nor an
upper bound. Keep the selected result, alternative and assumptions
together using the [catalog API](../../../docs/catalog.md#compare-a-longer-run).

## Catalog evidence limits

The [profile register](../../README.md#curve-and-fit-reports) covers all 160 hardware profiles
and both references, with separate gyroscope and acceleration rows.
Run `python -m research.allan.horizons` after generating the numerical
reports. It refuses a missing or stale report. The directory's **Time
horizon evidence** section filters by hardware and exports JSON. It
includes local extensions with unknown evidence unless reviewed.

| Source | What the available time evidence supports |
| --- | --- |
| Analog Devices and SBG | The original fit used 45 profiles across 24 identities. Three more legacy Pulse-40 profiles have provisional readings. Some figures cover several suffixes. |
| Xsens | One independent three-hour study, with about 962 s of common XYZ averaging times on acceleration and 966 s on gyro. |
| Apple | XR was recorded for four hours, 4 and 13 Pro for eight. XR has provisional Y readings and 4 has provisional XYZ readings. No plotted trace was established for 13 Pro. |
| Honeywell | All 54 profiles lack a matched digitization. The [HG1700, HG1930 and HG4930 studies](../../../examples/imu_profiles/scale-review.md#what-the-honeywell-measurements-show) omit the grade. Their records remain separate. |
| Livox | M3DGR supplies assembly coefficients without a fitted time domain. The component proxies do not establish assembly performance. |
| BMI088 and ICM-20948 | Separate board studies at 100 Hz, lasting 12 and 66 hours. The component controls assume 200 Hz. BMI088 also offers the reported 100 Hz study fit. Keep these tests separate from installed hardware. |
| ICM-42688-P | One gyro axis in two groups of four, with unknown axis identity. |
| Other components, LiDAR assemblies and machine sensors | No qualifying trace for the selected hardware. Donor data stay separate. |
| Ideal and human references | Mathematical or illustrative comparisons only. |

Blank source times mean unknown. For each axis with a matched trace,
`figure_comparison` includes the source digest, actual first and last
times, final observed deviation divided by predicted deviation and
contiguous brackets where the configured additive prediction is within
0.15 log₁₀ decades at adjacent digitized points after allowing for the
[plot-reading sensitivity](../../../examples/imu_profiles/scale-review.md#figure-resolution). These are retrospective
comparisons. They cannot validate unobserved behavior between points,
electronics, temperature response or accumulated navigation errors.
Single passing points do not establish brackets. Repeated source hashes
are shared evidence. The numerical discrepancy column is the maximum
absolute fractional deviation between ensemble and analytical Allan
deviation across the tested axes and twelve times, excluding zero targets.

No offered configuration has a screened hardware interval. The separate
`long-fit-v1` column gives eligibility under the experimental resolver.
A pair with equal endpoints means one eligible reading only. At 7,200 s
the centerlines alone admit four gyro and six acceleration fits.
Allowing for reading precision leaves only Pulse-80 and Pulse-80 OEM
on either channel. Both rely on the same source images.
The original fit screen admits no two-channel case at four hours.
Additional source readings now allow a four-hour comparison for
15 offered profiles. All underpredict both sensors on at least one
axis each. No profile has an established physical run limit.

## What passed

Q3 here means numerical verification for zero input, fixed orientation,
nominal sample period and no temperature stimulus. The December 2026 run
covered 162 configurations with 1,084,320,000 native intervals in total.
The BMI088 board study adds 720,000 intervals. Qualification covers the selected
draw only for profiles with random parameters.

| Maximum relative difference at two hours | Gyroscope | Accelerometer |
| --- | ---: | ---: |
| Allan deviation | 2.97% | 2.97% |
| Integrated error RMS versus expected standard deviation | 9.79% | 11.79% |
| Fixed-axis position RMS versus expected standard deviation | — | 9.76% |

The longer checks use the same 512-run method for all 162 configurations
and the ten separate experimental alternatives. The table below shows
the largest absolute relative discrepancies across nonzero predictions
on all axes of the 162 configured profiles. Each column compares a
simulation ensemble with its discrete mathematical expectation.

| Window | Gyro Allan deviation | Accel Allan deviation | Angle RMS | Velocity RMS | Fixed-axis position RMS |
| --- | ---: | ---: | ---: | ---: | ---: |
| 4 h | 2.57% | 2.88% | 10.23% | 9.99% | 10.20% |
| 8 h | 3.27% | 3.17% | 8.56% | 10.29% | 8.71% |
| 12 h | 3.18% | 3.42% | 9.67% | 10.41% | 11.22% |
| 24 h | 3.44% | 2.77% | 10.22% | 10.19% | 9.75% |

Each requested duration is rounded to a whole native sample count.
JSON keeps both `requested_s` and actual `tau_s`. The two-hour native
stream and its electronics checks remain unchanged. Treat 4–24 h results
as model projections. Only the ICM-20948 component has a reviewed
six-axis trace bracketing 24 hours. A 24-hour stationary
record cannot itself supply a 24-hour Allan deviation.

Allan deviation is the square root of mean simulated Allan variance.
The integrated errors above include startup bias. They measure different
quantities. For example, a constant startup offset contributes an
angle proportional to time while cancelling from Allan differences.
Angle is unwrapped. Double integration assumes fixed axes and no
navigation corrections. No gravity coupling or estimator is simulated.

## How to reproduce

Run from the repository root. The first command parallelizes the native
pass over built-in profiles. Skip it to run sequentially with the second
command alone.

```bash
python -m examples.qualification.horizon_native
python -m examples.qualification.horizon --reuse-native
python -m research.allan.long_profiles
python -m research.allan.validation.qualification
python -m research.allan.horizons
python -m scripts.ci catalog
```

Pass the same local `--include` or trusted `--plugin` arguments to the
second and sixth commands when extending the catalog. The offline
catalog loads matching results with each profile's chart data. Rebuild
after code, dependency, figure or configuration changes. The optional
native cache is under `artifacts/native-horizon/`. The qualification
requires near-integer rates whose rounded one-second counts tile the
rounded two-hour sample count. Exact simulated durations are recorded,
including the 7,200.000144 s period accumulation on some 600 Hz profiles.

Under `artifacts/horizon/` the profile files contain SI rates, integrals
and double integrals in XYZ order. The native arrays put acceleration
first. The summary CSV has twelve times per axis and profile. The figure
comparison CSV identifies the relevant source hashes, recorded times,
observed and predicted end-to-start ratios, and experimental alternatives.
A missing source or alternative produces no corresponding measurement.
The qualification label does not establish physical calibration.

## Native record

Each profile runs for two hours in bounded batches. The accelerated
path uses the simulator's initialized state, NumPy draw order, process
transitions, clipping and quantization. At zero input with no thermal
stimulus the deterministic channel transformation vanishes. The
specialization works in SI before output encoding. It uses a fixed
sample interval instead of differencing floating-point timestamps.
It does not exercise changing truth, saturation under large inputs
or temperature response. No clipping events occurred in this run.

At the start, one hour and the final second the next 32 samples are
checked against the scalar simulator restored from a serialized
checkpoint. The acceptance tolerance is 1e−10 absolute in SI plus
1e−7 relative. The accelerated path also checks exact restart parity.
The rest of the native samples use the batched recurrence. One-second
means retain state continuity. Native overlapping Allan estimates
stop at 450 seconds, leaving 16 full averaging intervals. Direct
position accumulation weights the samples within each second.

## Longer Allan estimates

For 1, 10, 60, 300, 900 and 1,800 seconds and 1, 2, 4, 8, 12 and 24 hours,
generate 512 independent paths with 16 consecutive windows each.
At two hours per window each path represents 32 hours. At 24 hours it
represents 384 hours. The reported integral uses only the first window. Different
scales use separate seeded ensembles. Only adjacent window means
are differenced. The 15 differences per path share observations.

The exact discrete transition propagates the process endpoint,
integral and double integral jointly by binary composition of the
native state and innovation covariance. Rates are held constant
inside each native interval. A stationary component starts in its
invariant distribution. Walks start at zero. White noise uses the
configured covariance. The flicker bank uses the simulator's component
normalization. Startup is a single draw per path. Independent variance
contributions add. Monte Carlo estimates use draws from the composed
covariance and the production Allan estimator. Tests independently
check composition against the direct native innovation weights.

These ensembles describe additive processes before clipping and
quantization. A Gaussian quadratic form has relative variance at
most two. The regression guard uses six times the conservative
relative standard error sqrt(2 / 512) on mean squares across paths.
It is a software check. P10, P50 and P90 describe simulation spread,
without confidence claims about fitted hardware parameters.

## Where measured behavior differs

On the original fitting grid, 12 of 24 manufacturer figure matches have
readings spanning two hours on both channels. Even those figures can be shared
across suffixes. Compare only the available positive readings between
300 and 7,200 seconds. The endpoint ratios describe changes between
observations. They do not identify the process responsible for a rise.

ADIS16470 gyro rises by about 33% from 316 to 3,162 seconds. The
baseline falls by about 37%. The stationary experimental fit falls by
about 5%. Its source axis is unspecified. None of these observations
measures two-hour performance. The 16 inactive figure fits have separate
two-hour analytical and ensemble results, without continuous native
qualification or promotion. See the [fit review](review.md) for the
withheld candidates and the limitations of short records.

## Sensitivity to an omitted bias walk

For hardware channels without a configured bias walk, open **Projections
through 24 hours → Sensitivity to an omitted bias walk**. This experiment
asks how a slow error could change the answer. Two hours is a chosen
stress point, not a manufacturer specification. We set the extra
independent walk's Allan variance equal to the configured additive
variance at that point, separately on each axis. The resulting
two-hour deviation is √2 times the original by construction.

For m native samples of interval Δt the unit driving variance contributes
Δt (2m² + 1) / (6m) to Allan variance under the post-update convention.
Divide the anchor variance by this factor to obtain the hypothetical
driving variance. For each requested horizon propagate that same walk
using the exact discrete transition, adding its independent variances
to the configured Allan and integral variances. Download horizon JSON
for the SI driving densities, anchor and resulting standard deviations.
No source coefficient or exported simulation configuration changes.
This is a sensitivity calculation, neither a confidence interval nor a
worst-case bound. Run-to-run scatter under one configuration answers
a different question.

For ADIS16470 the five gyro readings from about 316 to 3,162 s rise
33% while the baseline falls 37%. The separate screened flicker and
bias walk fit rises 35% on those same points. The original trace ends
near 3,162 s. The independent gyro panels disagree enough to withhold
the entire gyro fit from strict use. This study cannot identify the
physical cause of the rise or justify a two-hour prediction.

## Experimental long-duration profiles

On a nominal device page, the **Long-duration fit** line stops at the
last eligible reading. Open **Projections through 24 hours** to compare the
endpoint changes and download a runnable experimental profile. The
horizon JSON includes the alternate native run, SI variance components,
ensemble statistics, source hashes and baseline comparison under
`long_fit`. The earlier stationary fit remains a separate experiment.
Only the ten accepted alternatives have downloadable configurations.

The [axis review](../../README.md#curve-and-fit-reports) covers the 24 built-in devices
in the original figure fit. The measured comparison now also includes
other studies, extended endpoints and additional axes. The generator reuses the alternating-point
solutions in [the growth study](../models/growth.py). It replaces baseline
time-varying bias terms while preserving white noise, startup,
electronics and sampling. F uses a bank of 16 stationary components
with assumed correlation times from 1 to 10,000 seconds. FR adds
independent bias diffusion only where the original growth screen
favored it over simpler models. The coefficients are fitted quantities.
The data cannot distinguish all competing causes of slow drift.

Require both sensors to pass. Log RMS uses base ten and the original
figure units. Require less than 0.15 decades on alternating validation
ticks and more than 20% improvement over baseline. A separate fit
using the first three quarters must predict the remaining quarter
within 0.15 decades. On every available axis the selected fit must
also improve over baseline and stay within 0.15 decades across the
available 300–7,200 second readings. This last diagnostic includes
training points. These are engineering screens on correlated figures,
without independent hardware validation. Check endpoint ratios too.
Small residuals can coexist with different slopes.

- ADIS16470 gyro rises by 35% in the new fit versus 33% in the
  figure. The accelerometer fit falls by 9% versus a 3% observed rise.
  Both two-hour values are extrapolations.

- Both channels span two hours for ADIS16500, ADIS16501, ADIS16507-2,
  ADIS16507-3 and the two Pulse-80 variants. Shared curves limit
  conclusions about individual suffixes. ADIS16575-2 and ADIS16576-2
  lack accelerometer coverage at two hours. ADIS16576-3 lacks both.

- Pulse-20 misses the late accelerometer Z threshold. Pulse-40 V2
  and the ADIS16475 and ADIS16477 variants fail the last-quarter
  check. Keep these uncertainties visible until longer independent
  stationary recordings establish axis behavior and filtering.

The third command writes experimental profiles and a report of the original
fit screen to `artifacts/long-profiles/`. Use the resolver for current
eligibility. The ADIS16470 gyro fit matches parts of the original figure
but loses its entire interval when checked against repeat data. The
unchanged configuration remains available for research. Each candidate uses
CRC32 of the device identifier followed by `/long-fit-v1` as native
seed. For each window the NumPy seed sequence contains that seed,
sensor index (gyro zero, accel one) and duration in seconds. The
additional 8% Allan deviation regression tolerance checks simulation
agreement across all twelve windows. It does not bound hardware error.

```python
from imu_error_model import load_profile_document

fit = load_profile_document("artifacts/long-profiles/ADIS16470.json")
```

## Local checks at two hours

Regenerate the packaged figure index with
`python -m research.allan.validation.qualification` after updating digitized
curves or their fits. The [time check](../../../docs/catalog.md#check-evidence-for-a-requested-time)
checks the requested neighborhood separately from the pooled RMS.

Six experimental profiles have two-channel coverage at 7,200 seconds.
Only Pulse-80 and Pulse-80 OEM meet the local 0.15-decade limit on
every reported axis. They share a figure. For ADIS16500, ADIS16501,
ADIS16507-2 and ADIS16507-3, gyro Y predictions at 5,623 and 10,000
seconds are 50–68% of the printed values. Their accelerometer fits
match the centerline but lose support above 5,623 s when tested
against plot resolution. The ADIS16575-2 and ADIS16576-2 gyro intervals
also stop at 5,623 s under that test. A failed screen does not imply that
a different error process has been identified.

## Axis-specific gyro flicker

Run `python -m research.allan.models.axis_sensitivity` with SciPy to regenerate
the [axis sensitivity results](../../README.md#curve-and-fit-reports). The four source
figures report X, Y and Z separately after ten hours of settling at
25 °C. The two pairs of nearly identical traces provide limited
independent evidence. The source hashes identify the digitizations in
[the figure study](../reviewed/fits.json).

The experiment holds the published-walk white coefficients and the
16-component flicker bank (1–10,000 s) fixed. F denotes the flicker
Allan target in °/h at 100 s. R denotes bias diffusion in °/h/√s.
The control fits one F and three R values. The alternatives fit
three F values alone or three F and three R values. All use positive
or zero amplitudes and log residuals. No nominal profiles change.

| Device | Source, page 11 | Y tail RMS, shared F and separate R | Y tail RMS, separate F and R | X prediction / figure at 10,000 s, separate F and R |
| --- | --- | ---: | ---: | ---: |
| ADIS16500 | Rev. A, Fig. 7 | 0.276 | 0.063 | 1.63 |
| ADIS16501 | Rev. B, Fig. 7 | 0.248 | 0.090 | 1.51 |
| ADIS16507-2 | Rev. A, Fig. 8 | 0.248 | 0.086 | 1.52 |
| ADIS16507-3 | Rev. A, Fig. 9 | 0.276 | 0.063 | 1.63 |

The table uses the first floor(0.75 × sample count) digitized times
for fitting. The remaining times determine tail RMS in decades.
Separate F alone gives Y tail errors of 0.149–0.212 decades.
Separate F and R pass the 0.15-decade tail RMS screen on every
axis, yet X misses the local tolerance at 10,000 seconds.

A second test trains through 3,162 s and withholds both points around
two hours (5,623 and 10,000 s). Here the separate F and R model gives
0.016–0.058 decades RMS. The predicted ADIS16500 X deviation at
7,200 s shifts from 8.42 to 5.41 °/h between these training windows.
The alternating-point split includes one neighboring point during
fitting and cannot independently test both neighbors.

For each separate F and R fit, the simulator propagates
all three axes together using the configured native sample interval
and the exact block transitions described above. Across
36 checks, simulated two-hour deviations differ from the discrete
predictions by at most 2.07%. These checks cover implementation
agreement only. They establish neither joint triad covariance nor
hardware performance. Keep the sensitivity fits outside the
qualification index pending independent stationary measurements
with temperature histories.
