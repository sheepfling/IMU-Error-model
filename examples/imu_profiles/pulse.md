# SBG Systems Pulse comparison

Use `catalog.manufacturer("SBG").family("sbg_pulse")` to browse all five
configurations. The family replaces the former `pulse40` grouping.
The original key `sbg_pulse_40` and alias `Pulse-40` still select V1.
Use `Pulse-40 OEM` or `Pulse-40 V2` for revision 2. The enclosed
Pulse-80 and Pulse-80 OEM have separate identities.

```python
from imu_catalog import catalog

for device in catalog.search(family="sbg_pulse"):
    spec = device.published
    if spec and spec.source and spec.package:
        print(device.name, spec.gyro_stability_deg_h, spec.gyro_repeatability_deg_h)
        print(spec.source.url, spec.source.revision, spec.package.source.revision)
        print(spec.package.mass_g, spec.package.volume_cm3)
    # Use the isolated walk on V1 when comparing short-term noise.
    label = "random_walk" if "random_walk" in device.profiles else "nominal"
    print(device.describe(label)["arw"].default)
```

## Selected typical values

Walk units are °/√h and m/s/√h. Gyro drift figures use °/h and
accelerometer drift figures use µg. Each bandwidth pair is gyro then
accelerometer in Hz at −3 dB. Each slash separates the two sensors.

| Configuration | Gyro range ±°/s | Walk | In-run instability | Long-term repeatability | Bandwidth |
|---|---|---|---|---|---|
| Pulse-20 | 1000 | 0.18 / 0.03 | 7 / 14 | 750 / 1500 | 125 / 203 |
| Pulse-40 V1 | 490 | 0.08 / 0.02 | 0.8 / 6 | 250 / unresolved | 250 / 250 |
| Pulse-40 V2 | 499 | 0.08 / 0.02 | 0.5 / 6 | 150 / 1250 | 250 / 250 |
| Pulse-80 OEM | 400 | 0.010 / 0.02 | 0.1 / 6 | 20 / 1250 | 100 / 100 |
| Pulse-80 Box | 400 | 0.010 / 0.02 | 0.1 / 6 | 20 / 1250 | 100 / 100 |

All five use ±40 g and a 2000 Hz output configuration. The internal
sampling rates and the bandwidths have different meanings. The simulator
uses the configured output interval without modeling device filters.
Additional Pulse-40 ranges in `gyro_ranges_deg_s` are published options.
The packaged profiles select the first range only.

The four new inactive profiles derive independent white noise from
constant-temperature Allan random walks. The V1 baseline takes scale magnitudes
of 300 ppm (acceleration) and 1000 ppm (gyro) from the
[legacy performance specifications](https://support.sbg-systems.com/sc/imu/latest/legacy-pulse-40-v1/performance-specifications).
Both channels use 25 ppm full-scale nonlinearity from that revision
instead of 50 ppm from the 2022 leaflet. The figures describe one year
of accelerated aging, with acceleration specified over ±1 g. Using
positive fixed coefficients and a radial curve across the entire
range is an assumption. The thermal and bias dynamics remain estimates.
Use its inactive `random_walk` estimate for a like-for-like comparison.
The optional `band_density` estimate substitutes spectral densities
directly after unit conversion. Pulse-20 lacks a complete published
density pair in the selected table. No magnetic output is simulated.

Instability comes from constant-temperature Allan analysis. Repeatability
uses accelerated aging over a year. Neither supplies the startup variance
or a correlation time. For example, the V2 gyro values are 0.5 and 150 °/h.
The isolated estimates omit both processes. Inspect `gyro_stability_deg_h`
and `gyro_repeatability_deg_h` separately. The corresponding accelerometer
fields are `accel_stability_ug` and `accel_repeatability_ug`.

## Evidence and discrepancies

The [catalog records](../../packages/imu-catalog/src/imu_catalog/data/example_profiles/catalog.json)
attach a performance source to the inertial fields and a separate sheet
source to the physical package. Each includes the URL, review date and
edition or latest applicable revision history entry. Support links can
change. The history dates identify documentation updates, without
claiming each row changed that day. Reviewed 2026-12-24.

- Pulse-20 uses the August 2026 support documentation. Preliminary
  MK072EN v1.1 lists VRW 0.02 and bandwidths 133 / 390 Hz. The support
  table and sheet agree on ARW 0.18. Internal sampling is 10 / 4 kHz.

- Pulse-40 V1 uses the March 2026 firmware 3.x bandwidth update.
  The older 12 g leaflet lists 480 Hz and its URL can redirect to V2.
  Its exact revision is unknown. The support table lists multiple
  accelerometer repeatability figures with a variant caveat. Leave the
  comparison field unset. The historical 1375 µg startup assumption
  stays confined to the original simulation.

- Pulse-40 V2 uses the performance page and MK012EN v2.1 for ARW 0.08.
  The current Pulse-40 OEM product comparison agrees. The previous
  note about 0.18 could not be reproduced. Pulse-20 specifies 0.18.
  V2 debuted on 16 June 2026. The August sheet predates the 5 October
  performance update. The revision history removes preliminary status
  while the table retains it. The December figure attachment timestamps
  do not establish test dates. No revision-specific change in angular
  random walk has been verified. The published XYZ mean traces differ
  despite a shared typical specification.

- Both Pulse-80 support tables and MK062EN v2.1 agree on 0.010 ARW and
  100 Hz on both channels. The series overview reports 0.012 ARW.
  The 150 g OEM and 260 g enclosure have different electrical interfaces.
  Power figures are upper bounds. Volume uses the bounding box and
  excludes installation clearance.

## Check simulated white noise

Run `python -m examples.studies.pulse_study` from the checkout. Each row reports
the largest relative difference from the expected white-noise Allan
deviation across six axes and cluster sizes 1, 4 and 16. The study uses
8192 stationary intervals per configuration and the V1 isolated walk.
This checks the simulator's short-term scaling. Assessing drift and
repeatability requires longer hardware records and repeated starts.
