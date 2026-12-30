# What independent recordings can tell us about slow drift

**Keep both model runs.** The configured model and the growth scenario
sometimes miss in the same direction. At other times they disagree by
orders of magnitude. Neither is a calibrated bound. The evidence below
does not establish a physical 2–24 h run duration for any grade.

Run `python -m research.prediction` from the checkout. The report uses
the same nominal configurations as the catalog and keeps these diagnostic
checks outside the primary forecasts. Read the following files together.

| File | Question |
| --- | --- |
| `field-sources.json` | Which published or deposited readings were used and how were they scaled? |
| `field-points.csv` | What did each configuration predict at the actual averaging times? |
| `field-checks.csv` | How large were the errors in each direction? Can a different walk drive alone cover the readings? |
| `field-forecasts.csv` | Can early readings predict the shape of the same stream from 100 to 999 s? |
| `field-summary.csv` | Which models miss low or high when each trace is counted once? |
| `field-limits.csv` | Can white noise and diffusion alone match every deposited averaging time? |
| `field-projections.csv` | How far apart do matching mechanisms move over 2–24 h? |
| `event-test.json` | Could a single change in the recording mimic an increasing Allan deviation? |
| `ring-laser.csv` | How sensitive are simulated Z-axis angle and velocity to the assumed dynamics and startup? |

## How much does a good curve match tell us about a day of operation?

**Two models agree closely with all 9,999 readings on the CPT7 gyro Z
trace. Their 24 h angle predictions differ by a factor of 7.18.** This
is an HG4930 in an installed system. The recording leaves the grade
unspecified. Use this example to test the choice of process, without
assigning either parameter set to AN01 or AN04.

| Gyro Z model | Largest deviation factor | Angle σ at 2 h | Angle σ at 24 h |
| --- | ---: | ---: | ---: |
| Continuing bias walk | 1.2000 at 484.5 s | 0.261° | 10.62° |
| Stationary bias with a 2 h correlation time | 1.1988 at 304.6 s | 0.274° | 1.48° |

Both use the same effective white input, 1.12129 × 10⁻⁵ (rad/s)/√Hz,
fitted to the log-spaced readings below 100 s. The first uses the
largest diffusion compatible with a factor of 1.20 on this trace,
1.26335 × 10⁻⁸ (rad/s)/√s. The second **replaces** diffusion by
stationary drift with equal short-lag driving intensity. The two-hour
correlation is an illustrative trial. The stationary standard deviation
is q √(t_c/2), where q is the first model's drive and t_c the trial
correlation time. The stationary state starts in equilibrium. The walk
starts at zero. Neither has a separate startup offset. This distinction
also matters to the angle comparison.

The angle columns give the standard deviation of the unwrapped
integrated rate before output processing or corrections. Both elapsed
times are beyond the last observed **averaging** time of 999.9 s.
Usable recording duration is unresolved. The data cannot establish
accumulated angle accuracy under either hypothesis.

### What happens if the agreement test changes?

Keep the same white estimate and vary only the nonnegative walk drive.
The factors below apply in both directions at every original averaging
time. These choices are sensitivity tests. They carry no probability.

| Largest allowed factor | Compatible 24 h angle σ for this pair of terms |
| --- | --- |
| 1.10 | No solution |
| 1.20 | 9.06° to 10.62° |
| 1.25 | 7.33° to 14.79° |
| Catalog tolerance of 0.15 decades (factor ≈ 1.413) | 0.189° to 21.22° |

At the catalog tolerance the zero-walk model passes. A point at
903.4 s constrains the largest drive. For a factor of 1.20 the
constraints come from 976.5 s and 484.5 s. At 1.10 a high white
contribution at 304.6 s already prevents a match. Changing q cannot
subtract variance. These endpoints are conditional on two terms
and one white estimate. The stationary example demonstrates why the
interval cannot serve as an error bound.

## Decisions for the ring-laser grades

### HG1700

