# Which baselines can support a longer-term comparison?

Open **Device directory → Characterization coverage** in the offline catalog.
Search and manufacturer filters also narrow the matrix. Select a sensor
and review evidence, noise, calibration or temperature. Download JSON for
both channels of the matching hardware. The [CSV](../../README.md#curve-and-fit-reports) includes
the built-in hardware. Extensions use their live term settings and have
no figure study unless separately reviewed.

See the [numerical checks through 24 hours](horizon.md) for the continuous native
record, longer Allan ensembles and simulated error accumulation.

## Decision

For time-specific evidence, see the [catalog scale review](../../../examples/imu_profiles/scale-review.md).
The results below apply to the original 24-device manufacturer study.
Of those 24 devices,
16 pass the original alternating-point screen on both sensors. Only
ADIS16576-2 and Pulse-20 also stay below 0.15 decades on both sensors
when fitting earlier points and predicting the last quarter. This
additional diagnostic uses the original error threshold for triage.
It does not authorize promotion. The figures are correlated summaries
and some are shared across suffixes.

| Candidate | Gyro tail RMS | Acceleration tail RMS | Remaining check |
| --- | ---: | ---: | --- |
| ADIS16576-2 | 0.111 | 0.053 | Verify the shared figure against an identified unit and establish the actual flicker band. |
| Pulse-20 | 0.063 | 0.134 | Check filtering and the short-time mismatch. White noise alone exceeds 12 of 45 gyro readings. |

ADIS16470 improves on the gyro tail but the acceleration error rises
from 0.149 to 0.329 decades. Keep the drift and flicker overlap under
review. The ADIS16475 and ADIS16477 gyro tails exceed 0.47 decades.
For ADIS16505, ADIS16575-2 and ADIS16576-3 at least one channel exceeds
0.20 decades. Pulse-80 and its OEM counterpart share imagery. Their
gyro tail error is 0.152 decades and the first extracted time is 10.7 s.
A marginal threshold miss does not establish a physical difference.

## Eight withheld candidates

| Devices | Failed channel | Diagnosis |
| --- | --- | --- |
| ADIS16500, ADIS16501, ADIS16507-1, -2, -3 | Acceleration | Extending the stationary search moves the optimum from 5,000 s to about 6,668 s. Tail RMS remains 0.628–0.630 decades in the independent prefix test. |
| ADIS16577-2, -3 | Acceleration | The extended search selects about 4,127 s instead of the 2,812 s boundary. Prefix test tail RMS is 0.350 decades. |
| Pulse-40 V2 | Gyro | White noise exceeds 28 of 48 readings. Independent additive bias can only raise the prediction. Check output filtering, hardware revision and test settings before revising the walk. |

The wider grid retains all original times and adds 24 logarithmic
steps up to ten times the original upper bound. The seven new optima
have slightly higher alternating validation error than the boundary fits.
They provide no reason to lift the export restriction. The [density
review](../../evidence/README.md#reconciliation) also distinguishes
unfiltered spectral measurements from walk coefficients. Switching
density conventions cannot be justified from these residuals alone.

## Honeywell evidence search

No matching long-duration XYZ series suitable for fitting was recovered
for the 21 baselines below. Source IDs refer to the [register](../../evidence/data/register.json).

| Family | Devices | Evidence and next requirement |
| --- | ---: | --- |
| HG1120 | 3 | h1120 distinguishes grade and temperature conditions. Obtain stationary traces with filter and rate settings. |
| HG1125 | 3 | h1125 covers configurable hardware. Confirm the suffix, range and bandwidth of any test unit. |
| HG1930 | 3 | h1930 separates typical and standard values. The [FFI runs](../../evidence/README.md#hg1930-power-cycles) lack an exact AA50, BA50 or CA50 match. |
| HG4930 | 12 | h4930m, July 2017, pp. 7–8 describes a 1/f contribution. Its frequency limits are unresolved. Match age, output mode and ordering code before fitting. |

## Calibration and digital output

The matrix joins baseline rows of the [calibration review](../../README.md#source-and-decision-tables)
for 41 devices and links temperature figure identifiers for 15. Shared
family traces follow the existing temperature studies. Repeatability
records for 36 devices include operating-condition residuals or bounds
that cannot be assigned wholesale to an independent startup draw.
Register scaling checks for ten Analog Devices variants verify reciprocal
sensitivity and step size for 16-bit and 32-bit gyro output. The two
radian-per-second columns describe alternative output encodings. Neither
establishes the effective quantizer. GS520 resolution remains separate
from a configured step. Empty evidence fields indicate missing matches
in these particular registers. Off describes the simulation only.

## Reproduction and interpretation

Run `python -m research.allan.validation.review` after refreshing the
[figure study](../README.md#reproduction) or changing baselines. Then run
`python -m scripts.ci catalog`. The generator repeats each stationary
fit against its saved figure and checks the stored prediction. Simulation
residuals come from the existing [seeded study](../../README.md#curve-and-fit-reports).

Errors are RMS log₁₀ ratios of deviation. The original fit reserves odd
indices for validation. The prefix test fits the first floor(0.75 × n)
sampled times and scores all remaining times. The time grid is fixed
from the figure domain for both splits. Held-out amplitudes do not set
search levels. The selected process can change. The tail test and
wider search are separate. Worst-axis RMS uses alternating validation
points. ADIS16470 has an unspecified trace, counted once in reading
counts. Time limits refer to figure support. Cross-validation cannot
establish behavior outside that interval or across production units.
