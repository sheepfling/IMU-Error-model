# Can earlier readings predict long-term IMU noise?

**Use the source-backed coefficients for the error terms they describe. Test slow drift separately.**
The available evidence supports comparing the two calculations. It does
not support assigning a probability to either calculation or advertising
a day of physical accuracy. An upward turn in Allan deviation can motivate
a diffusion test. Its presence alone cannot identify the mechanism.

Run `python -m research.prediction` from the checkout with the development
dependencies installed. This checks the accepted intake, then runs offline
from the stored readings. It writes `artifacts/catalog-review/prediction/`
and a reproducible `prediction.zip` in that folder. The calculations use
SciPy only in research. The installed model guide and static site need no
optimizer. The command leaves profile values and intake decisions unchanged.

## Read the result for one device

1. Find the two nominal rows in `review.csv`. `primary_status` describes
   the available gyro or acceleration figure. An empty miss count means
   there was no comparable late reading. Check `separate_panels` before
   concluding there is no other evidence.

2. Read `selected_terms`, `extended_source`, `extended_changes_white` and
   `extended_limitation`. The growth experiment can change the white
   input too. Match the two configuration digests to the exact models.

3. In `trace-errors.csv`, select the axis and the time region. Values
   are Allan **deviations**. A negative signed error means underprediction.
   Inspect the underlying readings, omissions, units, conditions and
   exact prediction arrays in `predictions.json`. Keys use device,
   sensor and printed axis. An unnamed trace stays unnamed.

4. Use `model_guide(device).project(seconds)` from
   `imu_catalog.qualification` or the separate evidence bundle's
   `run-windows.csv` for elapsed-time error. Compare as-configured startup
   with a known offset, then substitute a measured residual if available.
   These are open-loop additive standard deviations. Duration validation
   requires an independent test of accumulated errors under the stated
   initialization, temperature and correction policy.

Averaging time τ, the recording duration, and the elapsed projection time
are independent fields. The primary comparisons never fill gaps, identify
a startup distribution, assign a safe operating duration or turn a
component measurement into assembly validation. A 24 h projection is
available even when the physical run limit is empty.

For comparisons outside the primary figures, see the
[independent recording checks](independent.md). They include the HG1700
correlation study and four installed IMU streams. Keep these results
separate from the counts below. A family recording cannot independently
qualify every grade that shares the same comparison.

## Evidence at long averaging times

The frozen review covers 81 physical devices. Of 162 nominal device
channels, 34 have eligible primary readings at τ ≥ 2 h. Another 20 have
only earlier eligible readings, six use provisional figures and 102 lack
a matched primary figure. The late readings come from 20 devices, all
MEMS. The last point is at about 85,983 s. None reaches exactly 86,400 s.

| Averaging time | Source groups | Readings including shared figures |
| --- | ---: | ---: |
| 2 to under 4 h | 6 | 144 |
| 4 to under 8 h | 2 | 36 |
| 8 to under 12 h | 1 | 12 |
| 12 to 24 h | 1 | 30 |

Only the ICM-20948 study contributes after eight hours of averaging.
It reports a 66 h record. The primary data contain no late readings for
a specific Honeywell ring-laser grade, a phone, a LiDAR assembly or
machine-control hardware. A result on an industrial MEMS module cannot
be used as a navigation-grade ring-laser prediction.

### Retrospective comparison

Every nominal channel with late readings uses white noise alone. At
all 222 eligible late points the nominal prediction is less than half
the reading, even with favorable reading margins. The existing full-axis
growth alternatives miss two low and none high at this threshold.
At a factor of 1.5 they miss eight low and six high. The source-balanced
logarithmic RMS changes from 1.536 to 0.111 decades. These alternatives
can use the same drawings for parameter selection. Their small residuals
measure reproduction of those figures. They do not establish transfer
to new hardware, a different environment or a future run.

**The two cases can both be too low.** In `pair-checks.csv` the source
lies above both predictions at 65 of 222 late readings across five of
the six groups. It lies below both at zero. The calculation allows
the most favorable source band and digitization margin. Of the 65,
11 still lie outside the catalog tolerance of 0.15 log₁₀ decades,
eight exceed a factor of 1.5 and two exceed a factor of two.
`gap_factor` measures the separation between the nearer edges of the
two ranges. A value of one means they overlap. The two predictions can
straddle the reading while each misses it. The growth test supplies
neither a worst case nor a statistical bound.

### Predictions with later readings withheld

