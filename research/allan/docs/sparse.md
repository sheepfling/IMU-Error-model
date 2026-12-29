# SBG and Honeywell figure comparisons

Use these comparisons to study measured Allan deviation at particular
averaging times. No device has gained a validated elapsed run duration.
Keep the original catalog entries for specification studies.

## Using the results

In the offline catalog select a baseline and **Compare Pulse figure fits**.
The dotted line uses the actual sample times. Breaks preserve unreadable
parts of the figure. Accumulated error still uses the original profile.
On HG1700 and HG1930 pages, **Family readings** compares each scenario
with the same study endpoint. A ratio above one means the model predicts
more deviation than that reading. The tested grades are unknown.

Run `python -m research.allan.models.sparse_figures` with the development
dependencies installed. Compare the proposed `sparse_figures.json` under
`artifacts/research/proposed/` with the reviewed copy under
`research/allan/reviewed/` before accepting a new qualification record.
The adjacent `pulse-honeywell.zip` includes the review, sampled CSVs,
inactive profiles, and numerical checks. After extraction, for example,

```python
from imu_error_model import load_profile_document

profile = load_profile_document("sbg_pulse_40_v2.json")
config = profile.config
```

Read `review.json` alongside any exported model. The JSON profiles are
runnable outside the comparison interval, where their physical accuracy
is unknown. No startup, thermal or cross-axis terms were identified by
this fit. A constant startup offset cancels in within-run Allan deviation.

## SBG findings

| Device | Decision | Limitation |
| --- | --- | --- |
| Pulse-20 | Reuse the existing reproduction on both channels. | Last readings near 3,300 s. No two-hour comparison. |
| Pulse-40 V1 | Withhold both channels. | A variance heading conflicts with the units. The axis is unspecified. |
| Pulse-40 V2 | Refit gyro bias. Retain the previous accelerometer scenario. | Gyro Y rises while the previous fit falls. Early data alone predict the tail poorly. |
| Pulse-80 and OEM | Retain the gyro alternative above 10 s. Refit acceleration bias. | Both products share a source. The 1 s acceleration correlation lies at the search boundary. |

Pulse-40 V2 gyro Y at 5,735 s reads 0.473 °/h. The nominal, previous
and revised predictions are 0.0634, 0.395 and 0.504 °/h. The blocked
refit misses by 0.222 decades RMS on later points. The white coefficients
remain the effective values of the previous V2 scenario. Gyro X has
only four readings below 0.06 s and none from 0.1 to 1 s. Filtering and
test temperature remain unresolved.

Pulse-80 acceleration Y at 13,256 s reads 8.28 µg. The nominal, previous
and revised predictions are 0.295, 5.67 and 8.71 µg. The X endpoint
improves from 74% to 91% of the reading. Z declines slightly in accuracy
from 90% to 88%. The short gyro Y and Z discrepancies reach about a
factor of ten on supplementary readings. No X gyro readings precede
10.7 s. Use the common late gyro comparison only. The CSV retains
earlier readings and predictions outside that comparison. Pulse-80
gyro X is within one reading allowance of the screening threshold.

## What the fit tests

The source is the saved digitization, with original links and hashes
retained. No new image readings or recordings were collected. For Pulse,
fix the white coefficient to the previous option. For grade-unknown
studies estimate it on each training split. Fit nonnegative contributions
to independent Allan variance in SI units. N is the effective white
coefficient, F the finite-band Allan target, G the stationary bias
standard deviation and R the bias diffusion amplitude per square root
second. Correlation times are in seconds. The assumed flicker bank
contains 16 processes spanning 1 to 10,000 s.

Use one actual sample per occupied quarter decade from 1 s, keeping
the last training reading in the last bin. Reserve supplementary Pulse
readings for scoring in both new slow-process fits. Previously derived
white inputs and existing alternatives retain their original data. Minimize the fourth-power mean of
log₁₀ deviation residuals. Require a 20% reduction in its fourth root
before adding drift or walk to F. Search 33 shared drift times from
1 s to half the fit horizon. Consider walk only if the final two
training values both exceed the late minimum by twice the log reading
allowance. This rise test starts at the earlier of 300 s or one tenth
of the last training time. A joint G and R trial requires ten bins and
a further 20% improvement over the better single addition at that time.
These are selection rules, without a probabilistic interpretation.

Check the maximum absolute log₁₀ residual against 0.15 decades (1.41×)
and require the correct direction from the first point at or after
300 s to the last if the observed change exceeds twice the allowance.
Report near-threshold results separately. Keep a passing Pulse channel.
Replace a failing channel only when the candidate passes all three
axes. Extra readable short samples are checked separately, outside the
late gyro comparison for Pulse-80. The review's candidate and prefix
describe the refit experiment even when the exported channel keeps an
earlier option. The comparison field describes the exported result.

For a forward check, repeat selection through one quarter of the shortest
axis endpoint and test all later samples. The screen and intervals were
chosen after seeing these figures. This tests sensitivity to the fitting
interval. It cannot establish a unique mechanism or independent hardware
accuracy. Each numerical check uses 512 independent paths of 16 adjacent
windows per scale, rounded to the native sampling grid. Compare RMS
simulated deviation with the exact discrete expectation before clipping
or quantization. The 8% regression threshold concerns the simulator only.

## Honeywell findings

The family CSV repeats each observation per model trial. Count unique
study, sensor, axis and time combinations when counting readings.
The tested suffix is deliberately blank. Use SI units throughout.
Study parameters are diagnostic only.

- HG1700 uses Hou and Yi separately, from 5 s to a tenth of the reported
  record. The last retained readings are around 566 and 1,788 s. Hou's
  acceleration ordinate in m/s/h is divided by 3,600. Yi's plots use
  sigma and rate units under a variance heading. Treat Yi as a conditional
  deviation interpretation after temperature correction. Across all
  nine gyro axis pairings in either transfer direction, RMS exceeds
  0.15 decades. No grade receives those coefficients.

- HG1930 uses the FFI quarter-decade observations on all three axes.
  Convert gyro hours to seconds and °/h to rad/s. The plotted gyro
  values conflict with the report text. Both source panels fit the
  retrospective criterion, but the accelerometer X forward RMS is
  0.320 decades. The study does not establish AA50, BA50 or CA50 behavior.

- HG4930 lacks a resolved time unit on the retained Luong plot. HG5700
  calibration sequences lack timestamps. HG9900, HG1120 and HG1125
  lack a matched grade-specific curve in the reviewed inputs. Their
  existing stress models remain separate from the comparisons.
