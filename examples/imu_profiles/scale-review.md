# What each IMU model can support

The [evidence ledger](../../research/README.md) explains how to reproduce
the [decision for each profile](../../research/README.md#source-and-decision-tables), inspect the
original figure and check an archived source.

Reviewed 26 December 2026. The [profile register](../../research/README.md#curve-and-fit-reports) contains
one row per sensor for 160 hardware profiles on 81 devices, plus the
ideal and human references. It identifies the input being reproduced,
configured mechanisms, limitations, evidence, and experimental alternatives.
**No elapsed hardware run has been qualified.** This remains true when a
simulation reproduces the configured equations, or the model agrees with
two nearby plotted points.

## Choose the question first

| Intended use | What to check | What remains open |
| --- | --- | --- |
| Isolate white noise | Check the profile's selected angular or velocity walk, spectral density or fitted coefficient, rate, bandwidth and noise convention. | A correct conversion cannot reproduce hidden filtering or the sensor's full noise spectrum. |
| Compare at an averaging time τ | Inspect both neighboring readings on the relevant axes, their actual times, measurement conditions and separate study panels. | A spot check cannot validate the intervening curve or a different grade. |
| Run between external corrections for T seconds | Check startup, calibration, correlation, thermal history and any omitted slow errors. Use the residual sensitivity as a test design aid. | Absolute angle and velocity error require reference truth and repeated trials. A constant offset cancels from a within-run Allan difference. |
| Reproduce a simulation | Save the coefficients, sample period, realization seed, device-draw seed when used, units and software revision. | Repeated simulations test model behavior. They supply no independent hardware sample. |

In the [catalog guide](../../docs/catalog.md#check-evidence-for-a-requested-time),
`averaging_s` and `duration_s` select the second and third questions.
A day with corrections every 30 s needs a 30 s error budget, repeated
across the day under the actual conditions. The stationary examples do
not simulate an estimator, vehicle, thermal cycle or corrections.

**Reading the results.** Open `artifacts/catalog-scales/quicklook.csv`
after generation for one row per offering. Each Allan column is a
description of the available evidence. “Model low” means the configured
prediction is too small at one or more readings. “Close” requires all
available comparison axes on both sensors. The register distinguishes a
single unspecified trace from XYZ. “Repeats differ” flags a separate panel
with at least one reading outside or too close to the tolerance boundary.
“Separate study only” can mean just one axis. Inspect `agreement.csv`
before applying any result. Missing entries never stand for zero.

## Findings across time scales

| Averaging time | Devices compared | Profiles compared | Close on reported traces | Close on named XYZ | Model low on both sensors |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 s | 14 | 27 | 7 | 5 | 0 |
| 10 s | 24 | 43 | 20 | 19 | 1 |
| 1 min | 27 | 49 | 1 | 0 | 33 |
| 5 min | 27 | 49 | 2 | 0 | 47 |
| 15 min | 27 | 49 | 1 | 0 | 46 |
| 30 min | 25 | 46 | 0 | 0 | 45 |
| 1 h | 21 | 38 | 0 | 0 | 37 |
| 2 h | 19 | 34 | 1 | 1 | 33 |
| 4 h | 10 | 16 | 0 | 0 | 15 |
| 8 h | 1 | 1 | 0 | 0 | 1 |
| 12 h | 1 | 1 | 0 | 0 | 1 |
| 24 h | 1 | 1 | 0 | 0 | 1 |

The table uses the **primary** figure only. It excludes uncertain unit
interpretations, missing data, large gaps, ambiguous axis matches and
sensitive endpoints. Both-sensor underprediction requires at least one
low reading per channel with no countervailing high reading. The numerator
and denominator change with τ. The short and long rows do not follow a
fixed cohort. Nineteen hardware names at two hours share ten gyro source
documents. Several suffixes use the same printed curve. The one close
two-hour result is the [BMI088 board study](../../research/lidar/README.md#bmi088-board-study).
The two readings around that time come from the study that supplied the
coefficients. Earlier points disagree, especially on gyro Y.

- 55 profiles on 30 devices have primary readings for both sensors.
  Six of those profiles use provisional readings. Two other profiles
  have unnamed gyro traces only. One BMI085 profile has a separate
  acceleration study only. The remaining 104, including both references,
  have no matched trace.

- 110 of the 160 hardware profiles use only white stochastic noise.
  Of 45 with startup and stationary drift, two also use flicker. Five
  study profiles add wandering bias to white noise. No extrapolation of
  a noise-only result can establish bias behavior.

- 88 profiles on 53 devices have a separate reported stability value for
  at least one sensor but omit evolving bias. This includes one reported
  phone value on acceleration alone. These counts exclude combined budgets
  such as HG1700 and unassigned gyro axes from the ICM-42688-P study.

- For 128 profiles, the selected white input can be reconciled to a
  specification, a derived value, a study or a donor, with five diffusion
  inputs also checked. For the other 34, the reference is a control or
  assumption. Ten of the 128 use component specifications as proxies.
  Checking the donor says nothing about the installed unit's filtering.

### How much do the optional cases help?

[Compare against the same readings](../../research/allan/docs/stress.md#checking-the-same-readings)
before choosing a case. At 7,200 s, alternative predictions reduce
the largest discrepancy on 19 of 19 comparable devices. Thirteen
are within the local reading tolerance. Only the two Pulse-80 fits,
which share figures, also pass the existing two-channel experimental
fit screen. Each statement concerns an averaging time. No physical
run duration follows from it.

## Check the input against the source

**Source values for this profile** on the device page lists the input
before conversion. Download the values to retain the original tokens and
locations. The [source register](../../packages/imu-catalog/src/imu_catalog/qualification/source_cells.json)
and [replay code](../../research/allan/capture/cells.py) check both sensors separately.
The 525 records in `source_checks.csv` comprise 324 white inputs or explicit
gaps, ten bias diffusion inputs and 191 separate stability references.
Each record covers its applicable axes. A stability number is never added
to the white input.

| White input source | Profiles | What was checked |
| --- | ---: | --- |
| PDF | 113 | 285 distinct number locations across 26 editions, including the associated stability and diffusion inputs. File hashes and printed numbers can be checked offline. |
| PDF outlines | 1 | 12 discrete variances from Table III on page 9 of the BMI088 board study. Each value has a bounding box and an exponent check. |
| Product table | 12 | Selected rows for HG9900 and five Pulse products. Web pages can change. |
| Author file | 2 | 24 axis values from [M3DGR calibration](https://github.com/sjtuyinjie/M3DGR/blob/5fc892c84defef42feb2418f7d38897bef40f490/calibration.md), excluding the axis average. |
| Control or engineering assumption | 34 | No external white coefficient to verify. Includes all 32 machine-control scenarios and two references. |

The register stores a printed token followed by its location. For PDFs
this is a one-based page and a bounding box in points from the top left,
in x₀, y₀, x₁, y₁ order. For the author file it is a line number.
Product tables cite the archived HTML and have no page number.
One value means shared, two mean XY and Z, and three mean X, Y and Z.
The grade, column, exponent, unit and footnotes still require review by a
reader. For example, the HG1930 standard pitch/yaw entry reads 0.09 with
footnote 5. The interpreted units for the iPhone 4 and 13 Pro remain
provisional. Matching the printed digits does not resolve those conflicts.

### When the manufacturer explicitly defines an Allan minimum

For five ADIS16575/76/77 variants, note 4 of Tables 2 and 3 defines
gyroscope in-run stability using the minimum of the Allan deviation.
The [reviewed edition](../../examples/imu_profiles/archive_checks.json) is
Rev. 0, pp. 4–5. [Rev. A, pp. 5–6](https://www.analog.com/media/en/technical-documentation/data-sheets/adis16575-16576-16577.pdf#page=5)
retains the definition and the two typical values. With white coefficient
N in °/s/√Hz and typical minimum M converted to °/s, the white line
passes M at τ = (N/M)² seconds.

| Gyroscope range | Typical minimum | Walk input | 10–40 Hz density input |
| --- | ---: | ---: | ---: |
| ±450 °/s | 2 °/h | 36 s | 51.84 s |
| ±2,000 °/s | 7.5 °/h | 7.84 s | 8.2944 s |

Later white predictions fall below the typical statistic. This is a
diagnostic for omitted processes. It gives no bound or approval at earlier
times. Even the lowest sampled readings in Rev. 0 Figures 7 and 8 vary
by axis, about 1.51–1.63 and 5.49–6.16 °/h respectively. The 30 rows of
`gyro_minima.csv` compare ten profile selections across three axes using
two shared figures. The table minima are typical values, not limits on
individual samples. The comparison does not apply to an unspecified
bias statistic, an elapsed run or the acceleration tables.

## Which models to use

### Honeywell

All 30 devices have direct document checks. None of the 54 profiles
has a matched exact-grade Allan curve covering its long-term dynamics.
[Operating conditions](../../packages/imu-catalog/src/imu_catalog/qualification/conditions.json)
preserve the exact documents, page coordinates and time qualifiers.
[Honeywell profile definitions](honeywell.md)
give the row selections and unit conversions.

| Family | Current use | Check before extending the result |
| --- | --- | --- |
| HG1120 | Room and full-temperature noise inputs | The [June 2017 performance conditions](../../packages/imu-catalog/src/imu_catalog/qualification/conditions.json) limit both in-run stability entries to less than one hour. The simulation omits startup and drift even inside that period. |
| HG1125 | Full-temperature walks at the chosen guidance rate | The −90° phase point cannot supply a −3 dB filter. No averaging interval accompanies the stability table. |
| HG1930 | Separate typical full-temperature and standard rows | [Page 2 of the 2018 brochure](https://www.honeywellaerospace.com/content/dam/aerobt/en/documents/landing-pages/brochures/N61-1637-000-000-HG1930InertialMeasurementUnit-bro.pdf#page=2) marks the walks as maxima in both tables. Preserve roll versus pitch/yaw in the standard grades. The 350 ms startup capability gives no settled-bias distribution. FFI 2014/01970 omits the tested suffix. |
| HG4930 | Factory-fresh, full-life and S-Class coefficients | The [2017 performance conditions](../../packages/imu-catalog/src/imu_catalog/qualification/conditions.json) give a less-than-one-hour gyro condition for AA51, BA51 and CA51. The newer 15 s startup and separate one-month footnote cannot supply a 24 h drift law. The [S-Class](https://aerospace.honeywell.com/content/dam/aerobt/en/documents/learn/products/sensors/brochures/N61-2067-000-001_HG4930_S-Class_IMU-br.pdf#page=2) has different bandwidth, range and output conditions. |
| HG1700 | Combined bias budget split into assumed startup and stationary components, or isolate white noise | [Hou, §5.2.2](https://www.ucalgary.ca/engo_webdocs/NES/04.20201.HaiyingHou.pdf#page=128) and [Yi, Appendix B](https://earthsciences.osu.edu/sites/earthsciences.osu.edu/files/report-484.pdf#page=169) supply family studies. Neither establishes the suffix. The latter also removes a temperature trend. |
| HG5700 | Grade-specific walks and a baseline sensitivity study | The drift time scales are assumed. CA01 uses the published three-axis RMS walk equally on all axes. Check per-axis starts and slow drift before relying on long averages. |
| HG9900 | Compare a selected scalar specification with a stationary drift scenario | The one-hour correlation is assumed. The product page and brochure differ, and the ordering suffix and split of gyro bias remain unresolved. |

The [ring-laser sensitivity study](../../research/allan/docs/independent.md)
checks a longer correlation against both HG1700 datasets and compares
2–24 h model projections. [Nassar, Fig. 2.10](https://www.ucalgary.ca/engo_webdocs/KPS/03.20183.SNassar.pdf#page=51)
shows autocorrelation after denoising. The [HG9900 positioning experiment](https://ntrs.nasa.gov/citations/20230000176)
reports a system error. Neither supplies a verified drift spectrum for
an individual grade.

For seconds, prioritize restart and settling tests on the 36 HG1120,
HG1125, HG1930 and HG4930 profiles. For minutes, test the assumed 250 s
and 300 s correlations in HG1700 and HG5700. For hours, include HG9900.
At 24 h, holding the initial gyro drift fixed would give **12.02×** the
integrated standard deviation of that drift term on HG1700 and HG5700,
and **3.54×** on HG9900. This isolates one modeling choice. It supplies
neither a correction factor for total error nor an uncertainty bound.
See the [calculation and acquisition priorities](../../research/allan/docs/horizon.md#honeywell-review-by-time-between-corrections).

### What the Honeywell measurements show

The family pages include separate studies under **Family research**.
Their record lengths describe the individual experiments. None gives
a time limit for any named catalog grade. The readings are excluded from
the counts above. The [coordinate register](../../research/allan/data/related.json)
stores the exact editions, PDF crops in points, embedded image numbers,
excluded legends, plot frames, axis limits and sample positions.

- **HG1700.** Hou's Figures 5.7–5.8 use 100 Hz increments over two hours.
  At short times quantization is evident. At long times accelerometer
  deviations turn up by different amounts on the three axes. Yi's Figures
  B.21–26 use about eight hours at 100 Hz with a quadratic temperature
  trend removed. The plotted σ, rate units, fitted slopes and Table B.7
  support reading deviation under the variance headings. The three gyro
  panels use three different vertical scales. At about one second the
  recovered coefficients agree with Table B.7 within 5%. That checks
  transcription only. Colored traces are sampled near quarter decades,
  skipping obscured columns and ambiguous strokes. A two-pixel search
  and a six-pixel maximum vertical span limit this procedure. No bands
  of statistical confidence are inferred from the images.

- **HG1930.** [FFI 2014/01970, Figures 3.143 and 3.156](https://kudos.dfo.no/dokument/16a32fc8-ee98-4b96-8980-ed8c29aea582/filer/ad233042-291b-4cb8-ad88-a69a611fdf2c.pdf#page=119)
  uses one-second pre-summing. Gyro τ is plotted in hours and accelerometer
  τ in seconds. Assigning all of the first Z gyro reading to white noise
  gives about 0.062 °/√h. The text gives 0.60 °/√h yet claims compliance
  with a much lower limit. The discrepancy remains unresolved. The
  AA90 document in the bibliography does not identify the unit tested.
  The [grade comparison](../../research/allan/docs/horizon.md#transfer-to-the-six-catalog-configurations)
  finds that adding flicker reduces acceleration mismatch and increases
  gyro mismatch at the later points. The [one-minute averages](../../research/evidence/README.md#hg1930-power-cycles)
  span about 41 hours of elapsed time. They give no independent
  duration guarantee.

- **HG4930.** [Luong, §6.3.1](https://ir-api.ua.edu/api/core/bitstreams/c4f3c18f-6263-4b0d-a102-6ecc0599aabf/content#page=174)
  describes about 30 hours stationary. The 600 Hz stream and 100 Hz
  increments are distinct. The exact calibration stream, grade and
  applicable axes remain unresolved. [Table 6.3](https://ir-api.ua.edu/api/core/bitstreams/c4f3c18f-6263-4b0d-a102-6ecc0599aabf/content#page=188)
  supplies the uninflated white and bias diffusion coefficients.
  We checked all four in the [archived table](https://web.archive.org/web/20261018023940id_/https://ir-api.ua.edu/api/core/bitstreams/c4f3c18f-6263-4b0d-a102-6ecc0599aabf/content#page=188). The equivalent walks are 0.03469 °/√h and 0.03258 m/s/√h.
  Equating N²/τ with K²τ/3 gives about 172 and 59 seconds respectively
  if this two-term model applies. These times follow from the coefficients.
  [Figure 6.16(a)](https://web.archive.org/web/20261018023940id_/https://ir-api.ua.edu/api/core/bitstreams/c4f3c18f-6263-4b0d-a102-6ecc0599aabf/content#page=187) shows three axes. The caption says variance, the axes say deviation
  and the horizontal scale lacks a time unit. We retain the figure as
  family evidence and exclude it from fitting. Under a proportional
  time scale, [all six traces rise faster](../../research/evidence/README.md#hg4930-late-rise)
  over the selected interval than white noise plus bias walk predicts. We also exclude the larger
  coefficients used in subsequent estimator tuning.

### Other hardware and references

| Hardware | Use and limits |
| --- | --- |
| Analog Devices | Match the chosen walk or spectral band first. Filter conditions and axis dependence matter. Preserve the individual ranges and shared source figures. See the repeated ADIS16470 test below. |
| SBG Systems | Keep Pulse-40 V1 provisional because its heading conflicts with the units. Treat V2 separately. Pulse-20 has differing VRW entries. Only experimental Pulse-80 and Pulse-80 OEM pass the two-channel local screen at 7,200 s. Both use one source pair. |
| Apple | [iPhone 4](https://www.mdpi.com/2227-7102/5/1/26) has an eight-hour static test with an unresolved unit convention. [XR](https://www.mdpi.com/1424-8220/23/17/7609) has a four-hour test with provisional Y curves only. [13 Pro](https://hpcas.inesc-id.pt/~3dcave/papers/MSc_ArthurLago_2023.pdf#page=47) has eight-hour input estimates without a matched plot. A fitted diffusion coefficient cannot determine its own useful horizon. |
| Xsens MTi-630 | Use the datasheet densities for isolation. The [IILABS comparison](../../research/lidar/README.md#xsens-mti-630-consistency-check) shows a short-time acceleration discrepancy and increasing gyro disagreement over minutes. No claim about the onboard attitude solution. |
| Livox, Ouster and RealSense | Distinguish revision-specific component proxies from assembled measurements. Avia and MID-360 have separate M3DGR fits without a documented fitting interval. The published 200 Hz stream gives no bias model. L515 supports 100, 200 and 400 Hz. Ouster Rev C/D and Rev 7.1 use different chips. |
| TDK and Bosch | Treat a density as a white input at a stated rate. [ICM-40609-D](https://product.tdk.com/system/files/dam/doc/product/sensor/mortion-inertial/imu/data_sheet/ds-000330_icm-40609-d_v1.2.pdf#page=10) and [IAM-20680HT](https://invensense.tdk.com/wp-content/uploads/2022/11/DS-000481-IAM-20680HT-Rev.1.0-TYP.pdf#page=9) have PDF anchors for the cited operating conditions. For IAM-20680HT and both Ouster Rev. 7.1 proxies, [Rev. 1.1, pp. 9–10](https://web.archive.org/web/20251009020117id_/https://product.tdk.com/system/files/dam/doc/product/sensor/mortion-inertial/imu/data_sheet/ds-000481-iam-20680ht-v1.1.pdf#page=9) supplies the noise values. Rev. 1.0 independently documents the same numbers. Study results below apply to their named components, with no transfer to installed sensors. |
| Caterpillar and Trimble | All 32 configurations are engineering scenarios. Keep warm-up with GS520 alone. The [part list](https://img1.wsimg.com/blobby/go/45f2fee8-1776-4245-b6f4-c30725991390/Trimble%20Part%20Numbers%20%2B.pdf#page=14) supports identification only. The [weighing system approval](https://web.archive.org/web/20261225215851id_/https://www.industry.gov.au/sites/default/files/nmi/certificates-approval/2026-01/6-20a-15_r1.pdf#page=3) documents a system tilt cutoff. Neither [333-8538](https://parts.cat.com/en/catcorp/product/333-8538) nor [670-0535](https://parts.cat.com/en/catcorp/product/670-0535) has a verified sample or drift interval here. |
| Ideal and human | Software control and engineering threshold analogy. No physical hardware or physiological horizon. |

The [Boxi study](https://arxiv.org/abs/2504.18500v1) and
[GrandTour instrument list](https://arxiv.org/abs/2602.18164v3)
identify the hardware behind the [four calibration streams](https://github.com/leggedrobotics/grand_tour_box/tree/5056e5bf1de133c97daf91adda87c4ccbcbe1f3a/box_calibration/box_calibration/calibration/allan_variances).
The [original calibration discussion](https://github.com/leggedrobotics/grand_tour_box/issues/596#issuecomment-2371563122)
flags the ADIS acceleration result. The [CPT7 clarification](https://github.com/leggedrobotics/grand_tour_box/issues/1165#issuecomment-3370512634)
confirms the coefficients. A shared step explains the ADIS ripples
better than a pure bias walk. Treat the camera and LiDAR integration
conditions separately when reading [the stream comparisons](../../research/allan/docs/independent.md).

## How the comparisons work

The grid covers twelve time scales, all 162 profiles and six axes,
giving 11,664 model checks. Measured points retain their own abscissas.
At an exact time use that reading. Otherwise compare the model at **both**
neighboring readings. Leave gaps wider than half a decade open. Do not
interpolate the measurement. An unspecified axis can only be compared where
all three model predictions coincide. Squared ordinates are square-rooted
once before comparing deviations.

The local tolerance is 0.15 decades in absolute log₁₀ deviation, a
factor of about 1.41. The check subtracts a documented reading allowance
from the acceptance threshold and adds it to the rejection threshold.
A point in between is sensitive to reading error. For new Analog Devices
endpoints, also test whether a single PDF point could shift the requested
time off the trace. Four comparisons at four hours are excluded by that
test. This is an engineering screen, without a statistical coverage claim.

### Figure resolution

For the vector plots from Analog Devices, allow a one-point offset on
each axis. For the Pulse mean traces, use the two-pixel shift from the
original calibration. Convert both to decades using the frame limits or
tick coordinates. If x and y can shift by Δx and Δy decades, reserve
Δy + Δx/2 decades from the tolerance. This is a conservative reading
test. It does not assign a probability to the measurement or the fit.

The factor ½ bounds the absolute log slope of the **additive model**
used for these comparisons. White and bias-walk variances have slopes
−1 and +1. For stationary Gauss–Markov variance the varying part is
h(x)/x², where x is the ratio of averaging time to correlation time
and h′(x) = 2(1 − exp(−x))², h(0) = 0. The derivative is increasing,
and h′(x)/x² is decreasing. Integration gives h(x) ≤ x h′(x) ≤ 3h(x).
Thus the variance slope is between −1 and +1. A sum of positive
variances has their variance-weighted slope, including the finite bank
of correlated-time components. Taking a square root halves it. This
argument excludes clipping, filtering, quantization and thermal trends.

At 10 s, 26 of 42 primary comparisons match on the original readings.
Seven of those are sensitive to plot resolution, leaving 19 close.
For the separate long-duration fits, the central two-hour comparison
admits four gyros and six accelerometers. Only Pulse-80 and Pulse-80 OEM
remain on each channel after the coordinate test. They share the same
figures. There is no independent two-hour validation for either variant.
For ADIS16500, ADIS16501, ADIS16507-2 and ADIS16507-3, the experimental
acceleration fit remains eligible to about 5,623 s. In each case the
10,000 s reading needed to bracket two hours is sensitive to the allowance.

The original fits use a frozen grid. Additional [Analog Devices endpoints](../../research/README.md#curve-and-fit-reports),
[Pulse axes](../../research/allan/data/pulse_axes.json) and [Pulse checks](../../research/allan/data/pulse_checks.json) stay
out of that calibration. At five extra Pulse-80 gyro times around 64–401 s,
all 15 XYZ comparisons fall within tolerance. This is another part of the
same drawing. Curves shared across physical suffixes retain the same source
hash. The [provisional readings](../../research/allan/data/supplement.json) preserve page and pixel
coordinates, units and the reason a reading may be unreliable.

### Independent measurements

- [Lethander and Taylor, Figs. 10–11](https://navi.ion.org/content/navi/70/3/navi.563.full.pdf#page=17)
  provide 20 five-hour runs on one ADIS16470 and twelve X-gyro unit
  traces. The graphs show variance. Clipped intersections are excluded.
  Near 30 min, both readings around the target are evaluated at about
  1,311 and 2,621 s. Across units the measured X deviation is 2.11–10.63
  times nominal. The experimental fit is also low. It retains its original
  figure interval in `primary_fit_intervals_s` for audit, but loses every
  gyro interval after applying the separate panel check. Each independent
  named-axis panel must have matching brackets on every trace. This
  conservative veto is a policy choice. No cross-panel line pairing is
  assumed and the one unit could also be one of the twelve.

- [Zhu et al., Fig. 2](https://www.mdpi.com/2072-666X/17/8/969) show eight
  ICM-42688-P gyro traces at 200 Hz in an eight-hour test. The individual
  axes are not identified and the catalog assumes 1 kHz. Keep the two
  groups separate. These cannot establish independent XYZ coverage.

- [Huang et al., Fig. 9 and Table III](https://doi.org/10.1109/JSEN.2022.3229475)
  report a 12 h test at 100 Hz ([PDF](https://imumaster-1257689502.cos.ap-shanghai.myqcloud.com/2023/02/An_Optimal_Fusion_Method_of_Multiple_Inertial_Measurement_Units_Based_on_Measurement_Noise_Variance_Estimation.pdf#page=9), [archive](https://web.archive.org/web/20240330173920id_/https://imumaster-1257689502.cos.ap-shanghai.myqcloud.com/2023/02/An_Optimal_Fusion_Method_of_Multiple_Inertial_Measurement_Units_Based_on_Measurement_Noise_Variance_Estimation.pdf#page=9)).
  Near two hours the gyro and acceleration readings are roughly 5–16
  and 18–28 times the **200 Hz chip** predictions. The separate
  [100 Hz board study](../../research/lidar/README.md#bmi088-board-study)
  meets the local tolerance on all six axes there. [Zimmermann](https://www.h-ka.de/fileadmin/Hochschule_Karlsruhe_HKA/Bilder_FK-IMM/IMM_GEO/GUN/Abschluss/GUN_2203_Zimmermann-Thesis.pdf#page=1)
  provides an additional X acceleration trace. Its record length is unknown.

- [Jain, CMU-RI-TR-26-31, Fig. B.20](https://publications.ri.cmu.edu/storage/publications/2026/05/ri_thesis_20260505225109.pdf#page=231)
  supplies a 66 h ICM-20948 test at 100 Hz. Near two hours all six
  channels exceed the 200 Hz model, by about 41–137 times across axes.
  At 24 h only two disjoint windows fit. The unusually broad limits
  come from the study's approximation in Appendix B. They are distinct
  from model ensemble quantiles. [Jao et al., Fig. 2](https://bpb-us-e2.wpmucdn.com/faculty.sites.uci.edu/dist/e/700/files/2023/04/IEEE_Inertial_2023_Prioritizable_IMU_Array_v3.pdf#page=3)
  supply another 1,800 Hz test with unnamed axes.

See [the panel data](../../research/allan/data/replication.json), [BMI088 extraction](../../research/allan/data/bmi088.json)
and [ICM-20948 extraction](../../research/allan/data/icm20948.json). The source checks include
85 condition entries in 44 PDF editions for 79 physical devices. The remaining two use the Cat part
listings above. The PDF check verifies exact bytes, page and populated
regions. Each interpretation requires reading the document.

## Can a fit transfer?

The [catalog prediction review](../../research/allan/docs/prediction.md)
holds out entire source groups when testing family and class transfers.
It also tests earlier fits against **every** eligible later reading,
including points between the checkpoints used below.

A fit that explains one chart may fail over a longer span, on another
unit or at a different sampling rate. The following experiments are
research diagnostics. They do not update the default configuration,
its published specifications or the strict eligibility intervals.

1. [Prefix prediction](../../research/allan/models/forecast.py) holds N fixed and replaces time-varying
   bias with finite-band flicker F or F plus independent bias walk R.
   Train separately per axis through half or one quarter of the requested
   time. Always withhold both target neighbors and the newly extracted
   PDF endpoints. Require six training points and a decade of coverage.
   With 16 components spanning 1–10,000 s, FR matches the centerlines
   on both cuts for eight nominal inputs at two hours and three at four.
   Only the two Pulse-80 packages pass both cuts with the allowance.
   With a 1,000 s upper correlation time and the shorter prefix, all
   eleven fail at least one axis. This sensitivity prevents promotion.
   The [matched shared-coefficient test](../../research/allan/docs/stress.md#does-a-shared-bias-model-explain-the-misses)
   keeps the same early data. Sharing slow amplitudes across the three
   axes loses both two-hour matches.

2. [Reconstruction](../../research/allan/models/forecast_checks.py) exercises those eleven configurations
   through 172,800,000 native intervals and 66 selected axis comparisons
   using 512 paths of 16 windows. Empirical Allan deviation differs from
   the discrete prediction by at most 2.26%. This tests the software.

3. [Cross-panel tests](../../research/allan/models/transfer.py) use training cutoffs of 100 and 700 s,
   compare all later values on each panel and keep the tested groups
   separate. Fixed white W and refitted white N are mutually exclusive.
   G is a stationary Gauss–Markov component. Twelve combinations span
   fixed and fitted white inputs, flicker, stationary and unbounded bias.
   For ADIS16470, fitting FR through 100 s reduces the median X log RMS on
   the 12-unit panel from 0.571 to 0.100 decades, yet only three units
   remain close at every later point. G through 700 s covers eight units,
   but its time constant hits the search ceiling. No choice passes every
   line of any independent panel under both cuts.

4. [Published coefficient check](../../research/allan/models/adis16470_transfer.py) uses the printed
   Table 5 means, verified alongside the sample deviations. Table 1 gives
   the direct B contribution as B × √(2 ln 2 / π). The software's finite
   bank matches this only at its 100 s center. Applying the reported
   conservative chi-square method's **mean** coefficients gives 64 of
   228 readings above the reconstructed prediction by more than 0.012
   decades on the 12-unit panel. Per-run estimates and bounds do not
   survive averaging coefficients. This is a new comparison, separate from
   the authors' individual fits. The 54 finite-bank ensemble checks agree
   with the discrete simulation predictions within 1.49%.

## Completing the two-level review

The [profile register](../../research/README.md#source-and-decision-tables) separates
the short input, agreement at 1 s, comparison with a figure, slow model
choice and elapsed-time qualification. The [group register](../../research/README.md#source-and-decision-tables)
counts nominal identities once per hardware group. Empty limits are unknown.
Consult the [extrapolation study](../../research/allan/docs/stress.md) for
additional iPhone 4 and BMI085 readings, retrospective fits, and cases
where a different component supplies the assumed time dependence.
These comparisons do not upgrade the prediction screens above.

### Additional figure sources

| Edition | Use in the comparison |
| --- | --- |
| [SBG Pulse-40 V1, gyro figure](https://support.sbg-systems.com/sc/imu/files/latest/149815355/149815353/1/1774453506049/AV_gyr.png) | Retain the [provisional interpretation](../../research/allan/docs/agreement.md#pulse-40-v1) because the heading and dimensions disagree. |
| [Pulse-40 preliminary leaflet, p. 3](https://www.sbg-systems.com/wp-content/uploads/SBG-Pulse-40-MK012EN.pdf#page=3) | The one-year repeatability figure includes accelerated aging. Its use as startup uncertainty is an assumption. |
| [Brody et al., pp. 11–12, Tables 2 and 3](https://arl.devcom.army.mil/wp-content/uploads/sites/3/ARL-TR-9798.pdf#page=17) | The [100 s HG9900 comparison](../../research/allan/docs/stress.md#hg9900-correlation-time) tests the published simulation choice. |
| [Kjørsvik et al., Table 1](https://www.isprs.org/proceedings/XXXVIII/Eurocow2010/euroCOW2010_files/papers/22.pdf#page=3) · [Archived PDF](https://web.archive.org/web/20240414002353id_/https://www.isprs.org/proceedings/xxxviii/eurocow2010/euroCOW2010_files/papers/22.pdf) | The [HG9900 sensitivity test](../../research/allan/docs/stress.md#hg9900-correlation-time) borrows the NAVLAB processing times for gyro and accelerometer bias. It retains the configured amplitudes. |
| [Sequeira et al., Table 1](https://www.flarebright.com/wp-content/uploads/2024/12/GPS-FreeCapabilityAssessment_UPDATED.pdf#page=4) | Retain original markers for four HG9900 entries borrowed from HG1700 in the [external simulation record](../../research/allan/data/simulation_inputs.json). |
| [Hou, Tables 5.3 and 5.4](https://www.ucalgary.ca/engo_webdocs/NES/04.20201.HaiyingHou.pdf#page=130) | The [source cells](../../research/allan/data/coefficients.json) retain uncertainty entries alongside the coefficients. |
| [Yi, Tables B.7 to B.15](https://earthsciences.osu.edu/sites/earthsciences.osu.edu/files/report-484.pdf#page=198) | Compare the Allan, spectral and adopted terms in the [HG1700 sensitivity study](../../research/allan/docs/stress.md#hg1700-acceleration-walk). |
| [Yu et al. 2023, Figures 3–10](https://ipnt.or.kr/2023proc/61) | Download the attachment. Figures 5–10 show HG5700AA01 thermal calibration residuals. Figures 3–4 concern a different HG1700 suffix. |
| [NIST SP 1065, equation 7](https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication1065.pdf#page=25) | Apply the second-difference form to the hypothetical boundary errors. |
| [Pulse-80 gyro plot](https://support.sbg-systems.com/download/attachments/160303021/pulse_80_av_gyr.png?version=1&modificationDate=1797437552542&api=v2) | Additional visible Y and Z points check a short-time hypothesis. |
| [IILABS calibration sequences](https://jorgedfr.github.io/3d_lidar_slam_benchmark_at_iilab/content/dataset/sequences/calibration_sequences/) | Recover the plotted MTi-630 fit separately from the observed axes. |
| [Kos et al. 2016, Figure 4](https://www.mdpi.com/1424-8220/16/3/301) | Retain the plotted dyadic times for one iPhone 4. The six-phone mean is a separate statistic. |
| [Bakalli et al. 2021, Figures 2 and 7](https://scaillet.ch/pdfs/MS_GMWM.pdf) | Earlier BMI085 scales. Check corresponding ordinates before reusing them. |
| [Bakalli et al. 2023, Figures 1 and 6](https://www.unige.ch/gfri/application/files/8216/7947/7781/MS_GMWM.pdf) | Eight X traces supply relative shapes. The example plot uses a different scale. |
| [SMAC Haar convention](https://smac-group.github.io/computing/2016/05/23/process-to-haar-wavelet-variance-formulae.html) | Each adjacent averaging window spans half the dyadic support. |
| [Bosch preliminary flyer](https://www.bosch-sensortec.com/media/boschsensortec/downloads/product_flyer/bst-bmi085-fl000.pdf) | Retain the independent instability figure. It does not supply a flicker spectrum. |
| [Buchanan 2023, Figure 2.5](https://ora.ox.ac.uk/objects/uuid%3Acc933f71-fbac-41a4-8166-04eed1283d80/files/dxd07gt363#page=31) | The three-hour acceleration example uses 100 Hz. Only the archived prefix has been hashed. |

## Reproduce the review

Use the development environment with NumPy, SciPy, PyMuPDF and Pillow.
The tracked coordinates and numerical inputs permit offline rebuilding.
For byte checks, supply local copies from the links in the source records.
The extraction CLIs expect the original files using the documented names
in their modules. No source PDFs or images are required at runtime.

```sh
python examples/qualification/qualify_catalog.py
python -m examples.qualification.horizon --reuse-native
python -m research.allan.long_profiles
python -m research.allan.validation.qualification
python -m research.allan.horizons
python -m research.allan.models.forecast
python -m research.allan.models.forecast_checks --native
python -m research.allan.models.transfer
python -m research.allan.models.adis16470_transfer
python -m research.allan.capture.related
python -m research.allan.capture.cells
python -m research.allan.ledger --refit
python -m research.allan.package_review
python -m research.allan.validation.export_scenarios
python -m scripts.ci catalog
```

The [numerical review](../../research/allan/docs/horizon.md) explains simulation seeds, caching,
record lengths, order of operations and analytical limits. For offline
replay from physical documents, use the following independent checks.

```sh
python -m research.allan.validation.check_conditions artifacts/source-pdfs "$source_dir" "$lidar_dir"
python -m research.allan.capture.cells --sources artifacts/source-pdfs "$source_dir" "$lidar_dir" \
    --m3dgr "$source_dir/m3dgr_calibration.md"
python -m research.allan.models.adis16470_transfer --sources "$source_dir"
python -m research.allan.capture.supplement --sources "$source_dir"
python -m research.allan.capture.component_studies --sources "$source_dir"
python -m research.allan.capture.replication --sources "$source_dir"
python -m research.allan.capture.related --sources "$source_dir"
python -m research.allan.capture.digitize --edges
python -m research.allan.capture.pulse --independent
python -m research.allan.capture.pulse_visibility --images artifacts/source-images
```

Use the exact bytes identified in the extraction scripts. In the local
study directory, `m3dgr_calibration.md` is the unmodified author file
from the commit above. The file aliases for the component tests are `cmu.pdf`,
`uci.pdf` and `huang.pdf`. The HG1700 studies use `hou.pdf` and `osu.pdf`.
The repeats use `leth.pdf` and `mic.pdf`. The
additional studies use `karlsruhe.pdf`, `education-05-00026.pdf`,
`sensors-23-07609.pdf`, `AV_gyr.png` and `AV_acc.png`. The last two
commands use the existing local catalog PDF and Pulse figure caches.
Ordinary catalog builds read the checked-in coordinates without these files.

The output directory `artifacts/catalog-scales/` contains the following
tables. Each profile is identified by the device ID and profile key.
The package command checks identities and table coverage, then collects
the review, input coordinates, configuration checks and numerical
results in `review.zip` with a SHA-256 manifest. It leaves out original
publications and images.

| File | Interpretation |
| --- | --- |
| `quicklook.csv`, `summary.csv` | One row per profile and aggregate counts by averaging time |
| `profiles.csv`, `conditions.csv` | Scope, coefficients, missing dynamics, source-specific timing and operating conditions |
| `source_checks.csv`, `gyro_minima.csv` | Printed values and locations, SI conversions and comparisons with defined gyro Allan minima |
| `scales.csv` | All modeled axes, actual discrete times, analytical and simulated deviation, accumulated error, assumptions and sensitivity |
| `agreement.csv`, `readings.csv` | Local decisions and original primary measurements, units, axis, figure, limitations, source hash and model ratios |
| `family_readings.csv`, `family_coefficients.csv` | Unsuffixed Honeywell studies, with printed and SI values kept outside qualification |
| `printed_cells.csv` | Published tokens, units, printed ± entries, cell and table coordinates. Empty values carry a separate flag. |
| [short_windows.csv](../../research/README.md#source-and-decision-tables) | Readings at 0.1 to 1 s by profile and trace. Blank endpoints indicate no readings in this interval. |
| `case_checks.csv`, `case_traces.csv` | Matched readings for selected profiles and optional cases. Keep provisional readings and separate studies apart from two-sensor checks. |
| `bias_timing.csv` | Same stationary variance tested at two assumed correlation times. Compare the effect on Allan deviation with the effect on the integrated error. |
| [walk_times.csv](../../research/README.md#source-and-decision-tables) | First native sample counts at which bias walk matches or exceeds white variance in the five study profiles. See [interpretation](../../research/allan/docs/horizon.md#when-a-bias-walk-becomes-important). |
| `bmi085_intercepts.csv`, `bmi085_replay.csv` | Six Oxford guide coefficients and two reconstructions against the same recorded paths. See [reading the Oxford guides](../../research/allan/docs/stress.md#reading-the-oxford-guides). |
| `pulse_short.csv` | Extra Pulse samples with coordinates, source keys, axis, time, printed units and SI values. See [visibility](../../research/allan/data/pulse_columns.json) for rejected columns. |
| `simulation_inputs.csv` | Published simulation settings and cited choices. Original footnotes distinguish borrowed values. |
| `thermal_markers.csv` | Original marker pixels, scales and exclusions by grade. Keep unlabelled HG1700AG90 readings separate. |
| `independent_checks.csv`, `independent_readings.csv` | Repeated units and observations kept separate from the principal figures |
| `forecast.csv`, `forecast_both.csv`, `forecast_shared.csv`, `forecast_shared_both.csv`, `sensitivity/` | Held-out time predictions, separate versus shared slow amplitudes, sensitivity and simulation reproducibility |
| `transfer.csv`, `transfer_summary.csv` | Every later-point prediction and per-panel aggregates |
| `adis16470_published.csv`, `adis16470_finite.csv` | Primary paper's coefficient means and their finite-band interpretation |

### Evidence needed for promotion

For each suffix and output configuration, record temperature, mounting,
filter settings, exact timing, reference truth and restarts. Measure the
post-calibration residual separately. Keep whole runs and units out of
training. Check the required axes, actual time intervals, and repeatability
under the intended conditions. For an Allan target, two adjacent windows
are the mathematical minimum. Use many more windows or independent records
for uncertainty estimates. For elapsed performance, score accumulated errors
against the reference over the actual interval between corrections. Establish
the application tolerance before fitting. Store the configuration and
source evidence with the result.