These tests start from the nominal white coefficient N except where
explicitly fitted. Each row scores only original points above the cutoff.
Low and high count clear misses by more than a factor of two. The residual
is log₁₀(prediction / reading), averaged as described below.

| Test over τ ≥ 2 h | Points | Low | High | Signed | RMS |
| --- | ---: | ---: | ---: | ---: | ---: |
| White plus walk equal to white at 2 h | 222 | 222 | 0 | −1.250 | 1.297 |
| Fit flicker and walk through 100 s | 218 | 14 | 96 | +0.343 | 0.602 |
| Fit flicker and walk through 1,000 s | 222 | 20 | 9 | −0.039 | 0.359 |
| Refit white, flicker and walk through 1,000 s | 222 | 105 | 13 | −0.082 | 0.318 |
| Select a structure within the first 1,000 s | 222 | 142 | 0 | −0.431 | 0.610 |
| Fit flicker alone through 1,000 s | 222 | 144 | 0 | −0.369 | 0.475 |
| Same flicker fit, add walk at 1 h | 222 | 38 | 4 | −0.032 | 0.266 |
| Same flicker fit, add walk at 2 h | 222 | 87 | 0 | −0.161 | 0.322 |
| Same flicker fit, add walk at 4 h | 222 | 116 | 0 | −0.261 | 0.390 |

The last three experiments equalize walk variance with the entire
white-plus-flicker parent at the named τ. They test sensitivity to the
choice of crossover. They do not replay an individual catalog growth
case. The 1 h setting improves pooled RMS while missing more points low
than fitting both amplitudes. Picking a common crossover on this table
would reuse the test evidence. The 100 s experiment has four fewer
test points because one needs an adequate training prefix.

In the separate `early_flicker` pair check, the 1 h and 4 h crossover
experiments both undershoot 120 of the 222 later readings and both
overshoot 12. Varying the assumed crossover alone can miss in either
direction. Neither experiment saw these later ordinates when fitting.

### Can a related device supply the missing dynamics?

The source library holds 150 named traces across eight source groups.
Each donor supplies an F+R fit with its own N held fixed. Its fit quality
and first and last averaging times remain in the library, including poor
fits. An eligible donor needs six readings over at least one decade and
a last reading at or above 1,000 s.

Hold out the entire target source group, including all suffixes, both
channels and both Pulse-80 identities where applicable. Compare only
the same channel, packaging, technology and catalog grade. Family
transfer stays within a family. Class transfer requires a different
family and a known grade. Both exclude unknown technologies and
unnamed axes. The class labels describe the catalog's classification.
They confer no certification. The same manufacturer alone is insufficient.

Within each source group take the median donor F and R ratios to its
white input or its tabulated stability scale, separately for F and R.
Then take the median across groups and multiply by the target scale.
Identical uses of one panel and white input count once. Stability is a
scale for this experiment. Its printed definition may differ, including
a minimum read from the target Allan figure. A transfer using that scale
is conditional on it. It is a weaker test of independence.

| Pool and scale | Allowed N factor | Late readings | Low | High | Log₁₀ RMS |
| --- | ---: | ---: | ---: | ---: | ---: |
| Same family, stability | 4 | 69 | 0 | 6 | 0.119 |
| Same family, stability | 2 | 69 | 7 | 6 | 0.134 |
| Other family, stability | 4 | 78 | 19 | 5 | 0.282 |
| Other family, white | 4 | 78 | 17 | 25 | 0.543 |

Each result involves only three target groups. The first uses ADIS165xx
and SBG Pulse variants. For 36 readings the target time exceeds the
longest donor time. The other-family late targets are all industrial
Analog Devices modules. Compare methods on matching targets in
`transfer.csv` and `trace-errors.csv`. The pooled rows do not establish
a general family or class prior.

## What rules out a stronger walk?

For each nominal axis, hold the remaining additive variance V₀ fixed.
An independent bias walk with nonnegative driving amplitude q contributes
q²τ/3. For an allowed deviation interval [L, U], intersect the inequalities

```
max(0, 3 (L² − V₀) / τ) ≤ q² ≤ 3 (U² − V₀) / τ
```

over all readings in the region. A negative upper limit means the other
terms already exceed the allowed value at zero walk. A positive lower
limit above the upper limit also rules out a solution. The calculation
replaces an existing diffusion amplitude once. It preserves stationary
terms, including the finite flicker bank, in V₀.