Nassar, UCGE 20183 (2003), Figure 2.10c–d, reports the signed
autocorrelation of Z-axis residuals from eight hours of static data
after mean removal and wavelet denoising. The publication omits the
ordering suffix. The horizontal axis is time lag. The vertical axis has
no units. Neither is an Allan axis.

At printed page 31 the first-order approximation gives correlation
times of 4,800 s for acceleration and 3,600 s for gyro. The estimated
errors of the correlation sequences are about 58% and 50% respectively.
These percentages do not bound the time constants. Negative lobes are
visible in both panels. A single stationary Gauss–Markov covariance is
positive at every lag. Short records, demeaning and other preprocessing
can also alter the estimated correlation. Retain the signed strokes
without fitting a stationary amplitude from them.

For AG58, AG59, AG60, AG61 and AG71, the `lag_trial` changes only the
correlation time of the selected channel. Each trial keeps the nominal
stationary standard deviation. Only Z is compared. The existing
250 s acceleration and 300 s gyro times remain assumptions. The
growth test separately uses the Hou family acceleration walk and a
hypothetical gyro walk with a two-hour crossover.

Hou (2004) recorded two hours at room temperature. Yi (2007) recorded
about eight hours and removed a quadratic temperature trend. Yi's plot
uses σ and unsquared units under a variance heading. Here the readings
are interpreted as deviations. Both studies leave the grade unspecified.
Compare each trace from 5 s onward, above the strongest reported
quantization effects. Do not treat the five repetitions as five sensors.
The growth case reuses Hou's acceleration coefficient.

| AG58 gyro Z | Hou log₁₀ RMS | Yi log₁₀ RMS |
| --- | ---: | ---: |
| Configured | 0.314 | 0.279 |
| Longer correlation | 0.249 | 0.306 |
| Growth test | 0.194 | 0.351 |

Changing the time constant improves the first comparison and worsens the
second. At Yi's last acceleration Z reading (τ ≈ 9,853 s), the configured
deviation is 12.7 times the observation. Increasing the correlation time
raises the ratio to 35.4. The growth case gives 2.54. Fewer than three
complete averaging windows fit in the estimated record there. Retain the
discrepancy and withhold a grade-level change.

### HG5700 and HG9900

The Yu et al. (2023) HG5700AA01 calibration panels locate bias residuals
against temperature. The 338 markers have no timed sequence for estimating
the 250 s and 300 s correlations. BA01 and CA01 have separate grade
specifications. Transferring AA01 residuals or HG1700 correlation times
to those grades would add an unsupported assumption.

Amert and Fritzinger, NASA 20230000176, tested an HG9900 in a stellar
positioning system. Each of two runs lasted about an hour in four
orientations. They averaged 300 Hz accelerometer samples to the 5 Hz
tracker rate and excluded gyroscopes. Table 2 reports 421 m of horizontal
position error for the system. This cannot identify an inertial bias
spectrum, an hour-long gyro correlation or an elapsed-time accuracy limit.

### Consequence of the assumed dynamics

The table gives unwrapped angular standard deviation after 24 h on Z in
degrees. The known-offset calculation zeros only the independent turn-on
term. It keeps the uncertainty in the initial drift, including any part
moved to a persistent offset in a comparison. It is an isolation test.

| Model | With startup | Known offset | Known offset and longer correlation | Known offset and continued growth |
| --- | ---: | ---: | ---: | ---: |
| HG1700AG58 | 17.04 | 1.539 | 4.835 | 18.50 |
| HG5700AA01 | 3.363 | 0.146 | — | 13.34 |
| HG9900 | 0.100 | 0.0176 | — | 0.208 |

A dash means no corresponding lag study. Compare scenarios under the
same startup policy. For all nine ring-laser variants the CSV retains
both channels, the actual sample period, native sample count, seed and
configuration digest for 2, 4, 8, 12 and 24 h. Each of 512 independent
simulated paths retains the state across 16 adjacent native-grid blocks.
Use the first block for accumulation and the successive block means for
Allan variance. The longest simulated record spans about 384 h. These
checks test the linear additive processes, before clipping and rounding.
They exclude maneuvering, thermal changes and navigation corrections.

