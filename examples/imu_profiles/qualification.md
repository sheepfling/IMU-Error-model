# Catalog numerical qualification

The [current review by time scale](scale-review.md)
covers 160 physical-device profiles and two controls. It separates
coefficient checks, finite simulations, measured curves and elapsed
runs. See [how to check a requested time](../../docs/catalog.md#check-evidence-for-a-requested-time).

In the current run, all 162 profiles passed the simulator check. The largest
relative discrepancy was 5.51% across the tested Allan clusters. Each run
used 16,384 stationary samples. The startup check used 2,048 resets where
applicable. These checks assess numerical reproduction of the selected
parameters. They leave hardware performance at elapsed durations unverified.

## Earlier regression runs

Reviewed 2026-12-24 with the isolated walk and XYZ density studies. One run covered each
of 67 devices and all 139 advertised configurations. The 64 hardware
entries included engineering proxies. That run also included the ideal and
human references and the since-retired phone proxy. All simulator checks passed. Physical calibration remains
open for every device.

On 2026-12-25, all five Apple iPhone profiles passed the same 12% tolerance
with 16,384 stationary samples each at 100 Hz. The table gives maximum
relative errors against predicted Allan deviation across six axes and
clusters of 1, 4 and 16 samples. The original totals below exclude these runs.

| Device | White baseline | White plus bias walk |
| --- | ---: | ---: |
| iPhone 4 | 3.35% | Unavailable |
| iPhone XR | 3.14% | 2.07% |
| iPhone 13 Pro | 2.21% | 3.05% |

These checks cover simulator behavior through 0.16 s. They cannot establish
long-term phone drift or settle the [source units](../../research/evidence/README.md#phone-studies).

## Phone study sources

- XR uses [Capuano et al., Tables 4–5](https://www.mdpi.com/1424-8220/23/17/7609) ([Wayback replay](https://web.archive.org/web/20261225210310/https://www.mdpi.com/1424-8220/23/17/7609)).
- iPhone 4 uses [Niu et al.](https://www.mdpi.com/2227-7102/5/1/26) ([Wayback replay](https://web.archive.org/web/20261225210252/https://www.mdpi.com/2227-7102/5/1/26)),
  [Figure 2 and Table 3](https://mdpi-res.com/d_attachment/education/education-05-00026/article_deploy/education-05-00026.pdf).

- iPhone 13 Pro uses [Lago, Tables 5.2 and B.1](https://hpcas.inesc-id.pt/~3dcave/papers/MSc_ArthurLago_2023.pdf) ([Wayback replay](https://web.archive.org/web/20261225210259/https://hpcas.inesc-id.pt/~3dcave/papers/MSc_ArthurLago_2023.pdf))
  with the [Kalibr noise convention](https://github.com/ethz-asl/kalibr/wiki/IMU-Noise-Model).

## Reproduce the review

From a checkout with development dependencies installed, run

```bash
python -m pytest -q tests/test_numerical_qualification.py tests/test_analog_devices.py tests/test_honeywell.py tests/test_pulse.py
python examples/qualification/qualify_catalog.py
python -m scripts.ci catalog
```

Open `artifacts/qualification/results.csv` for one row per configuration.
Each JSON file contains the SI values for acceleration XYZ followed by
angular rate XYZ. The three deviation rows correspond to clusters of
1, 4 and 16 samples. Open each device’s **References** in `artifacts/catalog.html` for public links,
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

The [campaign](../qualification/qualify_catalog.py) uses 16,384 intervals per run, fixed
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

Both ICM-42688-P profiles use the same axis densities. Select
`band_density` to isolate white noise without calibration or bias errors.

## Baseline reconciliation

This review covers eight packaged baselines. The table records changes
relative to commit `0e96f71`. For reproducibility, retain the configuration
and revision alongside the seed. The same seed with new parameters can
produce different measurements.

| Baseline | Previous input | Revised input | Basis |
|---|---|---|---|
| ICM-42688-P | 70 µg/√Hz on all axes | 65 / 65 / 70 µg/√Hz | DS-000347 Rev 1.8, p. 12 |
| Pulse-40 V1 | 100 / 1500 ppm scale, 50 ppm nonlinearity | 300 / 1000 ppm scale, 25 ppm nonlinearity | Accelerometer / gyro, firmware 3.x support table |
| HG1700 AG58/59/60/61/71 | Full bias budget twice | Each independent σ equals the combined σ divided by √2 | Combined variance preserved, allocation assumed |
| HG9900 | 100 µg and 0.0041 °/h drift σ | 25 µg and 0.0021 °/h | Product-page stability used as a proxy |
| HG9900 | 117 ppm accelerometer scale | 100 ppm stress point | 2018 brochure limit, not a typical value |

The HG1700 allocation uses Var(startup + drift) = Var(startup) + Var(drift)
at reset. The previous independent draws produced √2 times the listed
standard deviation. Equal variance is a sensitivity choice. A measured
startup distribution or an in-run time series could justify a different
split. The tests check the combined budget and both contributions.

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
  [Tables 1 and 2](https://invensense.tdk.com/wp-content/uploads/2020/04/ds-000347_icm-42688-p-datasheet.pdf#page=11)
  supply density amplitudes. The independent-axis covariance diagonal
  contains the squared SI amplitudes. Read `accel_noise_ug_sqrt_hz` on
  the offering for XYZ rather than the unused scalar field. Initial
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
  0.019812 m/s/√h. For AG58, the [NovAtel UIMU sheet, D10152 v15, p. 2](https://hexagondownloads.blob.core.windows.net/public/Novatel/assets/Documents/Papers/HG1700-SPAN58/HG1700-SPAN58.pdf#page=2)
  and [OEM7 performance table](https://docs.novatel.com/OEM7/Content/Technical_Specs_IMU/HG1700_IMU_Performance.htm)
  give ±37 g, ±1074 °/s, 100 Hz and 0.020 m/s/√h. These values define
  the selected configuration. The [general listing](https://novatel.com/products/gnss-inertial-navigation-systems/imus/hg1700-ag58)
  gives ±50 g and ±1000 °/s. Its applicability to the same assembly
  is unresolved. Other suffix-specific spans remain unconfirmed.

- HG5700 68905700-AA01/BA01/CA01 use N61-2474-000-001 p. 1,
  −54 to 85 °C, 600 Hz control, ±37 g and ±1074 °/s. The walk and
  bias conversions match the grade rows. The CA01 entry is 0.006 °/√h.
  Superscript 2 identifies the composite three-axis RMS. Both profiles
  assume equal axes. Repeatability as startup sigma,
  stability as drift sigma and 250/300 s time constants are assumptions.

- The [HG9900 performance table](https://www.honeywellaerospace.com/us/en/products-and-services/products/navigation-and-sensors/inertial-measurement-units/hg9900-inertial-measurement-unit)
  supplies ARW 0.0021 °/√h and VRW 0.0025 ft/s/√h (0.000762 m/s/√h).
  Both profiles use this pair. The older N61-1638-001-002, p. 2 gives
  ARW below 0.002 °/√h without a matching VRW. The ordering suffix
  remains unverified. The baseline takes startup spread from repeatability
  (0.0041 °/h and 25 µg) and maps stability to drift spread. A one-hour
  correlation time is assumed. The brochure gives strict one-sigma limits
  below 5 ppm and 100 ppm. The positive boundary values exercise scale
  sensitivity and do not predict typical signed calibration errors.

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
  noise. The retired phone fixture used the iPhone XR axis means from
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
