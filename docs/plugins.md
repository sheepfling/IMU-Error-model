# Add an IMU

Choose the interface by what the extension supplies.

| Supply | Register under | Result |
| --- | --- | --- |
| Devices and profiles for the standard simulator | `imu_catalog.providers.v1` | A searchable catalog of device configurations |
| A simulator with its own state or integration | `imu_error_model.models.v1` | A fresh object implementing the [measurement contract](measurement-v1.md) |
| Multiple measurement factories | `imu_error_model.providers.v1` | A [family of factories](factory-providers.md) behind one entry point |

For a searchable custom simulator, [register both](#list-an-independent-implementation-in-the-catalog). Each group has its
own names. A measurement factory alone supplies no device specifications,
so it stays outside device search and analytical predictions.

## Load a data package

Run the following from this repository with both packages installed.
The [example manifest](../examples/catalog_plugin/lab_imu/catalog.yaml)
selects a synthetic device with two illustrative profiles.

```python
import numpy as np
from imu_catalog import catalog
from imu_catalog.plugins import validate_catalog

index = catalog.with_package("examples/catalog_plugin/lab_imu")
validate_catalog(index)
device = index.find(model="lab_demo")
print(device.profiles)
profile = device.resolve("diffusion")
sensor = device.create("diffusion", rng=np.random.default_rng(7))
```

The module-level `catalog` includes the researched devices. Use `Catalog()` for an empty index. Each `with_package`, `with_provider`
or `with_plugins` call returns a separate index. Retain the return value.
Existing files remain accessible through `list_example_profiles` and
`load_example_profile` without registration.

Pass a directory containing `catalog.yaml` or the path to a YAML or JSON
manifest. Relative profile paths must stay inside the manifest directory.
Every device has a unique name, product identity and a `nominal` profile.
Each additional profile is a complete document with the same model name,
vendor and family. Omitted fields take the normal profile defaults. The
example's [diffusion profile](../examples/catalog_plugin/lab_imu/diffusion.yaml)
uses `bias_random_walk_density` for gyro bias random walk.

```sh
python -m imu_catalog.plugins schema
python -m imu_catalog.plugins validate --include examples/catalog_plugin/lab_imu
```

The schema describes the manifest. Validation also reads the referenced
files and checks identities, collisions and relationships. Add `--website`
to verify portable identifiers and configuration round trips for an offline
catalog. These checks establish software compatibility. They provide no
physical qualification of a device.

## Identify a commercial device

Declare each company once in the package's `companies` list. Use its exact
`name` in product records. Aliases such as `ADI` are for searches. The
profile's original `metadata.vendor` remains searchable text and carries
no manufacturing claim.

| Product field | Meaning | When to supply it |
| --- | --- | --- |
| `company` | Company offering the device | Required for hardware and system proxies unless the manufacturer is also the offering company |
| `manufacturer` | Known maker of the device | Omit when unknown. Supplying only this field sets both roles |
| `part_numbers[].issuer` | Organization assigning that identifier | Required for each part number |

For example, this manifest fragment identifies an assembly sold under a
brand whose manufacturing partner is unknown. The names are illustrative.

```yaml
companies:
  - name: Example Instruments
    aliases: [EI]
devices:
  - name: assembly_1
    product:
      kind: hardware
      company: Example Instruments
    profiles:
      nominal:
        path: assembly.yaml
        description: Assembly estimate
```

An issuer can assign a part number to another company's device. Part
numbers never establish the manufacturer. Corporate relationships require
a declared target company and at least one source in `evidence.sources`.

Synthetic and biological references can omit both company fields. Set
`product.kind` to `synthetic` or `biological` in the manifest. Independent
measurement factories have no company requirement.

## Provide objects from Python

Use a `ProfileProvider` to register loaded estimates without creating files.
For example, wrap a bundled profile whose manufacturer is known.

```python
from imu_catalog import Catalog, Company, Device, Estimate, Product, load_example_profile
from imu_catalog.plugins import ProfileProvider, validate_catalog

adi = Company(name="Analog Devices", aliases=("ADI",))
nominal = Estimate(load_example_profile("ADIS16470"), "Bundled estimate")
imu = Device("adis16470", {"nominal": nominal}, product=Product(manufacturer=adi.name))
index = Catalog(ProfileProvider([imu], companies=[adi]))
validate_catalog(index)
assert index.company("ADI") == adi
assert index.find(company="ADI", model="ADIS16470") is imu
assert index.search(manufacturer="ADI") == (imu,)
```

Use `company`, `manufacturer` and `issuer` independently in `search()`,
`find()` and `offerings()`. A company search only selects devices offered
by that company. Use `vendor` in `search()` for a substring of the original
profile label.

A Python provider can also implement `devices()` directly and expose a
tuple of `Company` records as `companies`. The combined index checks all
references on first use. A standalone manifest must declare every company
it references. Providers can repeat identical declarations or supply just
the canonical name when another provider already supplies the full record.
Conflicting definitions and ambiguous aliases fail validation. Run
`validate_catalog(index)` after combining providers to check profile
consistency and cross-device links as well.

## Reproduce parameter draws

A Python provider can declare a probability law in a typed
`Characterization` and attach it with `Estimate.from_characterization`.
Each quantity carries its unit, evidence and distribution. Exploration
bounds alone describe allowed overrides. They do not prescribe a sampling law.
The [population test](../packages/imu-catalog/tests/test_registry_characterization.py) builds a device
with shared gain error and separate gyro and accelerometer noise estimates.

When `device.supports_sampling` is true, use
`device.resolve("stochastic", seed=7)` for one parameter draw or
`device.sample(10, seed=7)` for a reproducible population. Pass a separate
NumPy generator to `device.create("stochastic", seed=7, rng=generator)`
for measurement noise. Reading the offerings consumes neither stream.
A fixed profile takes no parameter seed.

## Use a catalog as a factory provider

A catalog already knows how to construct its devices. Pass its bound
`factories` method to the simulator registry to expose one nominal factory
per device. This requires no additional entry points.

```python
from imu_catalog import catalog
from imu_error_model import ImuRegistry

registry = ImuRegistry(catalog.factories)
print(registry.names())
factory = registry.factory("ADIS16470")
first, second = factory(), factory()
```

This works with any `Catalog`, including an index built from your own
providers. Use `index[device].create(profile, ...)` for non-nominal profiles
or parameter draws. To publish a catalog of standard configurations to
simulator clients, expose an index in your module and register its bound
method once.

```toml
[project.entry-points."imu_error_model.providers.v1"]
instruments = "my_package:index.factories"
```

For independent classes, the [factory provider](factory-providers.md)
can return constructors directly. A searchable catalog can reference
individual members with `Measurement(plugin="lab_family:lab_quiet", ...)`
and `Measurement(plugin="lab_family:lab_noisy", ...)`. Keep those references
pointing to the provider that implements the models. A reference back
to the same catalog factory would recurse.

## Install an extension

The [catalog example](../examples/catalog_plugin/pyproject.toml)
registers a provider. The [measurement example](../examples/model_plugin/pyproject.toml)
requires only the simulator. Each declares its own entry point.

```toml
[project.entry-points."imu_catalog.providers.v1"]
lab = "lab_imu:provider"

[project.entry-points."imu_error_model.models.v1"]
lab_ideal = "lab_model:NoiselessModel"
```

```sh
python -m pip install ./examples/catalog_plugin ./examples/model_plugin
python -m imu_catalog.plugins list
python -m imu_error_model.plugins list
python -m imu_catalog.plugins validate lab --website
python -m imu_error_model.plugins validate lab_ideal
```

Listing reads installed metadata. Selecting a name imports and runs the
extension, so install and load only packages you trust. Duplicate names
within one group fail before either factory runs. Add the example through
one route per index to avoid registering the same device twice.

```python
from imu_catalog import catalog
from imu_error_model.plugins import load_model_plugin
from imu_error_model.testing import verify_imu_model

index = catalog.with_plugins("lab")
sensor = index["lab_demo"].create()
independent = load_model_plugin("lab_ideal")
verify_imu_model(lambda: load_model_plugin("lab_ideal"))
```

A measurement factory must return a fresh instance. It takes no arguments
by default. When the caller supplies `rng`, the factory must accept that
keyword. The CLI probes interval timing, vector shape, finiteness and reset.
Use `verify_imu_model` for stronger checks on a noiseless SI configuration.

## List an independent implementation in the catalog

Use both entry points when a class manages its own state and still needs
a searchable device page. The [combined example](../examples/independent_plugin/pyproject.toml)
registers [BenchModel](../examples/independent_plugin/bench_model.py) as a measurement factory and
[a provider](../examples/independent_plugin/bench_provider.py) for discovery. The provider links to the
factory by its registered name. It can describe several devices and can
also include standard profiles.

```sh
python -m pip install ./examples/independent_plugin
python -m imu_catalog.plugins validate bench --website
python -m scripts.ci catalog --plugin bench
```

Open the generated catalog and search for **Bench IMU**.
The provider registers the device with the following calls.

```python
from imu_catalog import Device, DeviceIdentity, DeviceKind, Measurement, StationaryStudy
from imu_catalog.plugins import ProfileProvider

identity = DeviceIdentity(
    name="bench_imu", model_name="Bench IMU", vendor="Teaching example",
    family="Independent implementations", kind=DeviceKind.SYNTHETIC,
)
measurement = Measurement(
    plugin="bench", revision="1.0", description="Illustrative SI increments.",
    study=StationaryStudy(sample_period_s=0.01, seed=117),
)
provider = ProfileProvider([Device.from_model(identity, measurement)])
```

Omit `study` to provide a searchable, runnable model with no generated
plot. A study requires unscaled SI increments and a factory accepting
`rng=` that reproduces a run from a fresh generator. Validation probes
the selected factory and checks a short replay. A plotted build computes
overlapping Allan deviation in Python with static inputs, starting from
reset. It excludes the initial zero interval and retains averaging times
with at least ten blocks. The offline page includes the reduced arrays,
sample period, seed and pair counts. The study period is a requested
simulation cadence. It establishes no hardware output rate or physical
validation interval.

### Check what a selection supports

```python
from imu_catalog import catalog

index = catalog.with_plugins("bench")
device = index.find(model="Bench IMU")
model = device.create()
ops = device.operations()
if ops.empirical:
    result = ops.empirical(samples=2048, seed=117)
```

Every device supports `create()`. Use `device.capabilities` for a summary
of the nominal selection and `device.operations(profile, seed=...)` to
bind a specific profile. Supply a parameter seed only for stochastic
profiles. An unavailable operation is `None`.

| Member | Meaning |
| --- | --- |
| `configuration` | Resolved standard profile, including its configuration |
| `analytical` | Additive Allan deviation in SI for a sensor, axis and tuple of averaging times in seconds |
| `empirical` | One simulated stationary record reduced to SI Allan deviations |
| `profile_export` | Callable returning a checked, portable profile document |
| `population` | Device offering reproducible parameter draws |

Independent devices have one nominal selection. Their model record
preserves identity, sources and the factory reference. Running it again
requires the installed implementation. It cannot be reconstructed from
a standard profile. Use `index.offerings()` to discover everything and
`index.configured_offerings()` for work that requires `ImuConfig`.
The offline profile comparison and qualification reports use the latter.