## Do the early measurements predict later noise?

Use the four deposited streams separately. For each of the 24 traces,
fit the retained readings strictly below 10 s, then repeat strictly
below 100 s. Use the same eight nonnegative model structures in the
[forward study](prediction.md) with a free white coefficient N.
The F candidate uses the existing 16-mode bank from 1 to 10,000 s.
The G candidate searches 25 correlation times from 1 s to ten times
the last training time. An endpoint fit is flagged. Keep every model
and both cutoffs. No later point selects a structure or trains a fit.

Score all approaches at the same 900 whole seconds from 100 through
999 s. The two original maximum-over-axis settings are evaluated
together as N and R. The walk setting already uses the complete curve.
This retrospective check has `uses_later` set. The catalog cases use
their existing coefficients without refitting. Their configuration
digests identify the exact inputs. The numerical columns for additional
fits use SI. A blank leaves a parameter unspecified.

Exclude the suspected ADIS event below from aggregate counts. Count
the same CPT7 reading once across the two grades with equal continuous
predictions. Low and high each count traces with at least one deviation
miss greater than a factor of two in that direction. The 18 axes come
from three streams. They share conditions and the 900 averaging times
reuse data. These counts are descriptive.

| Stream | Nominal low | Nominal high | Growth low | Growth high |
| --- | ---: | ---: | ---: | ---: |
| CPT7 | 4 | 0 | 0 | 3 |
| CoreResearch camera | 5 | 0 | 1 | 2 |
| MID-360 | 6 | 0 | 0 | 6 |

The nominal cases miss low on 15 of 18 axes. Switching to the growth
cases trades many of those misses for 11 high misses. The median
per-axis log₁₀ RMS for an NFR fit changes from 0.345 using the shorter
prefix to 0.124 using the longer one. Even the latter misses low on two
traces and high on three. For MID-360 all six NFR predictions from
the longer prefix stay within a factor of two. Check those against a
second stationary session with the same topic and known units before
choosing a replacement. This is a comparison on later averaging bins
of one curve, with no test of accumulated angle or velocity.

## Separate Boxi calibration streams

Frey et al., Boxi (2025), Table II and p. 14, and GrandTour (2026),
Table 5, identify the streams. Issue 596 connects the calibration
workflow to the September 2024 collection. The paper describes 18 h,
the configuration allows about 36 h, and the later CPT7 discussion
mentions 10 h bags. None proves the usable duration of each deposited
trace. Preserve those statements separately and leave `record_s` empty.

The uploaded files named `allan_variance.csv` contain **deviations**.
The contemporary Allan Variance ROS implementation takes the square
root and writes gyro in °/s. The exact executable is unknown. We checked
all 9,999 rows and six axes per stream. The offline capture retains
70 approximately log-spaced readings per axis from 0.1 to 999.9 s,
the whole-second values from 100 through 999 s on every stream and
centered log moments for each regression. The deposited fit takes the
largest fitted value across axes. The separate white and walk line fits
use respectively the first 99 and all 9,999 points, with slopes in
[−0.5, −0.499] and [0.5, 0.501]. Evaluate at 1 and 3 s respectively.
The 16 reconstructed maxima match the original settings within a
relative tolerance of 10⁻⁷. This reproduces the computation. A pair of
separately fitted slopes need not explain the same data jointly.

- **HG4930 in a CPT7, 100 Hz.** The 2025 issue 1165 clarification repeats
  the four original coefficients, rate and topic. It supplies no second
  recording or suffix. Compare AN01 and AN04 separately. Their continuous
  predictions coincide here, but their configured rates differ. At
  999.9 s the configured and growth gyro X predictions are 1.38 and
  4.82 times the observation. On Y the corresponding ratios are 0.379
  and 1.33. The growth case uses the separate Luong family study.
  Preserve both sources without transferring an axis fit to a grade.

