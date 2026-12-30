# LiDAR assembly and IMU evidence

The [catalog guide](../../docs/catalog.md#integrated-perception-sensors) lists
the runnable profiles. The [register](data/register.json) covers 21 products
and hardware revisions, five separate components and two firmware contexts.
It preserves 302 records, including 84 with actionable identity or hardware
qualifications. Join each row to its source by `source_id` for the revision,
URL, digest and replay status. The [coverage matrix](data/parameter_coverage.csv)
keeps missing values explicit. For candidate identities, read the qualification
on the original row before using an apparent match.

## Reproduce the checks

Keep both original ZIP files outside the repository. Run from the catalog
worktree with development dependencies installed.

```sh
python -m research.lidar.verify ~/Downloads/lidar_imu_research.zip ~/Downloads/lidar_imu_provenance_pdfs.zip
python -m pytest -q tests/test_lidar.py
python examples/catalog_explorer.py --plots
```

The verifier reads the archives in place. It checks both manifests and all
27 source files against their recorded lengths and SHA-256 values, including
23 PDFs, two figures and two text sources. It reconstructs the evidence
rows and compares them with the input, then checks the nine white-noise
candidates and both experimental fits. The ten verified archive matches
come from the supplied manifest. The verifier performs no network replay.
The L515 capture uses the non-www host. The register retains the original
www link and the packaged profile uses the captured address.

## Interpretation

- The assembly baselines use component densities as proxies. Filter response,
  spectral normalization and installed ranges can differ. Bosch X/Y and Z
  densities are separate. Squaring the SI amplitudes gives diagonal density
  covariance. Independence is a simulation choice.

- Avia and MID-360 use M3DGR calibration revision
  `5fc892c84defef42feb2418f7d38897bef40f490` for their experimental profiles.
  Each axis has its own white density N and independent diffusion K. The
  Allan deviation prediction is `sqrt(N²/τ + K²τ/3)`. All 1,452 supplied
  [analytical points](data/analytic_allan_curves.csv) are checked against the
  resolved configurations. The 78.1 s and 44.1 s gyro minima use the reported
  mean coefficients. Individual axis minima differ.

- The Xsens MTi-630 baseline uses the February 2025 datasheet. The
  [789 digitized readings](data/xsens_measured_figure_digitized.csv) retain the
  source pixel locations, units and axes. The observed curves and the model
  prediction are plotted separately. In-run stability cannot determine a
  diffusion coefficient or a correlation time. The [recording links](data/dataset_leads.json)
  describe the unavailable stationary bags. No raw time series was reprocessed.

- The 19 configurations each passed 16,384 stationary samples per run at
  their configured rates. Maximum short-term relative error against the
  simulator prediction was 4.22444% across the six axes and cluster sizes
  of 1, 4 and 16 samples. These checks establish numerical consistency only.

## BMI088 board study

[Huang et al.](../../examples/imu_profiles/scale-review.md#independent-measurements) recorded a static
five-IMU board at 100 Hz for 12 h. Figure 9 and Table III on p. 2701
(PDF page 9) describe a single unit. The [retrieval register](../evidence/data/retrieval.json)
links the PDF and its dated archive. Keep the bytes outside Git.

The [figure record](../allan/data/bmi088.json) preserves the log axes,
291 vector vertices and original squared units. Take the square root
once for Allan deviation. The [cell register](../../packages/imu-catalog/src/imu_catalog/qualification/source_cells.json)
retains the 12 Table III values, including trailing zeros, exponents and
PDF coordinates. The [outline reader](../allan/capture/component_studies.py)
checks the table against the same edition. These are the study authors'
wavelet estimates, separate from our own fit to the figure.

For `huang_experimental`, let Δt = 0.01 s. The authors' measurement noise
variance R and bias-step variance Q are discrete. Set N = √(R Δt) and
K = √(Q / Δt). Multiply both gyro amplitudes by π/180 to work in radians.
This reproduces R = N²/Δt and Q = K²Δt on the study grid. Without an
identified cross-axis covariance, the configuration assumes independent
axes. The continuous prediction uses σ²(τ) = N²/τ + K²τ/3. It reaches
its minimum at τ = √3 N/K. For the sampled walk at m native intervals
the second term becomes Q (2m² + 1)/(6m).

| Gyro X averaging time | Figure 9 (°/s) | Chip control (°/s) | Board model (°/s) | Whole windows in 12 h |
| --- | ---: | ---: | ---: | ---: |
| 3,528 s | 0.001134 | 0.000236 | 0.001185 | 12 |
| 20,970 s | 0.005149 | 0.0000967 | 0.002879 | 2 |

The gyro X minimum is at 314 s in the model. The lowest reading is near
799 s. At the last point the reading is 1.79 times the board prediction
and 53.26 times the specification-only control. Only two complete averaging
windows fit there. Overlapping differences share samples. The tail cannot
establish the strength of a continuing drift.

Run `python -m research.characterization` to reproduce the comparisons in
`artifacts/research/characterization/`. In `bmi088.csv` each axis retains
its own averaging times. In `bmi088_residuals.csv` the two Table III
coefficients stay fixed. The added terms are estimated only where at
least ten complete windows fit. Repeating with 100 windows tests whether
the extra terms describe later readings. Table III already used this
record, so this test cannot establish independent accuracy.

How much of the gap could come from the length of the recording?
`bmi088_records.csv` compares 4,096 simulated 12 h recordings per sensor
with the observed deviations relative to their model predictions. Each
simulation preserves the bias state across 1.28 s blocks. The table gives
both the printed averaging time and its nearest multiple of 1.28 s.
The authors did not report the spacing between adjacent estimates, so
the two calculations use the same paths with different strides.

At the final gyro X point, 309 simulations with disjoint windows and
310 with a one-block stride reached the observed ratio of 1.79 or higher.
At 441 s on gyro Y, none reached the observed ratio of 3.16 with either
stride. The earlier mismatch warrants more attention than the isolated
endpoint. These are pointwise comparisons under fixed coefficients.
They omit parameter uncertainty and reuse the source for calibration.

The largest gyro Y discrepancy is a factor of 3.16 near 441 s. Adding
both finite-band flicker and stationary drift reduces it to a peak factor
of 1.40 over the full trace. Eight grid times from 0.01 to 0.56 s yield
nearly equal training errors. A later reading exceeds the tolerance after
the digitization allowance, and the added terms leave the gyro X endpoint
discrepancy nearly unchanged. Keep them as diagnostics. The separate
accelerometer X experiment also disagrees. Neither the registered board
model nor these sensitivity fits qualify another installation or a run
duration.

## Component measurements and installed hardware

The [scale review](../../examples/imu_profiles/scale-review.md) compares published BMI088
and ICM-20948 board tests with the standalone component profiles. The
studies use different carrier boards and rates. No board trace qualifies
a Livox or Ouster assembly. The later checks of TDK ICM-40609-D Rev. 1.2 and IAM-20680HT Rev. 1.0
use [archived PDFs](../README.md#source-and-decision-tables). The selected IAM density
uses Rev. 1.1, pp. 9–10 in the same register.
The figures agree in both revisions. The accelerometer table labels its
row as power spectral density but prints µg/√Hz. We use the printed units.
The original ZIP lacks both PDFs. Its register and coefficients are unchanged.

The [separate stress tests](../allan/docs/stress.md#transfers) use relative
shapes only. L515 uses BMI085, Horizon uses BMI088 and both Ouster
Rev 7.1 proxies use an explicitly different MEMS chip for their slow
shape. Rev C/D keep their previous comparison. No tested assembly or
new firmware support follows from a chip study.

## Evidence without runnable profiles

Ouster OS0, OS1 and OS2 Rev8 have no established component match here.
Keep the firmware 3.2 and 4.0 mode tables separate. RoboSense Airy uses
the corrected Rev1.3 document. The Fairy download remains a rejected
source. Hesai JT16 packet scaling does not establish a configured range,
and QT128 Q03 has its IMU flag off. Unitree L1 PM, L1 RM and L2 output
250, 250 and 500 Hz respectively despite their 1 kHz internal rate.
DJI Zenmuse L2 has documented ranges and timing. Leica BLK2GO and Trimble
MX9 have integrated inertial systems. The supplied evidence does not
establish usable raw noise densities for these twelve products.

## Xsens MTi-630 consistency check

The [archived MTi 600-series datasheet](../README.md#source-and-decision-tables)
(MT1603P, Rev. 2020.B, p. 13, Tables 6–7) agrees with the February 2025
MTi-630 leaflet on gyro and accelerometer noise densities (0.007 °/s/√Hz
and 60 µg/√Hz), bias stability (8 °/h and 10 µg X/Y, 15 µg Z) and
bandwidths (520 and 500 Hz). The cover says June 2020, while the revision
history on p. 2 dates 2020.B to September. Footnote 4 allows component
changes. The [table crop](../allan/data/clips.json) corroborates these values
without identifying the tested unit's revision or replacing the measured
Allan plots.

The independent IILABS plots label the ordinate as Allan deviation in
degrees per second and metres per second squared. The common digitized
XYZ span is 0.1030–965.90 s for gyro and 0.1092–961.61 s for acceleration.
These limits describe the available points. Even a three-hour recording
cannot supply two adjacent two-hour windows.

For each point divide the plotted deviation by the configured white
density divided by the square root of averaging time. The table gives
medians across sampled points in each band, with axes ordered X, Y, Z.

| Channel | 1–10 s | 100–1,000 s |
| --- | --- | --- |
| Gyroscope | 1.04, 0.99, 0.94 | 5.43, 6.30, 10.61 |
| Accelerometer | 3.29, 0.86, 1.05 | 3.64, 2.01, 4.62 |

A single change to the density would rescale both bands equally. It
cannot reproduce the gyro divergence. Acceleration X also differs at
short times. The digitizations alone cannot isolate filtering, mounting,
temperature or sensor differences.

### The aggregate fit and the axis readings

The [original image coordinates](data/xsens_guides.json) keep the gray fit
separate from all six colored traces. See [all comparisons](../README.md#diagnostic-reports)
for the 789 original digitizations. Their tick mappings reproduce the
supplied times and levels to within 10⁻¹² relative error. Joining the
gray pixels in log coordinates at those same times gives the following
ratios at the largest absolute log discrepancy. A ratio below one means
the gray line is lower than the observed axis.

| Fit divided by observed axis | X | Y | Z |
| --- | ---: | ---: | ---: |
| Angular rate | 3.18 at 820 s | 3.21 at 971 s | 0.440 at 56 s |
| Acceleration | 0.373 at 0.69 s | 4.53 at 962 s | 1.77 at 6.86 s |

The drawing labels a single fitted model in each panel. To check its
shape, fit N²/τ + C² + K²τ/3 by minimizing relative squared variance
residuals on alternate gray pixel centers. On the unused centers the
largest absolute log₁₀ deviation errors are 0.0069 decades or less.
All 928 gyro and 937 acceleration centers together give these coefficients.

| Channel | N | C | K |
| --- | ---: | ---: | ---: |
| Angular rate | 0.007880 (°/s)/√Hz | 0.001321 °/s | 0.000275 (°/s)/√s |
| Acceleration | 0.001051 (m/s²)/√Hz | 0.00005083 m/s² | 0.00001178 (m/s²)/√s |

The visible white and rate-walk guide coefficients averaged across
separable strokes agree with N and K within 0.2%. The white gyro guides
overlap. The plot supplies no axis IDs for these guides. C describes a
level in the drawing and identifies no time constant or flicker bank.
Neither the reconstruction nor the overlay has been applied to a device.

The X gyro drop between about 0.2 and 0.5 seconds is close to the
[shape threshold](../allan/docs/stress.md#can-changing-the-bias-fit-fix-the-curve).
The original binned coordinates give a lower error bound of 0.159
decades. Allowing the entire visible colored stroke at each of 756
columns gives 0.160. Allow an additional two pixels in both directions
and these bounds fall to 0.145 and 0.147. Treat this flag as sensitive
to reading precision. Even the most favorable of these checks supplies
no affirmative evidence for a fitted hardware profile.

Run `python -m research.lidar.xsens_curves` to replay the calculation.
Adding `--images artifacts/source-images` re-extracts the coordinates
from the original hash-named PNGs.

### Per-axis alternatives

Run `python -m research.lidar.xsens` to regenerate the
[axis screening results](reviewed/xsens_screen.csv). Each fit fixes the
catalog white term W. The existing positive log-residual solver tests
finite-band flicker F (16 components, assumed 1–10,000 s), stationary
Gauss–Markov G, random walk R and the pairs FR and GR independently on
each axis. F and G amplitudes use the row unit, R uses that unit per
square root second and the G correlation time is in seconds. A grid
edge flags a time constant at the search boundary.

Using the earliest 75% of points for fitting, the RMS error in log₁₀
deviation on the remaining points falls from 0.749/0.803/1.110 to
0.040/0.119/0.126 decades for gyro XYZ with F. On acceleration Z, FR
reduces 0.741 to 0.080, while on X it barely changes 0.588 to 0.578.
Training on 65% or 85% changes which terms perform best. For example,
gyro Z favors G at 65% and GR at 85%. These are correlated samples
from the same figures. Digitization uncertainty and the effective number
of independent observations remain unresolved. The fixed-white screen
does not qualify a fitted profile.

A [separate comparison](../allan/docs/stress.md#individual-figures) permits a
different white input on each axis. The gyro and accelerometer X errors
still exceed 0.15 decades at some points. The extrapolation is runnable
only as an explicit sensitivity exercise. Both source plots now have
byte-identical [archived copies](../README.md#source-and-decision-tables).

The Livox M3DGR coefficient tables provide no corresponding empirical
time grid. The 1,452 analytical checks verify coefficient interpretation.
The separate IILABS recording cannot establish M3DGR fit coverage.

### Acceleration X sensitivity

The MTi-630 stress case retains white noise alone on accelerometer X.
A different fit can reproduce the late rise on this axis by reducing
the effective white input as it adds bias walk. The [diagnostic](xsens_sensitivity.py)
uses the 143 retained IILABS readings. For each candidate maximum
log deviation error, transform the allowed intervals by squaring and
multiplying by τ. Test whether a line with intercept N² and slope K²
against τ²/3 intersects all intervals. Both coefficients must be
nonnegative. Bisect to find the smallest feasible maximum error.

The complete trace yields N ≈ 0.002152 (m/s²)/√Hz and K ≈ 2.980 × 10⁻⁶
(m/s²)/√s, with peak error 0.1163 decades. Alternating points give a
held-out RMS of 0.0730 decades. Fitting only the first 65%, 75% or 85%
selects zero bias walk each time. The final observations control whether
the model grows at long averaging times. This test cannot establish the
physical cause or validate extrapolation beyond the drawing.

The [research archive](../README.md#reviewed-evidence-bundle) includes
`sensitivity/xsens-accel-x.json` with the source hash, readings, training
indices and results. Its companion `xsens-accel-x-profile.json` is an
inactive ProfileDocument for replay. It changes only the X acceleration
white covariance and bias walk in the existing stress configuration.
Reproduce both in Python with `research.lidar.xsens_sensitivity.diagnostic()`.

Under the native-grid additive calculation, the two-hour velocity-error
standard deviation changes from 0.216 to 1.067 m/s. At 24 hours it changes
from 0.749 to 43.69 m/s. These are conditional projections. Neither
represents a measured limit. Keep this experiment separate from published
profiles pending an independent time series with known output filtering.