In `walk-ranges.csv`, **possible** uses the most favorable reading within
the supplied interval, expanded by the digitization allowance. **Robust**
requires agreement for every value in that interval. Both allow the same
±0.15 log₁₀ decades as the catalog screen. `feasible` means some q works.
`compatible` tests the actual q. The result is an in-sample constraint
on one coefficient. It is neither a fitted distribution nor a confidence
interval.

For the BMI088 acceleration Z growth case, Huang et al. Figure 9 gives
a conflict even under the favorable rule. At 20,970 s the lower limit
is 1.024 × 10⁻⁵ (m/s²)/√s. At 1,947 s the upper limit is 9.057 × 10⁻⁶
(m/s²)/√s. The configured test uses 4.716 × 10⁻⁶ (m/s²)/√s. No single
walk drive reconciles both. The two large late misses occur beyond
one tenth of a 12 h recording, near its outer useful extent. The study
uses 100 Hz and this chip sensitivity test uses 200 Hz. Keep the
discrepancy open. The [separate 100 Hz board profile](../../lidar/README.md#bmi088-board-study)
uses the authors' Table III estimates.
A point near the end cannot select a new physical drift process.

## Separate studies

`panels.csv` compares earlier readings from one panel against both its
own later points and other panels for ADIS16470, BMI088, ICM-42688-P
and ICM-20948. Some panels share units or a publication. Their comparison
conditions are included on each row. Keep these studies separate from the
primary trace counts.

Hou and Yi report HG1700 without a specific grade. Fit N, F and R on
pooled axes from 5 to 120 s. The median of the three acceleration-axis
signed errors on the other study is −0.686 decades for Hou → Yi and
+0.640 for Yi → Hou. Even using a median published acceleration drive K
from the entire training study retains the opposite signs. This last
test scores only the other study. The recording lengths and temperature
treatment differ. Yi removed a quadratic temperature trend. Neither study
identifies a particular AG grade or qualifies the ring-laser class.

## Reproduction details

- The intake lock digest, input units, exact training/test arrays,
  digitization margins and source provenance are in `predictions.json`.
  The 158 primary traces span ten source groups and 4,437 readings.
  ADIS16475/77, ADIS16500/01/05/07, ADIS16575/76/77 and the two Pulse-80
  identities each form one group. A repeated digest across groups fails
  the run. Repeated points and neighboring averaging times are dependent.

- Exclude provisional panels, endpoint readings sensitive to horizontal
  position, τ above 24 h and 2τ longer than a known record. Preserve
  gaps. The SBG Pulse-40 V1 figure has a variance heading and unsquared
  units. Its 2.87-fold terminal discrepancy is provisional. The V2 figure
  belongs to a distinct revision. Its primary readings end before 2 h.

- Use the package's continuous additive Allan kernels. Independent
  variances add before taking a square root. W denotes the fixed white
  input. N as a fit variable replaces W. F denotes the finite-band
  target with 16 modes between 1 and 10,000 s correlation time.
  G fits stationary standard deviation and profiles 25 correlation
  times from max(1 s, first τ) through ten times the last training τ.
  R denotes bias-walk diffusion. Startup cancels within a run.

- The optimizer fits positive amplitudes by weighted log residuals.
  `prefix_100` and `prefix_1000` try W alone and all seven nonempty
  subsets of F, G and R with W. Fit on the first three quarters of
  the prefix, score the rest and choose the simplest structure within
  reading tolerance of the best inner score. Reject grid-edge G fits.
  Refit using the prefix alone. Fixed comparisons keep their named
  structure. The outer test never selects the structure, grid or weights.

- Within each window give occupied decades equal initial weight.
  Multiply by min(1, record length / (10τ)) when the length is known.
  For a source envelope of width d log₁₀ decades also multiply by
  1 / (1 + (d / 0.30)²). These are sensitivity choices. They provide
  no estimate of independent degrees of freedom. Central residuals
  can be large inside broad source bands.

- `summary.csv` averages per-trace mean square errors within each group,
  then equally across groups, before taking the square root. Signed
  errors and miss fractions use the same group weights. Counts include
  repeated variants. The paired white score uses the same test points.
  Omitting each group in turn indicates sensitivity to source selection.
  The pooled late row overlaps the four time bins. Avoid summing both.

- Reconsider a default only after checking identity, units, white
  conventions and test setup, reproducing all active processes in the
  simulator, and checking direction and size of errors on distinct data.
  A source fit alone supports an engineering comparison. A physical
  duration claim still needs independent elapsed-error observations.
  An absent startup distribution or an unavailable grade remains unknown.
