# Catalog numerical qualification

Reviewed 2026-12-24 with the isolated walk and XYZ density studies. One run covered each
of 67 devices and all 139 advertised configurations. The 64 hardware
entries include engineering proxies. Ideal, human and iPhone-like are
reference cases. All simulator checks passed. Physical calibration remains
open for every device.

## Reproduce the review

From a checkout with development dependencies installed, run

```bash
python -m pytest -q tests/test_numerical_qualification.py tests/test_analog_devices.py tests/test_honeywell.py tests/test_pulse.py
python examples/qualify_catalog.py
python examples/catalog_explorer.py
```

Open `artifacts/qualification/results.csv` for one row per configuration.
Each JSON file contains the SI values for acceleration XYZ followed by
angular rate XYZ. The three deviation rows correspond to clusters of
1, 4 and 16 samples. Open **Hardware sources** in `artifacts/catalog.html` for public links,
capture dates and edition warnings. Compare the [inspection register](archive_checks.json)
with the printed revision. A blank ordering field means no separate
order code was established. A parts listing supports identification only.

## Results and acceptance criteria

| Test | Coverage | Criterion | Worst observation |
|---|---|---|---|
| Isolated white Allan deviation | 139 runs × 6 axes × 3 clusters | 12% relative plus 1e−9 absolute in SI rate units | 5.51% on Pulse-20 |
| Combined Allan deviation | Same grid, configured model | Same tolerance | 5.51% on Pulse-20 |
| Startup and drifting bias standard deviations | 47 runs × 2048 resets | 10% relative | 4.93% on ICM-42688-P |
| Cross-axis, cross-process and finite-lag correlations | Same resets | 0.12 absolute | 0.0792 rounded up on Cat 333-8538 stochastic |
| Signed response and encoding | 139 configurations × 6 inputs | NumPy relative tolerance 1e−7 plus 1e−12 absolute | All passed |

The [campaign](../qualify_catalog.py) uses 16,384 intervals per run, fixed
orientation and 9.80665 m/s² upward specific force. No temperature input
is applied. The measurement seed is the CRC32 of the device key, paired
across modes. Each stochastic mode uses one parameter draw with seed 117.
The reset ensemble uses a separate stream. These tolerances are regression
thresholds for fixed seeds. They carry no confidence or coverage guarantee.

For cluster length m and period dt, the white term contributes N²/(m dt)
to Allan variance. For each stationary Gauss–Markov component, compute
the variance of the cluster mean minus covariance with the adjacent mean
using the sampled covariance σ² exp(−|lag| dt/T). Sum independent variances.
The check uses the simulator's flicker component parameters, so it tests
the sampler against that calibration. A constant startup draw cancels in
Allan differences. Separate resets test that it remains fixed, that the
state starts stationary and that the lag correlation matches exp(−t/T)
at the shorter of the two triad time constants. Bias means must be within
0.11 configured standard deviations of zero.

The [source-row and response tests](../../tests/test_numerical_qualification.py)
use separate numeric fixtures. With random terms disabled, apply Z inputs
at −110%, −50%, zero, 50%, 100% and 110% of range. Use one SI unit as
a test amplitude for unbounded channels. The radial gain is
(1 + scale) × (1 + nonlinearity × fraction²) before per-axis clipping.
Raw multipliers act on velocity and angle increments. No profile supplies
a physical quantization step. Vendor best-fit-line limits alone cannot
validate the sign, shape or cross-axis behavior of that radial model.

## Isolated comparisons

Select `random_walk` for ADIS16470, HG1700, HG5700 and HG9900 to
remove the assumed bias, drift, nonlinearity and scale errors. These
ten inactive comparisons retain configured ranges and intervals.
AG58 uses the unrounded Honeywell walk maximum. HG9900 uses the
product-page walk coefficients. HG5700 CA01 repeats the composite
three-axis RMS on each axis as an explicit assumption.

Select `band_density` for ICM-42688-P to use the 65/65/70 µg/√Hz
row with 0.0028 °/s/√Hz gyro noise. This white-only comparison
preserves the published axis differences. None of these studies
establishes hardware equivalence or changes a nominal setting.

## Source decisions and exceptions

### Analog Devices and TDK

- [ADI ordering and walk table](analog-devices.md) covers 20 orders.
  Verify AMLZ versus BMLZ and the numeric range suffix. Preserve printed
  SI ranges for ADIS16500, 16505 and 16507. The five ADIS16575/76/77
  orders and walk values agree across archived Rev 0 and current Rev A.
  Walk estimates use typical one-sigma values. The separate 10–40 Hz
  density alternatives are sensitivity cases. The ADIS16505 Rev C p. 4
  image itself has shifted gyro density rows, so all three omit this mode.

