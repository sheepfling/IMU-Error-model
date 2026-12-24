# Discover and compare IMU estimates

Install the checkout with `python -m pip install -e .`. Catalog entries
are indexed when first used. Importing the package and measuring an IMU
require no catalog lookup.

```python
from numpy.random import default_rng
from imu_error_model import catalog

print(catalog.families())
print([d.name for d in catalog.search(vendor="Trimble", grade="industrial")])
device = catalog["trimble_gs520"]
print(device.list_profiles())
for name, p in device.parameters.items():
    print(name, p.default, p.unit, p.evidence, p.adjustable)

# Device parameters stay fixed while the measurement process evolves.
model = device.create("stochastic", seed=7, gyro_noise=0.015, rng=default_rng(42))
population = device.sample(count=100, seed=42)
print(population[0].metadata.revision)

chip = catalog["ADIS16470"]
for name, params in chip.compare_profiles().items():
    print(name, params["gyro_noise"].default, params["gyro_noise"].unit)
print(chip.sources("band_density"))
```

## Decide what to vary

| Question | API |
|---|---|
| Which devices can I use? | `list(catalog)` returns case-insensitive lookup keys. |
| Which models match? | `catalog.search(family="hg1700", active=True)` returns devices. Vendor uses substring matching. Grade and family match whole names. Tag matches an exact metadata tag. |
| What is this estimate based on? | `device.estimates["nominal"].description` and `device.sources()` show the rationale and profile-level sources. |
| Can I vary the device? | Check `device.supports_sampling` and `p.adjustable`. A fixed estimate can still generate stochastic measurements. |
| Can I compare sensors? | `catalog.compare("ADIS16470", "trimble_gs520")` returns nominal parameter maps keyed by the requested names. |
| How do I inspect the exact input? | `device.resolve("nominal")` returns a validated `LoadedProfile` with timing, metadata and SI configuration. |
| How do I replay one device? | Keep the resolved configuration and simulator RNG seed. A population child seed appears at the end of the sampled revision. Pass it to `resolve("stochastic", seed=...)`. |

Named estimates are distinct descriptions of the same device. An estimate
can have its own sources, revision, sample period and settings. The nominal
entry always preserves the original packaged values. An envelope on the
nominal entry also offers optimistic, pessimistic and stochastic scenarios.
These are sensitivity choices, not additional experiments. `compare_profiles()`
omits random draws. `describe("stochastic")` displays modal inputs.

The [Trimble study](../examples/imu_profiles/trimble.md) documents the
eight controls and the paired-device workflow. Overrides use the displayed
units. Only advertised controls can change. Use `seed` for a stochastic
device and `rng` for independent measurement noise. A population contains
profiles. To simulate each one, call `device.factory(item.config, rng)`
with the desired measurement generator. Reusing `rng` advances its state.

## One chip, two estimates

The [ADIS16470 profile](../src/imu_error_model/data/example_profiles/hardware_estimates/ADIS16470.yaml)
links to the manufacturer's specification. Page 3 lists both random walks
and noise densities over 10–40 Hz. The default retains the existing Allan
calibration. The optional `band_density` estimate substitutes the quoted
density numbers directly into the simulator to test sensitivity to this
interpretation. All other channel settings stay fixed.

| Estimate | Acceleration density (µg/√Hz) | Gyro density (°/s/√Hz) | Implied ARW (°/√h) |
|---|---:|---:|---:|
| `nominal` | 62.88 | 0.005667 | 0.34 |
| `band_density` | 100 | 0.008 | 0.48 |

The second row is an assumption about spectral conventions. It does not
establish a second physical operating mode or a broadband white spectrum.
Compare filtered measurements before choosing it for a hardware study.

## Advertise an estimate or a third-party device

To add a local estimate to one device, load your validated profile document
and call `chip.with_estimate("bench", Estimate(profile, "Bench run 12"))`.
Import `Estimate` from `imu_error_model`. The returned device is independent
of the shared catalog. Supply the correct hardware identity and provenance
in your document. Duplicate and reserved names are rejected.

To publish multiple devices to a consumer, implement `devices()`. The
following provider can run from the repository root.

```python
from imu_error_model import Device, Estimate, catalog, load_noiseless_profile
from imu_error_model.testing import verify_imu_model
from examples.noiseless_model import NoiselessModel

class Lab:
    def devices(self):
        reference = Estimate(load_noiseless_profile(), "Independent trajectory implementation")
        yield Device("lab_reference", {"nominal": reference},
                     factory=lambda config, rng: NoiselessModel())

local = catalog.with_provider(Lab())
verify_imu_model(local["lab_reference"].create)
assert "lab_reference" not in catalog
```

A factory receives an `ImuConfig` and an optional NumPy generator and
returns an [ImuModelProtocol implementation](measurement-v1.md). This
example accepts only an ideal estimate. A configurable backend must honor
the selected configuration. Providers are explicit and execute Python code.
Use `Catalog(Lab())` for a standalone index. Name collisions fail on lookup.

`ImuProfileProviderProtocol`, `ImuModelDescriptorProtocol`,
`ImuParameterDescriptorProtocol`, `ImuModelFactoryProtocol` and
`ImuPopulationProtocol` support structural typing. Runtime protocol
checks cover attribute presence. Always check `supports_sampling` for
the current device before requesting a population.

## Build controls from metadata

`device.describe()` returns scalar display descriptors. An unknown value
has a `None` default. An absent field is outside the displayed summary.
For per-axis vectors, matrices and other detailed settings inspect
`device.resolve().config`. Profile references describe provenance and
do not validate every parameter. Empty parameter sources are intentional
for assumptions. ARW and VRW list the noise inputs they depend on.

Use the keys of `device.estimates["nominal"].controls` to generate
sliders. Each `ScenarioParameter` specifies a configuration field, display
unit, SI multiplier, low/mode/high anchors, evidence, description and
presentation scale. Sampling uses independent triangular draws in display
units. A `both.` field shares a single draw across channels. Controls must
match the nominal value and produce valid configurations at both endpoints.
See the [catalog declarations](../src/imu_error_model/data/example_profiles/catalog.json)
and [offline explorer](../examples/trimble_catalog.py) for a working example.
