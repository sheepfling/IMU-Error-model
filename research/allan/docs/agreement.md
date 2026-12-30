# How closely does the configured curve follow the source?

Run the offline comparison from the repository root with the research dependencies installed.

```sh
python -m research.allan.capture
python -m research.allan.models.agreement
```

The first command checks the local source cache against the saved readings. See
[recovery](../../README.md#reproduce-the-decision) if the originals are unavailable.
The second works from the saved evidence alone. It writes
`artifacts/curve-agreement.csv` for review and `artifacts/curve-agreement.json` for
reproduction. The [original paired decision](review.md) remains in effect.

On a device page, open **Characterization limits and source conversion** for
the configured prediction at each printed point. Ratios always compare
**deviations**, even when the chart displays variance. Mismatch factors are at
least one. A factor of two can mean either twice or half the reading.
The table keeps the direction. The endpoint is a single observation, often
among the least reliable. No value between readings enters these scores.

## Pulse-40 V1

The [SBG figure](../../../examples/imu_profiles/scale-review.md#additional-figure-sources)
shows rate in °/h under a variance heading in the support documentation.
The mean across 32 sensors has no identified axis. Its slope and unsquared
units suggest deviation. The [capture](../data/supplement.json) preserves
this provisional interpretation and the pixel coordinates. The black
center trace is an estimate from nearby dark pixels. The colored spread
does not define statistical uncertainty on the mean.

| Averaging time | Approximate mean (°/h) | Baseline (°/h) |
| ---: | ---: | ---: |
| 0.261 s | 9.14 | 9.80 |
| 75.2 s | 0.836 | 0.649 |
| 497 s | 0.683 | 0.541 |
| 3,285 s | 0.945 | 0.329 |

The baseline takes 5 °/h/√Hz directly as the white coefficient under the
package convention. That implies 0.08333 °/√h compared with 0.08 °/√h in
the leaflet. It also assigns 0.8 °/h instability to stationary drift σ
and assumes a 300 s correlation time. The stationary contribution eventually
averages down. No flicker bank or bias diffusion is enabled. The observed
upturn could involve slower dynamics, environmental changes or finite-record
variation. The recording duration and test conditions are insufficient to
identify a cause. Resolve the statistic and obtain the test setup before
fitting V1. Never substitute V2.

Page 3 of the preliminary [leaflet](../../../examples/imu_profiles/scale-review.md#additional-figure-sources)
(archived bytes identified by SHA-256
`ef1a2d6f9cd2c900375becfb1d9216ec774bb97488fabe237b5119ce17bdfb5b`)
lists **one-year bias repeatability** under 1σ full-temperature errors.
Footnote 1 specifies accelerated aging. The other archived edition
(`6e35b3…`) agrees on 250 °/h. This converts to 0.0012120342 rad/s.
Treating that entire amount as a constant, independent Gaussian startup
offset produces 250° of spread after one uncorrected hour. This is a
sensitivity assumption. A constant cancels from adjacent averages.
Repeated calibrated starts at controlled temperatures would be needed
to estimate startup dispersion. The 1,375 µg acceleration assumption
also lacks direct startup evidence. Preserve both historical inputs
until a separate startup study supports replacement.

## Screening method

Each primary comparison carries the source hash, conditions, original units,
axis, observation arrays, gaps, selected inputs and component variances.
The analysis independently rebuilds the configured prediction in SI and
checks it against the qualification loader. Published variances enter as
square roots. For example, the BMI088 study reports variance. The catalog
uses the diagonal of the configured rate covariance intensity for white
variance times τ. Walk-derived coefficients and quoted spectral densities
retain their distinct conventions. No implicit one-sided rescaling.

The exploratory search uses the original baseline's white variance **W**
and every subset of stationary Gauss–Markov bias **G**, finite-band flicker
**F** and bias diffusion **R**. Each candidate replaces all configured slow
terms. Independent variances add before the square root. G uses a profiled
25-point logarithmic time grid. F uses the existing 16-component bank
from 1 to 10,000 s. Its band is assumed. G and F amplitudes are stationary
σ and center Allan deviation respectively in rad/s or m/s². R is driving
amplitude in those units per √s. Only after a failed fixed-white screen,
**N** allows a replacement effective white coefficient in those units
times √s. This diagnoses sensitivity to filtering or normalization and
cannot resolve the actual spectral convention.

Fit positive amplitudes in log space, balancing occupied decades. Where
available, reduce weights for wide printed intervals and for fewer than
ten recording windows. These are heuristics. Test on alternating omitted
points and independently refit the first 75% to predict the last quarter.
Supplemental readings form a third test. The worst unweighted test RMS
in log10 decades plus the reading allowance must stay within 0.15. Reject
GM grid endpoints. Prefer fewer fitted parameters among results within
the reading allowance of the best score. Compare prefix and alternating
amplitudes, times, competing shapes and signed residuals below 1 s,
1–100 s and from 100 s onward. These regions serve reporting only.
Selection uses these same tests, so even a passing result is exploratory.

## Results and decisions

- 292 primary profile/channel/axis comparisons across 30 devices. Shared
  figures and variants count separately. Of 168 baseline comparisons, 10
  are provisional (Pulse-40 V1, iPhone 4 and XR), 95 have a fixed-white
  candidate, and 63 fail. Of the 95, 31 admit competing shapes within
  reading resolution. Allowing N recovers 36 of the 63. Keep the other
  27 unresolved. No automatic change to published or configured inputs.

- Pulse-40 V2 gyro Y and Z require effective white coefficients around
  0.675 and 0.438 times baseline respectively under this search. Check
  axis-specific filtering and settings before revising either coefficient.

- Review the 96 separate traces individually. The ADIS16470 gyro F
  candidate (target 4.257 × 10⁻⁵ rad/s) misses 0.15 decades on all 72
  Lethander and Taylor traces within common coverage. Median RMS is
  0.267 decades. These include repeated runs, not 72 independent units.
  The manufacturer trace has unspecified axis. Withhold promotion.
  Of 17 additional separately screened traces, only Oxford BMI085 X and
  Z acceleration pass. The remaining seven traces have no matching
  primary candidate for transfer or have unresolved interpretation.

- The 95 fixed-white, 36 free-white and two other candidates each produce
  an isolated AxisConfig for numerical checks. Each comparison uses
  two adjacent native-rate power-of-two block means, 2,048 realizations
  with three independent replicas of the same scalar process. No clipping,
  quantization or startup. Across 1,065 tested scales the empirical to
  continuous analytical deviation ratio ranges from 0.9734 to 1.02494.
  For 6,144 independent Gaussian differences per scale the simultaneous
  95% Bonferroni reference range under equality is 0.96345–1.03689
  (square root of chi-square quantiles divided by degrees of freedom).
  Continuous and sampled models can differ near one sample. This checks
  numerical agreement only.

No fitted axis alone qualifies a complete six-axis profile. The study
does not change model defaults, endorse extrapolation, or validate
accumulated errors for a two-hour or 24-hour run.

## Runnable six-axis comparisons

Run `python -m research.allan.models.triads` after the agreement study.
The generated `artifacts/engineering-triads.json` keeps each inactive
ProfileDocument with the six source traces' identifiers, coordinates in
averaging time, gaps, competing shapes and residuals. Load an entry with
the standard profile reader.

```python
from io import StringIO
import json
from pathlib import Path
from imu_error_model import load_profile_document_stream

study = json.loads(Path("artifacts/engineering-triads.json").read_text())
entry = study["ADIS16575-2"]
print(entry["warning"], entry["evidence"].keys())
profile = load_profile_document_stream(StringIO(json.dumps(entry["document"])), fmt="json")
```

Require fixed-white candidates on all six named axes. Retain the original
covariance and deterministic terms. Rebuild each axis prediction at every
source point. A channel with incompatible correlation times is withheld
because the simulator shares one stationary time across its axes.
The candidates do not establish cross-axis correlations. Grade-specific
documents can use the same source figures.

Equal-axis RMS of log10 deviation residuals across the source points
is shown below. Each cell gives the existing **alternative** followed by
the new candidate. This is a retrospective comparison, including training
points. It does not replace the prior qualification decisions.

| Device | Gyro (decades) | Acceleration (decades) | Last common gyro / acceleration reading (s, rounded) |
| --- | ---: | ---: | ---: |
| ADIS16507-1 | 0.0241 → 0.0230 | 0.0293 → 0.0283 | 16,167 / 15,883 |
| ADIS16575-2 | 0.0459 → 0.0355 | 0.0738 → 0.0477 | 10,000 / 1,778 |
| ADIS16576-2 | 0.0459 → 0.0355 | 0.0340 → 0.0226 | 10,000 / 4,854 |
| ADIS16576-3 | 0.0553 → 0.0533 | 0.0340 → 0.0226 | 1,989 / 4,854 |
| Pulse-20 | 0.0430 → 0.0430 | 0.0453 → 0.0469 | 3,297 / 3,235 |

Prioritize ADIS16575-2 and ADIS16576-2 for independent recordings. The
small change on ADIS16507-1 and mixed Pulse-20 results give little reason
to change defaults. Pulse-40 V1 is excluded for source ambiguity, and V2
and Pulse-80 lack six passing fixed-white selections in this particular
screen. Honeywell has no matching six-axis grade-specific curves.

The numerical check uses 512 independent runs of 16 correlated native-grid
windows via the existing Gaussian block sampler. Each scale from 1 s to
24 h has separate analytic and empirical deviation and first-integral
results. No elapsed duration is qualified. The four-hour and day-long
examples can extend far beyond the observations. They test implementation
behavior only.