- **BMI085, 200 Hz.** The device is inside a CoreResearch camera. Mounting,
  filtering and output processing can differ from a bare component.
  The installed measurements cannot validate a RealSense assembly.

- **Livox MID-360, 200 Hz.** The original topic uses the packet convention
  of g for acceleration. Conversion to SI is conditional on the cited
  driver and no intervening conversion. Use its 9.80600 multiplier.
  The later SI-topic settings change the converted acceleration white
  input by −42.2% and the gyro input by +36.3%. Keep both editions.
  The growth column here is the M3DGR assembly fit, which changes the
  white input too. Its late estimates can substantially exceed these
  readings. Applying another walk to that fit would compound the error.

- **ADIS16475-2, 200 Hz.** The catalog is configured at 2 kHz.
  The calibration team flagged the acceleration result before release.
  Acceleration Z reaches 0.501 m/s² at 999.9 s. Keep the values and
  investigate the stream before using any of the six axes to change a fit.

### A step can look like a walk

For adjacent non-overlapping averages around a single interior step,
the two changes are fractions f and 1 − f of the jump. For an offset
s from the first bin boundary, f is the fractional part of s/τ.
If the record is much longer than τ, the resulting deviation is
approximately

```
A √τ √(f² + (1 − f)²)
```

A absorbs the magnitude and unknown record length. Compare this shape
with a pure walk q √(τ/3). Use whole-second observations from 100 to
399 s to fit log amplitude separately on each channel and axis. Find one
offset from Z acceleration by profiling out amplitude. Search at 4 s
spacing within the requested sequence, leaving room for complete adjacent
bins, then refine locally at 0.1 s spacing. Apply the same offset to every
axis. The proposed explanation followed inspection of the whole record,
so this is a retrospective diagnostic, even though the numerical fit
excludes the later bins.

The estimated offset is about 4,199 s. Over the 400–999 s bins,
log₁₀ RMS across the six individual comparisons ranges from 0.0010 to
0.0115 for the step and 0.0458 to 0.0508 for diffusion alone. A step
explains the synchronized pattern better on all six axes. The cause,
sign, actual time and measurement history are unknown. Inspect the
original timestamps, raw samples and acquisition state around this
offset before attributing the rise to a device process.

#### Check the estimator and the other recordings

For the deposited estimator, a block of width m samples begins at
j = 0, m, 2m, … while j < N − m. This strict endpoint means there are
B = floor((N − 1)/m) complete blocks. A single interior level change of
magnitude D gives deviation D √(f² + (1 − f)²) / √(2(B − 1)).
The source register preserves the original loop and denominator.

Use the same fitted offset and the same train/test split. The table
shows how changing the *assumed* number of samples affects ADIS acceleration
Z. The 200 Hz rate converts each candidate length to a count.

| Assumed length | Implied change (m/s²) | Later log₁₀ RMS |
| --- | ---: | ---: |
| 10 h | 5.095 | 0.00345 |
| 18 h | 6.852 | 0.00142 |
| 36 h | 9.704 | 0.000182 |
| Setup value, 129,602 s | 9.705 | 0.00000274 |

The setup count reproduces even the small irregularities in this
particular curve. File duration, uninterrupted operation, gravity
orientation, sign and physical cause remain unverified. The 10 h
alternative comes from a separate CPT7 discussion. It is a sensitivity
test here. There is no basis for assigning the inferred change to the
accelerometer as a drift parameter.

Repeat the offset search independently on each other stream with its
own rate and setup count. With the finite-block denominator, the level
change gives smaller errors than pure diffusion on all six ADIS channels
and on none of the other 18 channels. Neither candidate includes all
possible noise sources. A relative win alone cannot establish diffusion.

## How the full-resolution test works