- ADIS16470 Rev C uses 0.34 °/√h and 0.037 m/s/√h. Both modes include
  assumed startup sigmas from temperature errors, 32 s drift and 16
  flicker components spanning 1–1000 s. The white term alone can establish
  the short-time slope. Combining stability and flicker may count the same
  drift twice. The 1.5% accelerometer figure belongs to ±40 g.

- ICM-42688-P uses ±16 g, ±2000 °/s and 1 kHz. The DS-000347 Rev 1.8
  tables at 25 °C and 10 Hz give 65/65/70 µg/√Hz and 0.0028 °/s/√Hz.
  The legacy v1.7 scenario uses 70 on XYZ, 7.69% above X/Y. Initial
  tolerances serve as startup sigmas. The 300 s correlation is assumed.

### Honeywell

- [MEMS grades and conditions](honeywell.md) cover 21 variants.
  HG1120 AA50/BA50/CA50 separate room and full temperature. HG1125
  AA01/BA01/CA01 use −40 to 71 °C. HG1930 AA50/BA50/CA50 use maximum
  walks even in the typical table. Standard BA50/CA50 assume roll on X.
  No scalar HG1930 range is assigned. HG4930 AA51/AB50/AN01/AN04,
  BA51 and CA51/CB50/CN01/CN04 use their grade at factory release
  and ten years. AS36/BS36/CS36 use the separate S-Class table.
  The operating range exceeds the full-performance range. Aging and
  temperature rows select fixed estimates. They do not simulate transitions.

- HG1700 N61-1619-000-002 p. 2 lists AG58/59/60/61/71 with maximum
  ARW 0.125/0.2/0.3/0.5/0.125 °/√h. VRW 0.065 ft/s/√h converts to
  0.019812 m/s/√h. AG58 rounds to 0.020. The NovAtel AG58 integration
  specifies ±50 g and ±1000 °/s at 100 Hz. The profile retains ±37 g
  and ±1074 °/s. Other suffix-specific spans remain unconfirmed.
  The brochure combines stability and repeatability. Using the whole
  budget for each independent draw gives √2 times that standard deviation
  at reset, before sample noise. Treat all five as sensitivity cases.

- HG5700 68905700-AA01/BA01/CA01 use N61-2474-000-001 p. 2,
  −54 to 85 °C, 600 Hz control, ±37 g and ±1074 °/s. The walk and
  bias conversions match the grade rows. Repeatability as startup sigma,
  stability as drift sigma and 250/300 s time constants are assumptions.

- HG9900 has no confirmed ordering suffix. The product page supports
  300 Hz, ARW 0.0021 °/√h and VRW 0.0025 ft/s/√h. The older
  N61-1638-001-002 p. 2 gives ARW below 0.002 °/√h. The profile assigns
  0.0041 °/h repeatability to gyro drift too, versus 0.0021 °/h in-run.
  Accelerometer drift is 100 µg versus 25 µg in-run. Its 117 ppm scale
  exceeds the brochure's 100 ppm bound. Keep these discrepancies explicit
  when selecting a baseline.

### SBG, construction equipment and references

- [Pulse configurations](pulse.md) use generation-specific constant
  temperature Allan rows. The five model names identify configurations,
  not verified ordering codes. V1 nominal uses spectral densities,
  assumed drift and a historical 1375 µg startup value. Use
  `random_walk` for the V1 walk comparison. Current V2 and Pulse-80
  support tables take precedence over older or preliminary PDFs.

- [Trimble](trimble.md) and [Cat](caterpillar.md) share eight sets of
  four modes. Only GS520 clips at the reported ranges. GS510, EC520 and
  Cat 333-8538, 433-6936, 563-0598, 596-7347 and 670-0535 borrow
  numerical values. EC520 integration and the GS420 cross-reference do
  not establish sensor equivalence. No stochastic row is measured.

- Ideal checks zero error. Human maps perceptual thresholds to illustrative
  noise. The phone proxy uses the iPhone XR axis means from
  Capuano et al., Sensors 23(17), 7609, tables 4–7, and assumed 120 s
  drift. The gyro bias row was measured at 10 °/s.
  A mean bias does not determine power-cycle variance.

## Conversion rules and scope

Use g₀ = 9.80665 m/s², 0.3048 m/ft, π/180 rad/degree, 3600 s/h and
60 √s/√h. Convert walk to SI amplitude by dividing by 60 after converting
feet or degrees. Convert degrees/hour to radians/second before using bias
or density quoted per hour. Multiply mg by 1000 for µg. In this simulator
sample standard deviation is N/√dt. For ideal sampled white noise the
one-sided interior PSD is 2N². A catalog mode copying a published band
density directly does not establish the vendor spectral convention.

The largest averaging time tested is 16 samples, only 8 ms at 2 kHz.
The runs cannot establish a long-time Allan minimum, real filter bandwidth,
temperature response, manufacturing spread or actual device performance.
Those require measured records with known configuration and conditions.
