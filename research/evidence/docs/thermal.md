# Experimental temperature-dependent gain

These inactive experiments overlay one channel of an Analog Devices
nominal profile. The device catalog and its default simulations remain
unchanged. Use the experiments to study a monotonic sweep between −20 and
+60 °C. The simulator will extrapolate if given temperatures outside that
range. Such extrapolation has no qualification here.

## Run a sweep

Open **Detailed specifications → Sensitivity error versus temperature**
on a supported device and export a fit. Alternatively, run
`python -m examples.studies.thermal_study` at the repository root. The resulting
`artifacts/thermal-study.zip` contains 22 profile documents, this guide and
`thermal-study.json` with the source traces, capture links, PDF hashes,
plot coordinates, fits and diagnostics. After extracting the ZIP, run
the following example in the extracted folder with the package installed.

```python
import numpy as np
from imu_error_model import ImuModel, load_profile_document

profile = load_profile_document("ADIS16505-1-cold-to-hot.json")
imu = ImuModel(profile.config, np.random.default_rng(31))
dt = profile.sample_period_s
for k, temperature in enumerate(np.linspace(-20, 60, 8001)):
    velocity = np.array([k * dt, 0.0, 0.0])
    sample = imu.measure(k * dt, velocity, np.eye(3), temperature_celsius=float(temperature))
    if k:
        print(temperature, sample.delta_v[0] / dt)
```

This example supplies 1 m/s² along X. Its timing is illustrative. The
nominal noise remains active, so the printed rates include noise. The
dashed catalog lines isolate the deterministic response before output
processing. If temperature is omitted, the fixed 25 °C gain still applies.

## Evidence and assumptions

The ADIS16475 and ADIS16477 experiments use each suffix's gyro mean.
The ADIS16500, ADIS16501, ADIS16505 and ADIS16507 experiments use the
accelerometer means, with separate exports for cold-to-hot and hot-to-cold.
Each shared family figure is applied to the listed suffixes as an assumption.
Similar or identical artwork across families cannot establish independent
replication. The mean is applied to all three axes. The ADIS165xx gyro
figures labeled °/s lack a reference rate for conversion to fractional gain.

Fit error in ppm as b + m(T − 25) using least squares at 17 equally spaced
temperatures every 5 °C. Convert signed percent to ppm by multiplying by
10,000. The configuration stores b × 10⁻⁶ in `scale_factor` and m × 10⁻⁶ in
`thermal_scale_factor_coefficient`. The profile uses the original 25 °C
reference. No bias, gain uncertainty, axis angle or nonlinear response was
inferred. Half a printed stroke represents roughly 43 ppm on the gyro
percent plots and 17 ppm on the accelerometer plots. The resulting fits
are descriptive estimates of a printed population mean.

## Does the evidence support hysteresis?

Heating and cooling give different responses at the same temperature.
For each paired sweep, compare three fits. One uses a single line, one
shares a slope and fits two offsets, and one fits two independent lines.
Partition the ordered temperature grid into four contiguous blocks, hold
out the same block in both directions, refit and pool the squared errors
on held-out points. The table gives RMS errors in ppm. The final column
is a separate in-sample lower bound for any direction-blind function, the
RMS residual about the midpoint of the two traces at each temperature.

| Accelerometer | One line | Shared slope | Separate lines | Midpoint floor |
| --- | ---: | ---: | ---: | ---: |
| ADIS16500 | 38.0 | 21.9 | 27.8 | 36.1 |
| ADIS16501 | 37.9 | 21.7 | 27.0 | 36.0 |
| ADIS16505 | 63.9 | 31.3 | 33.5 | 59.0 |
| ADIS16507 | 38.0 | 21.9 | 27.8 | 36.1 |

The shared slope also gives the lowest error with three or five blocks.
Differences of a few ppm between fits are smaller than the plot reading
scale. The comparison supports choosing the simpler directional model.
These checks reuse interpolated artwork and cannot measure generalization
to new sensors. In the trace records, `linear_fit` describes each trace
in isolation. The exported coefficients are in `studies` under `trials`.

For ADIS16505, the shared slope is −1.75 ppm/°C and the two offsets
differ by 118.5 ppm. Switching profiles when the temperature derivative
changes sign would introduce an unsupported step in gain. Use one file
throughout each run. Establishing a dynamic hysteresis model would require
repeated loops at multiple ramp rates with reversals, dwell periods,
reference stimuli and synchronized device and chamber temperatures.
These would help separate sensor lag from history-dependent calibration.
