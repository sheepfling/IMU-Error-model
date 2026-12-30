# Analog Devices precision MEMS study

The two families cover ten models and twenty orderable variants. Search
by base model to compare ranges. Select a suffix before creating an IMU.
A bare model with multiple ranges raises an ambiguity error in `find`.

```python
from imu_catalog import catalog

for family in catalog.manufacturer("ADI").families:
    print(family.name, len(family.devices))

for device in catalog.search(model="ADIS16507"):
    spec = device.published
    if spec is not None:
        print(device.name, device.hardware.gyroscope_range.default,
              spec.gyro_stability_deg_h, spec.arw_deg_sqrt_h)

chip = catalog.find(part_number="ADIS16507-1BMLZ")
print(chip.parameters["arw_z"], chip.list_profiles())
print(chip.sources())
```

## Ordering guide and comparison

The [catalog](../../packages/imu-catalog/src/imu_catalog/data/example_profiles/catalog.json)
records the datasheet behind each ordering number. Follow the specification
tables and ordering guide in that revision. Values below are typical
magnitudes. Slashes separate variants in suffix order. A pair in
parentheses gives X/Y together followed by Z.

| Model and revision | Suffix | Gyro ±°/s | Accel ±g, nominal | ARW °/√h | VRW m/s/√h |
|---|---|---|---|---|---|
| ADIS16470 C | AMLZ | 2000 | 40 | 0.34 | 0.037 |
| ADIS16475 D | -1/-2/-3 BMLZ | 125/500/2000 | 8 | 0.15/0.15/0.30 | 0.012 |
| ADIS16477 E | -1/-2/-3 BMLZ | 125/500/2000 | 40 | 0.15/0.15/0.30 | 0.037 |
| ADIS16500 A | AMLZ | 2000 | 40 | (0.29, 0.32) | (0.039, 0.033) |
| ADIS16501 B | -2BMLZ | 500 | 14 | (0.15, 0.20) | (0.039, 0.033) |
| ADIS16505 C | -1/-2/-3 BMLZ | 125/500/2000 | 8 | (0.13, 0.19)/(0.15, 0.20)/(0.29, 0.32) | (0.009, 0.012) |
| ADIS16507 A | -1/-2/-3 BMLZ | 125/500/2000 | 40 | (0.13, 0.19)/(0.15, 0.20)/(0.29, 0.32) | (0.039, 0.033) |
| ADIS16575 A | -2BMLZ | 450 | 8 | 0.20 | 0.0087 |
| ADIS16576 A | -2/-3 BMLZ | 450/2000 | 14 | 0.20/0.35 | 0.037 |
| ADIS16577 A | -2/-3 BMLZ | 450/2000 | 40 | 0.20/0.35 | 0.050 |

ADIS16500, ADIS16505 and ADIS16507 use the printed SI limits of 392,
78.4 and 392 m/s² respectively. The ADIS16575 uses the typical 8 g
value. The study selects 4000 samples/s for the connector modules
ADIS16575 through ADIS16577 and 2000 samples/s for the BGA devices.
These are simulation intervals at nominal conversion rates. Hardware
filter settings, decimation, latency and synchronization require separate
configuration. The simulation does not emulate SPI registers or packet timing.

## What the estimates mean

- The existing ADIS16470 moves from family `adis16470` to `adis1647x`.
  Its key, numerical settings and combined drift and noise model remain
  unchanged. Isolate noise before comparing it to white-only profiles.

- The other 19 nominal profiles model independent white noise. Divide VRW
  by 60 and ARW in radians by 60 to get continuous-time amplitudes.
  Different axes use a diagonal density covariance. The simulator divides
  this covariance by the sample interval. Compare `arw_x`, `arw_y` and
  `arw_z` for directional profiles and `arw` for a shared scalar.

- `band_density` substitutes the published 10–40 Hz densities directly
  for sensitivity analysis. Spectral conventions and filtering can change
  the result. ADIS16505 Rev. C page 4 has conflicting row assignments in
  available text extractions. All three variants omit this alternative
  pending verification of the gyro values.

- `device.published` stores X/Y/Z metrics as triples. Bias repeatability
  over temperature does not isolate power-cycle variance. Temperature
  errors are magnitudes over −40 to +85 °C (−10 to +75 °C for ADIS16470).
  They are unsuitable as per-degree slopes. A bias stability minimum alone
  cannot determine a drift time constant or flicker spectrum. The new
  profiles omit these processes, clipping, quantization and calibration
  errors. No production spread is inferred.

Run `python -m examples.studies.adis_study` from the checkout to simulate 8192
stationary intervals per new variant. The script reports the largest
relative discrepancy between simulated and expected white-noise Allan
deviation across six axes at cluster sizes 1, 4 and 16. This short test
checks scaling only. Comparing long-term stability requires measured
records at known temperatures, bandwidths and output rates.
