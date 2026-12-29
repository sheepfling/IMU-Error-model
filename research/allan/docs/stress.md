# What the long-run comparisons can tell us

An IMU that models white noise alone predicts a decreasing Allan
deviation even if the actual instrument has drift. A constant startup
offset vanishes in adjacent-window differences, yet its accumulated
angle or velocity error grows linearly. Compare both the Allan curve and
the integrated error when deciding whether an omitted process matters.

See the [study links](../../../examples/imu_profiles/scale-review.md#additional-figure-sources)
and [source checksums](../../README.md#source-and-decision-tables) for the exact editions.
Start with the [two-level register](../../README.md#source-and-decision-tables).
Use `model_coverage` for a particular profile. Review the packaged
`run_scenario` first. Use `stress_case` explicitly to test an
additional assumption. The cases here are inactive, have no approved
hardware duration and cannot pass a strict horizon check. They never
replace a published coefficient, the selected model or the previous
[fit decisions](../../README.md#source-and-decision-tables).

The 27 cases cover 25 devices and two further L515 output rates.
Ten use individual figures, five use the relative shape of a component,
four use a different chip in the same technology class, two change
the persistence of an existing drift assumption, five test the HG1700
family's reported acceleration walk and one tests the HG9900
correlation time. ADIS16477-2 and -3
also have a [separate bounded comparison](horizon.md#bounded-figure-check).
That comparison still ends at 7,200 seconds of averaging time.

## Checking the same readings

Use `case_checks.csv` to compare the selected profile with each optional
configuration. Join to `case_traces.csv` by device, profile, role and
averaging time. The [calculation](../validation/paired.py) replays the additive Allan
equations at the actual printed times. It checks the selected predictions
against the archived evidence before comparing the alternative. The model
uses continuous kernels. Both columns exclude output electronics.

Of the 114 alternatives, 42 have at least one comparable trace and 37
have at least one complete two-sensor comparison against primary figures.
The other 72 have no matched reading here. For example, a Honeywell
assumption can have a documented basis without a measured curve for
that grade. Blank results carry no numerical score. Provisional panels
and separate studies cannot fill missing primary axes. A separate
disagreement includes a borderline result on a comparable trace.

For each requested time use the exact reading or the two enclosing
readings. Drop gaps larger than half a decade, uncertain endpoints and
brackets that extend outside a declared case window. An unnamed axis
requires identical XYZ predictions. No missing ordinates are
interpolated. The eight short cases use only 0.1 to 1 s. At 0.25 and
0.5 s all eight match their six primary traces. The nominal models
miss at least one trace each. There is a separate study disagreement
at each time. Board studies used 100 Hz and cannot qualify the catalog
settings at 200 Hz.

The table counts longer-run alternatives with a two-sensor comparison.
Two ADIS16477 variants have two alternatives apiece at the earlier times.
One device has unnamed traces among the earlier comparisons. The last
five rows use XYZ on both sensors. Several variants share plots. Each
row is a different cohort.

| Averaging time | Hardware | Cases | Configured close | Alternative close | Smaller peak error |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 s | 14 | 16 | 5 | 15 | 9 |
| 10 s | 24 | 26 | 15 | 25 | 8 |
| 60 s | 27 | 29 | 1 | 28 | 28 |
| 5 min | 27 | 29 | 1 | 25 | 28 |
| 15 min | 27 | 29 | 0 | 24 | 29 |
| 30 min | 25 | 27 | 0 | 21 | 27 |
| 1 h | 21 | 23 | 0 | 15 | 23 |
| 2 h | 19 | 19 | 0 | 13 | 19 |
| 4 h | 10 | 10 | 0 | 3 | 10 |
| 8 h | 1 | 1 | 0 | 0 | 1 |
| 12 h | 1 | 1 | 0 | 0 | 1 |
| 24 h | 1 | 1 | 0 | 0 | 1 |

**Close** requires every primary trace in the neighborhood to pass the
existing 0.15-decade test with its coordinate allowance. The peak is
the largest absolute log₁₀ deviation ratio across axes, sensors and
neighbors. Bound each log ratio using its reading allowance and any
printed interval. Take the maximum lower and upper absolute errors.
Count a reduction only if the new upper bound lies below the old lower
bound. Overlap is inconclusive. These bounds describe reading sensitivity.
They do not assign probabilities to model errors.

**Shared sources.** In `case_sources.csv`, each row groups complete cases
at the same averaging time by the exact gyro and accelerometer file
digests. The short-input and longer-run tests stay separate even at 1 s.
The `members` field preserves each device, profile, role and result.
One file can contain separate grade-specific plots. Different files can
also reuse readings. These group counts describe source reuse and cannot
establish the number of independent tests.

At 2 h the 19 cases use ten pairs of source files. In five groups all
alternatives are close. In four groups none are close. The ADIS16507
group is mixed. Only the -1 variant is close. At 4 h the ten cases use
six pairs, with four groups showing no match and two showing mixed
results. A shared datasheet does not justify copying a result from a
different grade.

**Two-hour misses.** Divide the reading by the prediction. The six
alternatives outside tolerance all predict too little at their largest
miss. The times locate the actual source points on either side of
7,200 s.

| Device | Axis | Time (s) | Reading / alternative |
| --- | --- | ---: | ---: |
| ADIS16500 | Gyro Y | 10,000 | 2.01 |
| ADIS16501 | Gyro Y | 10,000 | 1.77 |
| ADIS16507-2 | Gyro Y | 10,000 | 1.78 |
| ADIS16507-3 | Gyro Y | 10,000 | 2.01 |
| ADIS16577-2 | Gyro Z | 10,000 | 1.44 |
| BMI088 | Accel Z | 8,601 | 2.45 |

The 13 close cases include six ADIS stress tests, four figure replays,
one component comparison and the two Pulse-80 fits. Only the Pulse-80
pair has both sensors within the [experimental fit screen](horizon.md#local-checks-at-two-hours)
at 7,200 s. Both use the same figures. ADIS16477-2 and -3 use their
separate stress cases here. Their bounded comparisons end at 7,200 s
and cannot use a later neighbor. This check reuses fit material and
cannot qualify any elapsed run.

**Direction.** Within the preceding decade use the innermost available
points bracketing its two boundaries. Require at least half a decade of
coverage with no internal gap. A rise or fall must survive both endpoint
allowances and any reported intervals. Compare model changes on those
exact endpoints. The sign alone says nothing about the size of the change.

Across the 114 axis comparisons for the 19 devices, 63 rise, three fall
and 48 lack a resolved direction. The selected models follow none
of the rises. Alternatives follow 56 rises and all three falls. Seven
still fall where the printed curve rises. They are gyro Y on ADIS16500
and ADIS16507-3, acceleration Z on BMI088 and acceleration X and Y on
both Pulse-80 entries. On the shared Pulse acceleration plot these rises
are just 0.014 and 0.016 decades. A close local value can still have the
opposite slope.

**Longer extrapolation.** ICM-20948 has the only two-sensor coverage at
8–24 h. At 10 s its component case increases the peak error. At 2 h the
same case is close. At 85,983 s the predicted gyro Z deviation is about
4.82 times the reading. The [66-hour board record](../data/icm20948.json) is
very short relative to this averaging window. Do not transfer this
comparison to a LiDAR assembly or treat the upturn as validation.

### Does a shared bias model explain the misses?

The [prefix test](../models/forecast.py) now repeats the same calculation with one
set of slow coefficients per triad. Compare `forecast_shared.csv` and
`forecast_shared_both.csv` against `forecast.csv` and `forecast_both.csv`.
In all four files, the starting white coefficient belongs to the
selected catalog profile. These controlled experiments vary the
sharing of slow terms independently of the optional cases. In particular, some stress cases
also change the white input or add a reverting process.

Take exactly the same early readings on each axis. Keep every time and
white coefficient as printed or configured. A shared fit minimizes the
sum of squared log residuals across XYZ with a common F, or a common F
and R. It does not average the observed curves or correlate the simulated
axes. Each reading gets equal weight. The per-axis fit estimates these
amplitudes independently. F is the finite flicker target and R drives
unbounded bias walk. The 16 correlation times still span 1–10,000 s.

Withhold the two neighbors of the target and all later readings.
Stop training by one half or one quarter of the target time. Reject a
shared fit if any training ordinate would reach the earliest withheld
time on another axis. The table requires every named axis on both
sensors to meet the reading-adjusted tolerance. It counts nominal
profiles and includes repeated publications.

| Target | Profiles | FR shared, half | FR per axis, half | FR shared, quarter | FR per axis, quarter |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2 h | 19 | 3 | 8 | 0 | 2 |
| 4 h | 10 | 0 | 1 | 0 | 0 |
| 8 h | 1 | 0 | 0 | 0 | 0 |
| 12 h | 1 | 0 | 0 | 0 | 0 |
| 24 h | 1 | 0 | 0 | 0 | 0 |

F alone yields no two-sensor matches here. With FR only the two
Pulse-80 entries pass both training lengths at 2 h. Shortening the
assumed bank to 1,000 s removes even that result in the
[band sensitivity check](../../../examples/imu_profiles/scale-review.md#can-a-fit-transfer).

For the four ADIS gyro Y misses above, the ratio of reading to FR
prediction at 10,000 s is 1.62–1.84 with shared coefficients and
1.03–1.15 with separate coefficients across the two cuts. Pooling
therefore obscures a difference in these plots. It cannot account for
all errors. ADIS16577-2 already has axis-specific flicker, and its
gyro Z remains low. The [earlier split tests](horizon.md#axis-specific-gyro-flicker)
also show how fitting separate walk terms can overpredict gyro X.
No fitted time constant or walk drive becomes a hardware specification.

## Individual figures

[Source readings](../../README.md) retain the original units.
[All candidate scores and fitted parameters](../../README.md#diagnostic-reports)
use SI units, with angles in radians. The `direct` records identify
each sensor, axis, source, record length if known, averaging times, error
allowance, predictions and split. Shared panels count once as evidence.
The same acceleration drawing is reused for three ADIS suffixes.

1. Estimate an effective white coefficient N as the geometric mean of
   each short deviation times the square root of its averaging time.
   Use actual points from 0.1 to 1 s. For Pulse-40 V2 start at 0.009 s.
   Only four gyro X points appear before 1 s, all below 0.06 s. Do not
   fill the gap with invented readings.

2. Above 1 s use the nearest actual reading to each occupied quarter
   decade center. Where a duration is available, omit scales beyond
   one tenth of it from calibration. This heuristic limits thinly
   supported tails. It is no guarantee of statistical independence.

3. Hold N fixed. Fit positive amplitudes in log deviation using
   [the same variance kernels](../models/growth.py) as the other figure studies.
   W keeps white alone. F adds finite flicker with 16 correlation
   scales from 1 to 10,000 s. R adds independent bias diffusion and
   G adds reverting bias. Compare W, F, R, FR and FG. F and G have
   rate or acceleration units. R has those units per square root second.
   G uses a 25-point logarithmic search for the correlation time.

4. Require a 20% RMS improvement for additional terms. Admit an
   unbounded walk only with a resolved rise over the last sampled
   decade and a positive fitted late slope. Use a threshold of the
   larger of 0.08 decades or twice the reading allowance. Retain a
   reverting term only for a resolved decline or a shoulder that
   also improves the late test, with an interior time and room to
   see a turnover. One correlation time per triad means a weaker
   shoulder may be omitted. See [the explicit selection rules](../models/trend_stress.py).
   These are sensitivity choices. A rise alone cannot identify diffusion.

5. Refit the selected terms to the first 75% of slow bins and score the
   remainder. Selection already used the whole curve. A small tail RMS
   cannot establish forecast skill. Check the complete available ADIS
   paths separately, including points between the selected bins.

### Error and direction

Each of the first two columns gives the root mean square of the six
axis RMS errors over original samples spanning the calibration interval.
The last two give the worst individual peak (including ADIS path centers)
and the worst refitted tail RMS. All errors are absolute or RMS
log₁₀ deviation differences. 0.15 decades is a factor of about 1.41.
A prefix error of 0.322 decades corresponds to about a factor of 2.1
on the log RMS scale. No reading allowance is added in this table.

| Figure | Selected catalog model | Stress reconstruction | Peak | Tail RMS | Gyro X/Y/Z additions | Accel X/Y/Z additions |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| ADIS16475-1 | 0.689 | 0.032 | 0.144 | 0.322 | FG/FR/FR | FR/FR/FR |
| ADIS16475-2 | 0.709 | 0.033 | 0.120 | 0.322 | FR/FR/FR | FR/FR/FR |
| ADIS16475-3 | 0.730 | 0.028 | 0.120 | 0.322 | FG/FR/FR | FR/FR/FR |
| ADIS16477-1 | 0.655 | 0.028 | 0.145 | 0.187 | FG/FR/FR | FR/F/F |
| ADIS16477-2 | 0.676 | 0.031 | 0.135 | 0.249 | FR/FR/FR | FR/F/F |
| ADIS16477-3 | 0.698 | 0.025 | 0.135 | 0.117 | FG/FR/FR | FR/F/F |
| BMI088 | 0.349 | 0.036 | 0.143 | 0.191 | R/F/FR | FR/FR/F |
| iPhone 4 | 0.294 | 0.033 | 0.132 | 0.255 | F/F/F | F/F/R |
| Pulse-40 V2 | 0.465 | 0.024 | 0.091 | 0.155 | FG/F/FR | F/FG/FR |
| MTi-630 | 0.464 | 0.063 | 0.189 | 0.271 | F/FG/FR | W/FG/R |

For ADIS16475-1 the fitted gyro X contribution turns over as Y and Z
rise. The other variants keep their own directions. The BMI088 board
study ran at 100 Hz and the target runs at 200 Hz. Filtering is unresolved.
The Pulse-40 V2 study cannot be assigned to the original Pulse-40.
The [IILABS case](../../lidar/README.md#xsens-mti-630-consistency-check)
still misses both X traces by more than the local tolerance at some
times. Acceleration X gains no supported slow term in this comparison.

### An independent phone study

Kos et al., Figure 4
shows one iPhone 4. Keep its six traces separate from the six-phone
summary and the other study by Niu et al. The [96 marker boxes](../data/iphone4_kos.json)
give the source image objects, calibration, units and plotted XYZ
values at one second. The chart has 16 dyadic points per axis from
1/64 to 512 s. The values described in the text use a different grid.
The paper gives a 10,000 s recording. The 100 Hz model setting is a
separate assumption. Applying this reconstruction to the other study
gives 0.143–0.276 decades RMS over the compared samples. The last
acceleration Z prediction is 3.82 times the other reading.

## Transfers

A brand is never the selection rule. The transfer list in
[stress_cases.py](../models/stress_cases.py) checks exact device, identified
component, technology, white coefficients and output period. It rejects
a changed configuration or an already active slow model. Keep the
target white input N. Scaling a relative shape to that input assumes
proportional errors and independent axes. No source interval transfers.

### BMI085 and RealSense L515

The [two editions](../data/bmi085.json) contain 828 central readings across
eight panels, including repetitions of the same data. Retain the original
vector paths, band vertices, tick locations and edition identities.
Bakalli et al. 2021 and the
2023 edition
show matching ordinates but different horizontal labels. Use the later
Figure 1. It reports X only, eight 12-hour series at 200 Hz and 20 °C.
The later Figure 6 example and first plotted path in Figure 1 differ
by about 200 in gyro variance. The acceleration ratio varies and the
example's replicate identity is unclear. No absolute conversion from
these ordinates enters a profile.

Under the Haar convention,
each half of the support is one averaging window. Divide the dyadic
sample scale by twice 200 Hz. Use the square root of wavelet variance
and divide each series by its own effective N estimated at 0.16, 0.32
and 0.64 s. This cancels a common vertical scale factor within a trace.
Fit seven traces and score the eighth, cycling through all eight.
Use 12 scales at 1.28–2,621.44 s. The last three sparse scales remain
outside model selection. This checks relative shapes conditional on
short noise.

| Channel | White alone | F | R | FR | F on sparse tail | Selected F/N (1/√s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gyro X | 0.307 | 0.064 | 0.113 | 0.066 | 0.230 | 0.09423 |
| Accel X | 0.600 | 0.044 | 0.183 | 0.043 | 0.163 | 0.28138 |

RMS errors are in decades. The small acceleration gain from adding
a walk falls below the 20% criterion. F applied to all axes gives a
gyro Allan target around 4.75 °/h at 100 s, above the
preliminary flyer
figure of less than 2 °/h. The definitions may differ. No product
specification is changed. On the Oxford example,
a separate three-hour recording sampled at 100 Hz, acceleration RMS
errors are 0.153, 0.392 and 0.064 decades on X, Y and Z. The Y
prediction at the last compared point is just 15% of the reading.
The [source paths](../data/bmi085_oxford.json) preserve XYZ and the partial
archive status. Never treat this time dependence as verified for
the component or any L515 rate.

#### Reading the Oxford guides

Buchanan (2023), Figure 2.5 on printed page 22 (PDF page 31),
also shows fitted lines over the three acceleration traces. The
[guide record](../data/bmi085_guides.json) keeps the six symbols, segment
endpoints, vertical rules and axis colors apart from the
[observed paths](../data/bmi085_oxford.json). Both use the same coordinate
grid and partial document hash. A circle or star marks a coefficient,
so counting it as an extra observation would score part of the fit
against itself.

The [extractor](../capture/bmi085_guides.py) averages the starting vertices of
each marker outline. A star's bounding box would shift its center.
Each center is within 0.001 PDF point vertically of its line. The
log slopes are approximately −0.499 and +0.500. One vertical PDF point
corresponds to 0.0165 decades. The path reading allowance of 0.025
decades also accounts for horizontal placement. Neither check estimates
the uncertainty of the underlying experiment.

Read the falling guide at 1 s for N in m/s²/√Hz and the rising guide
at 3 s for the bias walk strength K in (m/s²)/√s. For independent white
noise and bias walk the continuous Allan variance is N²/τ + K²τ/3.
The two contributions match at τ = √3 N/K. This time refers to the
guide model alone. Use the original 100 Hz traces for this comparison.

| Axis | N | K | Equal contributions (s) | RMS, own guides | RMS, largest coefficients | Last ratio, own | Last ratio, largest |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| X | 0.001161 | 0.00004880 | 41.2 | 0.032 | 0.310 | 0.918 | 2.286 |
| Y | 0.001906 | 0.0001216 | 27.2 | 0.103 | 0.103 | 1.149 | 1.149 |
| Z | 0.001412 | 0.00003613 | 67.7 | 0.078 | 0.327 | 1.438 | 4.830 |

The thesis discusses using the worst axis. The second calculation
applies both largest coefficients (Y) to all three axes to show the
cost of that choice. RMS is the root mean square of the log₁₀ ratio of
prediction to trace over 31 sampled vertices per axis, about 0.1 to
1,000 s. The last ratios use the actual final vertex on each trace.
The six intercepts and all 186 comparisons are available in
`bmi085_intercepts.csv` and `bmi085_replay.csv`.

This is an in-sample reconstruction. The recording covers three hours,
the plot gives no gyro comparison, and the host assembly is unidentified.
It cannot establish a two-hour averaging limit or supply an L515 or
200 Hz component calibration.

### Livox Horizon and MEMS class comparisons

For Horizon use the median ratios of F and R to N across the three
BMI088 study axes, including zeros. The donor is the identified
component. The board axes and installed axes cannot be aligned reliably.

For ICM-40609-D, IAM-20680HT and the two Ouster Rev 7.1 proxies,
the stress comparison instead uses the [ICM-20948 study](../data/icm20948.json)
at 100 Hz for 66 hours. Require vibratory MEMS, a reviewed component
mapping, 100 or 200 Hz target output, and effective donor white
coefficients within a factor of two of each target axis on both
sensors. The study also needs a resolved rise on each axis. This
choice deliberately tests a substantial rise. The distributions of
drift within this class are unknown.

| Study | Gyro F/N (1/√s) | Gyro R/N (1/s) | Accel F/N (1/√s) | Accel R/N (1/s) |
| --- | ---: | ---: | ---: | ---: |
| BMI088 | 0.07276 | 0.003041 | 0.07193 | 0.002920 |
| ICM-20948 | 0.54860 | 0.03330 | 0.71207 | 0.04918 |

The two studies differ by factors of 10.95 and 16.84 in relative
walk drive. Comparable white noise cannot narrow that uncertainty.
The ratios are conditional examples, with no probability attached.

## Persistence

ICM-42688-P and the original Pulse-40 already use reverting bias.
Keep the variance at startup and the per-sample innovation variance.
Remove reversion as an explicit counterfactual. No later model, related
chip or additional bias amplitude supplies these values. The separate
[Honeywell review](horizon.md) keeps MEMS and ring-laser mechanisms
distinct and does not assign any of these chip ratios to them.

## HG1700 acceleration walk

Two studies of HG1700 units show a rise in accelerometer Allan
deviation. Neither identifies a catalog suffix. Use the [original
curves](../data/related.json), [printed coefficients](../data/coefficients.json) and
[per-axis comparisons](../../README.md#diagnostic-reports) together. Each study has
three accelerometer and three gyro panels. The reconstructions apply
the terms in each table separately to the same plotted averaging times.

- Hou used two hours at 100 Hz. Table 5.4 gives acceleration walk
  coefficients of 0.7637, 1.1572 and 3.3514 (m/s/h)/√h on X, Y and Z.
  The register retains the printed ± estimates. Table 5.3 contains
  daily gyro quantization estimates. They do not form a continuous
  week of measurements.

- Yi used eight hours at 100 Hz with a quadratic temperature correction.
  Table B.7 estimates the walk over 40–200 s. The X, Y and Z values are
  2.39, 2.78 and 2.40 × 10⁻⁵ (m/s²)/√s. The spectral fit in B.12
  and the adopted model in B.15 omit this term. The adopted model
  retains a bias coefficient of 0.0001360 m/s².

For the five AG grades, start with the persistent-offset comparison.
Keep each grade's white noise and initial bias variance. Hold the
initial bias constant and add an independent acceleration walk.
Use the median of Hou's axes divided by 3,600 × 60, giving
5.3574 × 10⁻⁶ (m/s²)/√s. This tests the smaller of the two reported
medians. The axis correspondence is unknown, so the comparison uses
one coefficient for the triad. The gyro has no added walk. Do not
transfer this result to the HG5700 or HG9900. Their accelerometers
differ. The [thermal study](../../evidence/README.md#hg5700aa01-at-different-temperatures)
also uses a different HG1700 grade.

The table shows the range across five grades and three axes of RMS
log₁₀ acceleration deviation error in decades. The score includes
original samples from 5 s to one tenth of the respective record
(720 or 2,880 s). Shorter and later samples are scored separately
in the data file. These ranges show sensitivity to the model and
the choice of study. They have no confidence level.

| Trial | Hou | Yi |
| --- | ---: | ---: |
| Nominal stationary drift | 1.320–2.190 | 1.140–1.683 |
| Same innovations without reversion | 1.407–2.283 | 1.328–1.869 |
| Persistent initial offset | 0.242–0.591 | 0.837–0.912 |
| Persistent offset and Hou median walk | 0.095–0.290 | 0.375–0.442 |
| Persistent offset and Yi median walk | 0.164–0.595 | 0.155–0.194 |
| Persistent offset and finite flicker from Yi's B | 0.203–0.404 | 0.262–0.327 |

The smaller coefficient improves agreement with Hou and still
underpredicts Yi. The larger value reverses that tradeoff. The flicker
trial assumes a finite band and an Allan target of √(2 ln 2 / π) times
B. None of these comparisons establishes a unique process, a grade
assignment or a 24-hour accuracy claim.

## HG9900 correlation time

Brody et al. describe two simulation conventions, 100 s and 3,600 s.
They chose 100 s after comparing simulated one-hour drift to expected
drift. Neither time is a measured autocorrelation time. The catalog
defaults to 3,600 s. The separate 100 s experiment holds all other
inputs fixed at their catalog values, including both startup variances,
the stationary bias variances and the 300 Hz sample grid. Changing
the time constant changes the innovation variance required to keep the
stationary spread fixed.

Each entry below divides the 100 s result by the 3,600 s result. The
Allan columns use averaging time. The integrated columns use the same
number of seconds as elapsed run time, starting from the initial draw.
The model uses identical parameters for X, Y and Z. See [source
cells](../data/simulation_inputs.json), [formulas and native block simulation](../../../examples/qualification/horizon.py)
and [source studies](../../../examples/imu_profiles/scale-review.md#additional-figure-sources).

| Seconds | Gyro Allan deviation | Accel Allan deviation | Angle SD | Velocity SD |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 1.000 | 1.801 | 1.000 | 0.999 |
| 60 | 1.002 | 4.870 | 0.999 | 0.957 |
| 600 | 1.012 | 1.596 | 0.968 | 0.810 |
| 7,200 | 0.774 | 0.267 | 0.943 | 0.810 |
| 86,400 | 0.606 | 0.172 | 0.990 | 0.963 |

The faster reversion produces larger acceleration differences across
adjacent minutes and smaller differences across adjacent hours. At two
hours the projected velocity standard deviation changes from 2.21 to
1.79 m/s. The startup offset still accumulates in the integral even
though it cancels from adjacent-window differences. The trial is a
sensitivity check and cannot justify choosing the lower result.

Two source details matter. Brody's Table 2 sets the HG9900 acceleration
white term to zero in that simulation. The catalog keeps its nonzero
input. In Sequeira et al., four entries in the HG9900 row of Table 1
carry a footnote identifying HG1700 as the donor. They include both
bandwidths, velocity random walk and output frequency. The paper's
constant-per-flight bias draws cannot establish bias dynamics. No
amplitude, timing or bandwidth from that table is transferred.

The Honeywell comparison also tests the processing settings from
[Kjørsvik et al., Table 1](../../../examples/imu_profiles/scale-review.md#additional-figure-sources).
The `other_` columns in `honeywell_axes.csv` use a 600 s gyroscope time
constant and a 1,200 s accelerometer time constant. Only the two times
change. For the nominal HG9900 at 24 h, the resulting angle standard
deviation is 0.0991° compared with 0.1000° for the catalog setting.
The respective velocity spreads are 21.47 and 22.01 m/s. These differences
measure sensitivity to a processing assumption. The study supplies no
independent measurement of the HG9900 bias autocorrelation.

## Can changing the bias fit fix the curve?

Read the [whole-trace checks](../../README.md#source-and-decision-tables) before
fitting another coefficient. Each row concerns the continuous expectation
at the actual printed times. A successful local comparison can coexist
with a mismatch elsewhere. The register has 547 profile and trace pairs.
The same source can appear under multiple profiles and suffixes.

Two limits apply to independent additive white noise, stationary
Gauss–Markov drift, the finite flicker bank and bias walk.

1. **White input.** No positive additional variance can bring a
   prediction below N/√τ. If that value exceeds a reading, first check
   the noise convention, axis, filter and configuration. An unassigned
   axis cannot supply this test when configured inputs differ.

2. **Shape.** In log₁₀ time, the slope of log₁₀ deviation for each term
   lies between −½ and +½. The sum of variances produces a slope that
   averages those slopes with nonnegative weights. For two observations
   subtract half their log time separation from their absolute log
   deviation difference. After allowing for reading margins, any
   remaining excess must be shared between the endpoints. At least one
   prediction must miss by half this excess or more. Take the largest
   bound over all pairs without interpolating across gaps.

The check allows reported pointwise intervals and documented coordinate
shifts in the model's favor. A value over 0.15 decades triggers a flag.
This threshold screens the ability to reproduce a drawing. Sampled
estimates, filters and nonlinear electronics can violate the bound even
when the additive process is appropriate. The absence of a flag gives
no evidence for a particular fit or run duration.

Of 282 primary comparisons, 15 exceed the shape limit and another 47
fail the fixed white input check. Among nominal profiles the counts are
8 and 14 out of 158. The three main shape conflicts are the shared
ADIS16475 acceleration Z panel, Pulse-80 and OEM gyro Y and Z, and MTi-630
gyro X. The [MTi-630 result](../../lidar/README.md#the-aggregate-fit-and-the-axis-readings)
depends on pixel placement. Of the other 265 comparisons, 216 are the
same 72 ADIS16470 gyro traces under three parameter choices. Keeping
their respective white inputs puts 208 of these 216 above tolerance
somewhere. Several traces exceed the prediction later in the run.
A low estimate at one time cannot justify raising the entire curve.

### Testing a steeper short-time response

A possible mechanism is independent boundary error on an angle or
velocity. Let its standard deviation be q in radians or m/s. Two
neighboring increments share a boundary. Their error variance is
2q² and lag-one covariance is −q². Subtracting adjacent average rates
gives coefficients 1, −2, 1 on the three boundaries. Halving that
difference variance gives 3q²/τ² in Allan variance. The integrated
error telescopes to the last boundary minus the first and has variance
2q². This mechanism is distinct from rounding each reported rate.
See the [second-difference reference](../../../examples/imu_profiles/scale-review.md#additional-figure-sources).

The [diagnostic](../../README.md#diagnostic-reports) holds each underlying model
fixed. Fit one nonnegative q using log deviation through 1 s, refit on
alternating early points and score the remainder. Keep the later readings
separate. Extend the coordinate sensitivity to allow slopes of magnitude
one. A simulation of 65,536 independent paths gives normalized variances
2.0003 for increments, 3.0001 for Allan and 2.0129 for the first integral.
Lag-one covariance is −1.0000. This tests the mathematics only.

| Panel with existing comparison | q | Peak through 1 s | Alternate points | Extra pixels or vertices | Later peak |
| --- | ---: | ---: | ---: | ---: | ---: |
| ADIS16475 acceleration Z | 18.32 µm/s | 0.199 | 0.196 | 0.249 | 0.161 |
| MTi-630 gyro X | 17.70 µrad | 0.199 | 0.198 | — | 0.126 |
| Pulse-80 gyro Y | 5.66 µrad | 0.013 | 0.013 | 0.038 | 0.110 |
| Pulse-80 gyro Z | 6.10 µrad | 0.014 | 0.012 | 0.034 | 0.096 |

The peaks are absolute log₁₀ deviation errors with the coordinate
allowance added. The first two rows use the figure stress cases and
the last two use the existing experimental fit. The [new Pulse-80 readings](../data/pulse_interleaved.json)
retain 11 disjoint column neighborhoods per visible axis. All X positions
remain unassigned. The two visible axes are consistent with this trial,
including the extra pixels. The nominal white model with q still misses
the later Y and Z traces by over a decade. Both suffixes share one image.
None of these results identifies native encoding, quantization, filtering
or a particular error source. Reusing pixels from one test cannot provide
independent validation. No q has been added to a profile.

## Short-time figure check

Use the [short-window register](../../README.md#source-and-decision-tables) to check
the selected profile against each retained trace between 0.1 and 1 s.
The first and last readings give the actual span. One study can supply many
traces and multiple profiles can use one trace. Count the readings once
when assessing the diversity of the evidence.

The register tests individual readings at their actual averaging times.
It flags a mismatch if any absolute log ratio exceeds 0.15 decades
plus that reading's extraction allowance. The sensitive group includes
values within the allowance of the threshold and locations dependent
on a recovered endpoint. Otherwise, check for a single point or a gap
larger than half a decade before calling samples close. The 282 primary
rows include 76 sets of close samples, 73 sensitive comparisons, 60
mismatches, 21 single points and 52 without readings in this interval.
The other rows keep provisional and repeated studies separate. No
result here establishes continuous coverage or a physical run limit.

For white rate noise, log₁₀ of deviation times the square root of
averaging time should be constant. The best constant in maximum
absolute log error is the midpoint between the extremes. Half the
spread is therefore the smallest possible peak error for **any**
white coefficient at the sampled centers. This calculation needs
at least two readings. It excludes digitization uncertainty and
does not select a replacement coefficient.

The [Pulse data](../data/pulse_columns.json) retain the 5,457 column scores
from the six original plots. We checked for a continuous colored
stroke in a 25-pixel neighborhood, a clear center on both sides and
separation from previous windows. Of the 65 extra samples in
`pulse_short.csv`, 53 are new and 12 come from the earlier endpoint
check. All use the original tick locations and axes. These checks
share the source figures with the fit. The mean can be hidden by
another trace or the spread lines.

* The visible Pulse-40 V2 gyro readings from 0.119 to 0.955 s are
  64–65% of the nominal prediction on Y and about 43% on Z. A change
  of level could match each slope within 0.005 decades. This leaves
  the discrepancy with the specification unresolved.

* The Pulse-80 Y and Z readings from 0.111 to 0.954 s require at least
  0.224 decades of peak error on each axis under a white-only model.
  Changing only the coefficient cannot recover the early slope.
  The OEM entry shares the figure.

* Neither gyro plot offers a sufficiently clear X mean over this
  interval. No Y or Z reading substitutes for X. In particular, a
  hidden X trace cannot establish symmetry.

## Verification and reproduction

The [numerical checks](../../README.md#diagnostic-reports) use the native discrete
transitions from [the horizon study](../../../examples/qualification/horizon.py).
For each axis and averaging factor, run 512 trials of 16 adjacent
windows, seeded with 37419. Reset between scales and reuse the seed
for paired comparisons. No separate blocks are joined into a single
record. Compare the square root of mean Allan variance with the
native prediction. Compare the first integral separately. It
represents an uncorrected angle or velocity error starting at
initialization. Temperature excursions, motion, clipping, rounding
and navigation feedback are outside this calculation.

Across 27 cases, two sensors, three axes and nine durations from
1 s to 24 h, the largest relative discrepancy was 1.64% in deviation
and 11.33% in first-integral standard deviation. The continuous
additive deviation and native prediction differed by at most 0.00065%.
These 1,458 checks concern numerical behavior only. The extrapolation
can still differ substantially from another experiment.

Use the [cache and replay commands](../../README.md#replay-the-source-readings)
to check the complete collection. For individual readers, the recovered
files are named by SHA-256. Set `YU_PDF` to the Yu conference paper,
`KOS_PDF` to Kos and `BUCHANAN_PDF` to the Oxford thesis. The Oxford
file can be the recorded prefix or a longer file with an identical
prefix. Only the prefix is read.

```sh
python -m research.allan.capture.tabulated --sources artifacts
python -m research.allan.capture.simulation_sources --sources artifacts
python -m research.evidence.ipnt --pdf "$YU_PDF"
python -m research.allan.capture.bmi085 artifacts/source-pdfs
python -m research.allan.capture.additional_figures --phone "$KOS_PDF" --oxford "$BUCHANAN_PDF"
python -m research.allan.capture.bmi085_guides --pdf "$BUCHANAN_PDF"
python -m research.lidar.xsens_curves --images artifacts/source-images
python -m research.allan.models.endpoint --images artifacts/source-images
python -m research.allan.capture.pulse_visibility --images artifacts/source-images
```

Use the following checks without downloading anything. The first command
rebuilds and compares the fits using the stored coordinates. The second
writes `run-scenarios.zip` alongside the existing scale review. Keep the
review JSON with the corresponding inactive parameter document.

```sh
python -m research.allan.ledger --refit
python -m research.allan.validation.export_scenarios
```

To rebuild after changing underlying readings, regenerate the figure
index and review the [proposed ledger change](../../README.md) first.
Run `python -m research.allan.models.stress_cases` to update the cases and
diagnostics, review the resulting input hashes and then rebuild
`python -m research.allan.validation.closeout`. A regeneration alone does not
authorize an evidence upgrade.

## Honeywell growth comparisons

Use `growth_case` for an additional sensitivity test on 21 nominal
configurations and 15 other conditions. Select each condition by its
profile key. Its own white noise and bias inputs set the comparison.
The original model remains available for every condition.

| Configurations | What changes | What sets the size |
| --- | --- | --- |
| HG1700 AG58/59/60/61/71 | Acceleration walk on top of the persistent initial offset | Yi B.7 median 2.40 × 10⁻⁵ (m/s²)/√s, compared separately with Hou above |
| HG5700 AA01/BA01/CA01 and HG9900 | Remove the restoring force from each channel's stationary drift | The selected grade's own assumed stationary spread and correlation time |
| HG1120, HG1125, HG1930 and HG4930 AS36/BS36/CS36 | Release only the slowest (10,000 s) component of the existing finite-band alternative | The component's calibrated spread and assumed time constant |
| HG1120 `full_temperature` (3), HG1930 `standard` (3) and HG4930 `ten_year` (9) | Release the same slow component of the selected condition's bank | The condition's own bias scale and assumed time constants |

The HG1120 comparison uses fixed full-temperature inputs. The HG1930
comparison preserves the roll and pitch/yaw noise differences. The
HG4930 full-life comparison uses its own grade without importing the
walk from an unidentified unit. The models simulate neither temperature
cycles nor aging. The nine `random_walk` profiles isolate white noise.

The HG1700 gyro keeps its persistent initial draw. A constant offset
cancels in Allan differences and still affects the accumulated angle.
Yi fitted the acceleration coefficient over 40–200 s with a temperature
correction and omitted it in the adopted model. Using it over hours is
a deliberate extrapolation. Neither study determines a gyro walk for
these grades.

For the other groups let the original stationary component have
standard deviation σ, time constant c and native sample interval Δt.
Keep its initial draw and replace its evolution with an independent
walk of density σ√((1 − exp(−2Δt/c))/Δt). This matches the original
one-step innovation variance. It leaves open whether real drift
continues, reverses or changes with environment. For the finite bank,
recompute the target at the new geometric center to retain exactly the
other 15 amplitudes and time constants. Keeping the original slow
component as well would count the same innovation twice.

The initial draw travels in the configuration's turn-on field. Use
`engineering_runs` to adjust independent startup uncertainty without
removing this draw. The constant part contributes σ²T² to accumulated
variance. The walk contributes q²Δt³n(n+1)(2n+1)/6 for n post-update
samples and driving density q.

Run `python -m examples.qualification.growth` to generate
`artifacts/growth-checks.json`. At 2, 4, 8, 12 and 24 hours, compare
512 seeded paths with the analytical additive variances. Each path
uses native-step Gaussian transitions aggregated into 16 consecutive
blocks. Allan differences use adjacent block means. Accumulation uses
only the first block. Thus a 24-hour averaging time uses 384 simulated
hours per path, while the integral covers 24 hours. This checks
mathematical consistency only. It excludes clipping, quantization,
navigation corrections and physical sensor validation.