The `field-limits.csv` screen uses the effective white coefficient from
each N-only fit below 10 or 100 s and the four tolerances above. It uses
all 9,999 source rows to constrain q. This is a **retrospective** check.
Keep it separate from the predictions with later points withheld.
Excluding the suspected ADIS event leaves 18 axes and 144 tests.
Only 36 have a solution. A rejection applies to this coefficient and
process combination. It cannot exclude drift in the physical instrument.

For an averaging time τ of m post-update samples at interval Δt, the
discrete walk contribution to Allan variance is q² Δt (2m² + 1)/(6m).
With independent white noise, multiplying total variance by τ gives

    τ σ² = N² + q² (τ²/3 + Δt²/6).

In coordinates (τ², τ σ²) this prediction is a straight line. Requiring
the predicted deviation to be within a factor f of the reading amounts
to two linear inequalities using f² and 1/f². It suffices to check the
vertices of the lower and upper convex chains. The capture preserves
their exact source row numbers and values. Full replay checks every
row against both chains. The vertices are never a fitting sample.

The `field-projections.csv` rows use the two feasible endpoints and
the same seeded native-grid simulation check as the ring-laser study.
Join on `study`, `sensor`, `axis`, `train_before_s` and
`tolerance_factor`. Omitted runs have no feasible drive. A feasible
factor of 1.20 also triggers a stationary replacement test using the
larger drive. This gives 72 endpoint cases and seven stationary trials
at five horizons each. For the nonlinear stationary kernel the code
evaluates every original averaging time against both chains. The
largest ratio at an actual vertex (`worst_vertex_factor`) and the
conservative limit (`source_max_factor_limit`) bracket the true maximum
on the deposited curve. They coincide for the example above. A trial
can miss the 1.20 test even though its parent walk passes.

## Reproduce and interpret the files

Run the standard intake checks before generating the report. The
`independent_studies` entry in the digitization export retains normalized
readings. To replay the original files from a local recovery cache, use
PyMuPDF and the following command from the checkout.

```sh
python -m research.allan.capture.independent artifacts/source-files artifacts/source-pdfs
```

The capture includes SHA-256 digests, raw units, condition notes and
source coordinates. The replay compares bytes, extracted image objects,
stroke spans, original calibration fields, comments and numerical rows.
The archive register distinguishes dated web replays, archived Git files,
alternate live copies and unresolved retrieval. The 6 November 2026
Grand Tour Box visit includes the original calibration revision via
pull request 603 and the later Livox change in the main branch history.
The 9 December 2026 Allan Variance ROS visit includes the estimator revision
in the master branch history. These are repository visit dates. They say
nothing about acquisition time or the software actually run in the lab.
No document download is required for normal use.

For the five calibration comments, the public event files for UTC
hours 2024-09-24 10 and 15, 2025-10-03 16 and 2025-10-06 08 had
no matching events under the current repository name. Keep the direct
comment links, body hashes and extracts. A missing event in those files
does not prove that no other archive exists.

In the CSVs a negative signed log₁₀ error means the model is low.
The `all` row overlaps the other regions, which use half-open intervals.
The short and long limits are analysis bins. Each occupied decade receives
equal initial weight. A known record length L multiplies the weight by
min(1, L/(10τ)). These weights cannot supply a confidence interval.

W, F, G and R denote white, flicker, stationary drift and bias walk
variance contributions, respectively. Blank components are inactive.
`walk_feasible` tests whether changing only nonnegative diffusion can
cover every retained reading in the region with ±0.15 log₁₀ tolerance
and favorable reading margins. A high fixed contribution can make
agreement impossible even at zero diffusion. A feasible interval is
a consistency test, without any claim about parameter likelihood.

To revisit a grade, recover a timed record with the exact suffix, axis
mapping, acquisition and filtering, starts, thermal history and applied
corrections. Keep a separate record for testing both directions of error.
Test accumulated error at each proposed elapsed time across independent
starts before advertising that duration. A single long stationary trace
cannot provide those restart statistics.
