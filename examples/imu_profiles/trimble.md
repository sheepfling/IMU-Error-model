# Trimble Earthworks IMU sensitivity study

## Try the family

From the checkout with the development dependencies installed, run
`python -m scripts.ci catalog` and open a device in `artifacts/catalog.html`.
Expand **Simulation settings and qualification** below the plots.
The page runs offline. Choose **Draw device** for a precomputed estimate.
Adjust the sliders to export custom inputs for simulation in Python.
Plots use the selected saved profile.
Download the complete JSON and reload it with `load_profile_document(path)`.
The export records the realized values and source references.

```python
from numpy.random import default_rng
from imu_error_model import ImuModel
from imu_catalog import profile_families, profile_scenario, scenario_parameters

print(profile_families()["trimble_earthworks"])
print(scenario_parameters("trimble_earthworks")["gyro_bias"])
device = profile_scenario("trimble_gs520", preset="sample", seed=7,
                          values={"gyro_bias": 18.0})  # degrees/hour
model = ImuModel(device.config, rng=default_rng(42))
```

The first seed chooses device parameters once. The second controls startup
bias, time-varying bias and sample noise. Resetting the simulator keeps the
device parameters. Reuse the device seed across models for a paired comparison.
Use different seeds for independent units. Record the package revision, both
seeds and overrides. The browser cycles through Python device seeds 0 to 63.

`profile_families()` groups all packaged profiles by metadata. Calling
`list_example_profiles()` still returns the original hardware estimates.
Use `list_example_profiles("research")` for these three inactive candidates.
The shared family names a study group and implies no common chipset.
Families without documented envelopes support discovery only.

## What the sources establish

Reviewed 2026-12-24. The packaged YAML files link to the source pages.
The three device identities remain distinct.

