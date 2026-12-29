# Example IMU profiles

These packaged resources are illustrative, best-effort estimates for representative
hardware and biological reference systems. They are documentation and example
inputs only: they are not package defaults, vendor configurations,
certification results, procurement specifications, or safety models.

The profiles are shipped inside the wheel under
`imu_catalog.data.example_profiles`, so installed users can access the same
versioned resources without assuming a repository checkout or filesystem layout.

The [review by time scale](scale-review.md) separates published specifications,
converted inputs, study fits, estimates and borrowed values. A `baseline`
tag identifies a project simulation setting. The source may describe a
different bandwidth, temperature, grade or calibration. No built-in profile
has a verified duration for accumulated hardware error.

## Convert a datasheet estimate

This example assumes a ±16 g accelerometer, 500 ppm gain error, 0.1%
radial gain error at full scale and a gyro angle random walk of 0.3°/√h.
Treat these as modeling choices. A vendor's maximum error or best-fit-line
deviation alone cannot identify a signed response curve or a one-sigma bias.

```python
from math import radians
import numpy as np
from imu_error_model import AxisConfig, ImuConfig, ImuModel

g = 9.80665
config = ImuConfig(
    accelerometer=AxisConfig(
        measurement_range=16 * g,
        scale_factor=500e-6,
        nonlinear_factor=0.1 / 100,
    ),
    gyroscope=AxisConfig(
        measurement_range=radians(2000),
        white_noise_density=radians(0.3) / 60,
    ),
)
model = ImuModel(config, rng=np.random.default_rng(42))
model.measure(0, np.zeros(3), np.eye(3))
sample = model.measure(0.01, np.array([0, 0, g * 0.01]), np.eye(3)).to_si(config)
expected = g * (1 + 500e-6) * (1 + 0.001 / 16**2)
np.testing.assert_allclose(sample.acceleration[2], expected)
```

### Check the units before tuning

Use m/s² for accelerometer rates and rad/s for gyro rates. Convert degrees
to radians before squaring a standard deviation to obtain a variance.

| Input | Model convention |
|---|---|
| Range and quantization | Positive one-sided rate limit and rate per step. Clipping precedes rounding. |
| Scale and nonlinearity | Fractional gains. A single-axis half-range input sees one quarter of the nonlinear gain. |
| White noise | Rate per √Hz with sample standard deviation `N / sqrt(dt)`. For random walk quoted per √hour, divide by 60 after converting the numerator to SI. |
| Noise covariance | Rate²·s matrix replacing the independent density. Sample covariance is `C / dt`. |
| Independent walk | `bias_random_walk_density` in rate units per √s. Can run alongside a stationary bias. Leave zero if using the legacy `bias_std` without a correlation time. |
| Turn-on bias | Rate standard deviation drawn at reset. |
| In-run bias | With correlation time in seconds, `bias_std` is stationary rate deviation. Without it, use a random-walk drive in rate per √s. |
| Flicker | Target Allan deviation in rate units near the geometric center of the configured time band in seconds. |
| Misalignment | Rotation-vector deviation in radians or covariance in radians². |
| Thermal coefficients | Bias in rate/°C, fractional gain and noise slopes per °C relative to the reference temperature. |
| Output scaling | Encoding multiplies increments by both channel and global factors. Decode once before comparison. |

If a noise plot changes with frequency, compare Allan deviation at equal
averaging times in seconds. Check the vendor's bandwidth and spectral
density convention before equating a quoted noise floor with the model's
random-walk coefficient.

## Profile structure

Hardware profiles use the canonical `ProfileDocument` shape. Each profile has
validated `metadata` containing:

- `family`, `vendor`, `grade`, and `revision`
- profile-level `source_date`
- searchable `tags` and an `active` flag
- one or more `sources`

Each source records its public URL and review date. Use a full UTC timestamp
for a dated capture. A wildcard opens the archive index.

```yaml
sources:
  - url: "https://www.analog.com/media/en/technical-documentation/data-sheets/adis16470.pdf"
    date: "2026-02-23"
    role: datasheet
    archive_urls:
      - "https://web.archive.org/web/20250917104040/https://www.analog.com/media/en/technical-documentation/data-sheets/adis16470.pdf"
      - "https://web.archive.org/web/*/https://www.analog.com/media/en/technical-documentation/data-sheets/adis16470.pdf"
```

The default role is `reference`. Reserve `datasheet`, `specification` and
`part_listing` for evidence about the device itself. A proxy keeps its
borrowed sheet as a reference. See the [catalog review workflow](../../docs/catalog.md#review-hardware-sources).

## Loading a profile

Use the packaged-profile helpers when you want one of the bundled examples:

```python
from imu_error_model import ImuModel
from imu_catalog import list_example_profile_categories, list_example_profiles, load_example_profile

print(list_example_profile_categories())
print(list_example_profiles(None))  # category/profile.yaml paths
profile = load_example_profile("hg9900")
model = ImuModel(profile.config)
```

`load_example_profile()` accepts an exact packaged path, a filename, or an
unambiguous short name with or without its extension. If two categories contain
the same short name, it raises an ambiguity error; pass `category=` to select
one deliberately. It returns the validated `LoadedProfile`, including the model
name, sample period, typed metadata, and logical package-resource source
identifier. Use `load_profile()` or `load_profile_document()` for user-supplied
filesystem paths.

`list_example_profile_categories()` lists available categories. The default
`list_example_profiles()` call lists hardware estimates; passing a category lists
that category, while `list_example_profiles(None)` returns fully qualified names
for every packaged profile. Every name returned by the all-category form can be
passed directly to `load_example_profile()`.

For a deterministic zero-error baseline, use:

```python
from imu_error_model import ImuModel
from imu_catalog import load_noiseless_profile

model = ImuModel(load_noiseless_profile().config)
```

The noiseless profile is kept in the separate `baselines` category and is not
included in the hardware-estimate listing.

Included examples cover Honeywell HG1700/HG5700/HG9900 variants, ADIS16470,
ICM-42688-P, SBG Pulse-40, and the Apple iPhone family. Its [five profiles](../../docs/catalog.md#apple-iphone-family)
model experimental output from the iPhone 4, XR and 13 Pro. The human vestibular
approximation remains a separate comparison reference.

Before using an estimate, verify its units, parameter interpretation, source
revision, and whether each value is measured data or a modeling assumption.

The repository-level analysis commands are documented in the root
[`README.md`](../../README.md). In particular:

```bash
python3 scripts/ci.py allan
python3 examples/dead_reckoning.py --duration 10
```
