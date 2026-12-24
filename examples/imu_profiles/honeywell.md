# Honeywell MEMS grades and test conditions

The [catalog](../../src/imu_error_model/data/example_profiles/catalog.json)
includes 21 inactive research profiles across four MEMS families.
The existing ring laser profiles retain their original settings.
Search by base model, then select the marketing designation or a
documented ordering number. Use the printed document identifiers below
when a brochure filename disagrees with its footer.

```python
from imu_error_model import catalog

print([d.name for d in catalog.search(model="HG4930")])
device = catalog.find(part_number="68901120-CA50")
for name, estimate in device.estimates.items():
    spec = estimate.published
    if spec and spec.original and spec.source:
        row = spec.original
        print(name, row.condition, row.temperature_bounds_c, row.bias_statistic)
        print(row.vrw, row.vrw_unit, spec.vrw_m_s_sqrt_h)
        print(spec.source.revision, spec.source.url)

hot_study = device.resolve("full_temperature")
print(hot_study.config.gyroscope.white_noise_density)
```

The nominal row is also available as `device.published`. Each row
retains the source units in its field names or unit field. Normalized
triples are ordered X, Y, Z. A single published value is repeated across
the axes. Each estimate uses the original table's measurement conditions.

## Selecting a table

| Family and printed edition | Nominal | Alternative | Simulation rate |
|---|---|---|---|
| HG1120, N61-1524-000-005, October 2019 | Stable room | `full_temperature`, −40 to 85 °C | 100 Hz |
| HG1125, N61-2427-000-001, March 2021 | Full temperature, −40 to 71 °C | None | 100 Hz |
| HG1930, N61-1637-001-002, December 2018 | Typical full operating range, configuration dependent | `standard` table | 100 Hz |
| HG4930, N61-3380-000-000, December 2025 | Factory fresh | `ten_year` full life | 100 or 400 Hz |
| HG4930 S-Class, N61-2067-000-012, October 2019 | Full temperature, −54 to 85 °C | None | 3600 Hz |

These are discrete comparisons. A full-temperature row describes the
specified range and does not represent an endpoint, thermal slope or
probability distribution. A ten-year value gives no aging trajectory.

### HG1120 and HG1125

AA50, BA50 and CA50 use the 100 Hz incremental output selection for
HG1120. CA50 gyro instability increases from 10 to 38 °/h between the
two tables. Its ARW doubles from 0.30 to 0.60 °/√h. The accelerometer
VRW increases from 0.04 to 0.06 m/s/√h.

HG1125 AA01, BA01 and CA01 report VRW of 0.30, 0.24 and 0.18 ft/s/√h.
Multiplying by 0.3048 gives 0.09144, 0.073152 and 0.054864 m/s/√h.
The gyro range uses the configurable maximum of 4000 °/s. The 100 Hz
guidance output is distinct from the 600 Hz control stream. The brochure
gives a 145 Hz phase point at −90° with a 260 Hz option. Leave the
−3 dB bandwidth unset. The HG1125 mass is an upper bound. Its package
dimensions describe a bounding box around a cylindrical body.
HG1126 has different acceleration range options and is outside this study.

### HG1930

Use the grade table for AA50, BA50 and CA50. The ungraded product page
reports 0.025 °/h and 0.05 mg for gyro instability and accelerometer
repeatability. CA50 in the selected full-range table has 0.25 °/h and
0.5 mg. Its VRW limit is 0.10 ft/s/√h, or 0.03048 m/s/√h.
Both walk columns have maximum labels even in the typical table.
The standard table separates roll from pitch and yaw on BA50 and CA50.
The simulation assigns roll to X. The brochure supplies configuration
maxima for individual axes. A scalar clipping range remains unset.

### HG4930

The ordering table maps AA51, AB50, AN01 and AN04 to A grade, BA51 to B,
and CA51, CB50, CN01 and CN04 to C. The performance rows are shared
within grade. The AN04 and CN04 entries use 400 Hz. The other entries
use 100 Hz, selecting the slower output when both are listed.
The sheet lists 180 Hz at −3 dB and 70 Hz at −90°. Its power bound is
3 W. The older edition N61-1523-000-011 specified less than 2 W.

The S-Class AS36, BS36 and CS36 have gyro and accelerometer −3 dB
bandwidths of 470 and 225 Hz. All twelve HG4930 entries use the stated
400 °/s operating range. The full-performance range is narrower.
Honeywell also notes gyro stability above 0.5 °/h over one month.
Short-term stability values do not bound monthly drift.

For the nine 2025 entries, `spec.original.calibration` contains scale,
linearity, misalignment and vibration rectification results. The vibration
numbers have units of °/h and mg. Applying them as coefficients per
squared acceleration would change their meaning.

## Simulation limits

The profiles apply independent white noise derived from ARW and VRW.
They omit bias dynamics, filtering, clipping, thermal effects, deterministic
errors and magnetometer outputs. Bias repeatability and instability remain
separate 1σ comparisons. No correlation time is inferred.

Run `python -m examples.honeywell_study` from the checkout. Each line
reports the largest relative white-noise Allan deviation error across
six axes and cluster sizes 1, 4 and 16 from 8192 stationary intervals.
Paired conditions reuse the same seed. The test checks conversion and
simulation scaling. It cannot establish physical performance or lifetime.