| Device | Evidence | Simulation decision |
|---|---|---|
| [GS520](https://www.sitechnorcal.com/sites/default/files/2022-08/SpecSheet-GS520_Sensor.pdf) | [Cat 470-4959](https://parts.cat.com/en/catcorp/product/470-4959). GS520 sheet p. 1 gives ±20 g, ±250°/s, typical warm-up 240 s at 20°C and maximum 600 s at −40°C. [SITECH](https://sitech.dk/produkter/maskinstyring/trimble-maskinstyring-dozer) reports 100 Hz output. | Use 10 ms intervals and clip individual axes at 196.133 m/s² and 4.363323 rad/s. Internal bandwidth and sample rate are unknown. |
| [GS510](https://parts.cat.com/en/catcorp/product/552-6116) | Cat 552-6116 identifies the sensor. No independent inertial performance data established here. | All numerical values are GS520 proxies. Disable clipping. |
| [EC520](https://www.sitech-japan.com/stj/file/solutions/Spec_Sheet-EC520.pdf) | EC520 sheet p. 1 confirms an integrated six-axis IMU. SITECH describes GS520 integration. | Assume GS520 parameters and disable clipping. Controller timing, filtering and revision equivalence remain unverified. |

The [archived SITECH Germany listing](https://web.archive.org/web/20261225215938id_/https://shop.sitech.de/products/gyro-sensor-gs520)
reports 100 Hz output for GS520 part 95520-10. It does not establish the internal sample rate.

The [Cat declaration](https://web.archive.org/web/20261225215935id_/https://s7d2.scene7.com/is/content/Caterpillar/CM20210611-94f33-bd548)
lists 470-0175, 520-2824 and 554-8938 for EC520-W. The generic EC520 estimate remains
a proxy for this variant. See the [Cat listing](https://parts.cat.com/en/catcorp/product/554-8938). Verify serial-specific
Cat 320 applicability, installation position and firmware before assigning
a machine configuration. No MEMS part has been identified. Treat heating
as a research lead. Warm-up times alone do not determine heater setpoint,
time constant or drift. Zero thermal and alignment coefficients omit these effects.

## Scenario controls

The [catalog](../../packages/imu-catalog/src/imu_catalog/data/example_profiles/catalog.json)
stores typed display units, distributions and exploration bounds. Unit types supply the SI factors. The three presets use whole
columns. The sample option draws each row independently from a triangular
distribution with the nominal mode and the two endpoints. This deliberately
bounded sensitivity model has no measured probabilities or confidence levels.
A longer correlation time need not be worse at every averaging time.

| Override | Unit | Optimistic | Nominal | Pessimistic |
|---|---|---:|---:|---:|
| `accel_noise` | µg/√Hz | 50 | 150 | 500 |
| `gyro_noise` | °/s/√Hz | 0.003 | 0.01 | 0.03 |
| `accel_bias` | µg | 20 | 100 | 500 |
| `gyro_bias` | °/h | 5 | 20 | 100 |
| `accel_start` | mg | 1 | 10 | 30 |
| `gyro_start` | °/s | 0.02 | 0.1 | 0.5 |
| `scale` | ppm, both channels | 200 | 1000 | 5000 |
| `correlation` | s, both channels | 30 | 300 | 1000 |

Scale is a positive signed offset in this study. In-run bias is stationary
Gauss–Markov standard deviation. All profiles retain the assumed 0.001 radial
gain at full scale, including proxies where the range normalizes gain only.
The seeded preview reports startup dispersion separately. Its 60 s bias
change is the standard deviation of the difference of two stationary
Gauss–Markov values, `bias_std * sqrt(2 * (1 - exp(-60 / correlation)))`.
The +1 g error combines scale and radial gain before adding noise or bias.
ARW and VRW follow from noise density and are never sampled independently.

## Stationary simulation

Run `python -m examples.studies.trimble_characterization` for five 600 s runs with
60,000 samples each, level Z-up, 100 Hz, simulator seed 42, no thermal input.
Each row reports non-overlapping X-axis Allan deviation of decoded rates.
These are synthetic single-run results. The first column of numbers is the
predicted white sample deviation `N / sqrt(dt)`. The other columns include
the simulated bias process. A constant startup offset cancels in differences.

| Scenario and units | White σ | 0.01 s | 1 s | 10 s |
|---|---:|---:|---:|---:|
| Optimistic acceleration, m/s² | 0.0049033 | 0.0048963 | 0.0005202 | 0.0002150 |
| Nominal acceleration, m/s² | 0.0147100 | 0.0146889 | 0.0015601 | 0.0005744 |
| Pessimistic acceleration, m/s² | 0.0490333 | 0.0489629 | 0.0052005 | 0.0018707 |
| Optimistic gyro, rad/s | 0.00052360 | 0.00052239 | 0.00005411 | 0.00001820 |
| Nominal gyro, rad/s | 0.00174533 | 0.00174129 | 0.00018006 | 0.00004997 |
| Pessimistic gyro, rad/s | 0.00523599 | 0.00522387 | 0.00054016 | 0.00014891 |

The nominal rows are identical for all three devices with paired draws and
no saturation. The other rows use GS520. This experiment cannot distinguish
hardware or establish long-time behavior for 300–1000 s correlation times.

## Resolution and experimental checks

The [SITECH Japan copy](https://www.sitech-japan.com/stj/file/solutions/SpecSheet-GS520.pdf)
and [dated archive](https://web.archive.org/web/20251007111654id_/https://www.sitech-japan.com/stj/file/solutions/SpecSheet-GS520.pdf)
match the Northern California specification sheet byte for byte.
[SITECH France, page 4](https://sitech-france.fr/wp-content/uploads/sites/2/2024/04/Catalogue-SITECH-France-2024.pdf#page=4)
reports 100 Hz for all three rotation axes and three accelerometers.
Its [partial archive](https://web.archive.org/web/20260718144051id_/https://sitech-france.fr/wp-content/uploads/sites/2/2024/04/Catalogue-SITECH-France-2024.pdf)
ends at 5 MiB. This supports the GS520 configured output rate only.
Internal sampling, filter response and latency remain unknown.

The GS520 sheet prints `2922 micro-g/sec^2` and 0.23°/s. The first unit is
ambiguous. If these mean steps of 2.922 mg and 0.23°/s, the rate steps would
be 0.0286550 m/s² and 0.00401426 rad/s. Independent uniform rounding would
give RMS `q / sqrt(12)` and equivalent density `q / sqrt(12 * 100)`, or
84.35 µg/√Hz and 0.00664 °/s/√Hz. Filtering or a stationary input can
invalidate this assumption. Quantization is disabled. Avoid adding that
equivalent noise on top of explicit rounding. The 2²⁰ output multipliers
encode increments and say nothing about the CAN format.

For physical characterization record raw CAN frames, timestamps, device
identity, orientation, firmware and temperature alongside decoded units.
Separate warm-up and steady-state intervals. Check message scaling, missing
frames, repeated codes and timing over ten minutes. Use repeated independent
cold starts for turn-on dispersion. Compare hour-long stationary records
for short-time noise, then day-long or longer records for Allan curves and
correlation fits. Measure scale and nonlinearity with known signed inputs
across multiple amplitudes. Reserve independent trials for validation.
