# Add an IMU

Choose the interface by what the extension supplies.

| Supply | Register under | Result |
| --- | --- | --- |
| Devices and profiles for the standard simulator | `imu_error_model.providers.v1` | A searchable catalog of device configurations |
| A simulator with its own state or integration | `imu_error_model.models.v1` | A fresh object implementing the [measurement contract](measurement-v1.md) |

A distribution can implement either contract or both. Each group has its
own names. A measurement factory alone supplies no device specifications,
so it stays outside device search and analytical predictions.

## Load a data package

Run the following from this repository with the library installed.
The [example manifest](../examples/catalog_plugin/lab_imu/catalog.yaml)
selects a synthetic device with two illustrative profiles.

```python
import numpy as np
from imu_error_model import catalog
from imu_error_model.plugins import validate_catalog

index = catalog.with_package("examples/catalog_plugin/lab_imu")
validate_catalog(index)
device = index.find(model="lab_demo")
print(device.profiles)
profile = device.resolve("diffusion")
sensor = device.create("diffusion", rng=np.random.default_rng(7))
```

The module-level `catalog` starts empty. Each `with_package`, `with_provider`
or `with_plugins` call returns a separate index. Retain the return value.
Existing files remain accessible through `list_example_profiles` and
`load_example_profile` without registration.

Pass a directory containing `catalog.yaml` or the path to a YAML or JSON
manifest. Relative profile paths must stay inside the manifest directory.
Every device has a unique name, product identity and a `nominal` profile.
Each additional profile is a complete document with the same model name,
vendor and family. Omitted fields take the normal profile defaults. The
example's [diffusion profile](../examples/catalog_plugin/lab_imu/diffusion.yaml)
uses `bias_std` without a correlation time for gyro bias random walk.

```sh
python -m imu_error_model.plugins schema
python -m imu_error_model.plugins validate --include examples/catalog_plugin/lab_imu
```

The schema describes the manifest. Validation also reads the referenced
files and checks identities, collisions and relationships. Add `--website`
to verify portable identifiers and configuration round trips for an offline
catalog. These checks establish software compatibility. They provide no
physical qualification of a device.

## Provide objects from Python

Use a `ProfileProvider` to register loaded estimates without creating files.
For example, wrap an existing packaged profile.

```python
from imu_error_model import Device, Estimate, catalog, load_noiseless_profile
from imu_error_model.plugins import ProfileProvider, validate_catalog

def provider():
    nominal = Estimate(load_noiseless_profile(), "Noiseless reference")
    return ProfileProvider([Device("lab_reference", {"nominal": nominal})])

index = catalog.with_provider(provider())
validate_catalog(index)
assert index["lab_reference"].resolve().config == load_noiseless_profile().config
```

A provider can also implement `devices()` directly and expose a tuple of
`Company` records as `companies`. Use `index.search()` for all matches and
`index.find()` for a unique model or part number. Manufacturer and part
issuer are separate filters. Use `index.offerings()` to select profiles.
Validate the combined index after adding providers with cross-device links.

## Reproduce parameter draws

A Python provider can declare a probability law in a typed
`Characterization` and attach it with `Estimate.from_characterization`.
Each quantity carries its unit, evidence and distribution. Exploration
bounds alone describe allowed overrides. They do not prescribe a sampling law.
The [population test](../tests/test_characterizations.py) builds a device
with shared gain error and separate gyro and accelerometer noise estimates.

When `device.supports_sampling` is true, use
`device.resolve("stochastic", seed=7)` for one parameter draw or
`device.sample(10, seed=7)` for a reproducible population. Pass a separate
NumPy generator to `device.create("stochastic", seed=7, rng=generator)`
for measurement noise. Reading the offerings consumes neither stream.
A fixed profile takes no parameter seed.

## Install an extension

The [example project](../examples/catalog_plugin/pyproject.toml) declares
a zero-argument provider factory and an independent measurement class.

```toml
[project.entry-points."imu_error_model.providers.v1"]
lab = "lab_imu:provider"

[project.entry-points."imu_error_model.models.v1"]
lab_ideal = "lab_imu.noiseless:NoiselessModel"
```

```sh
python -m pip install ./examples/catalog_plugin
python -m imu_error_model.plugins list
python -m imu_error_model.plugins list --models
python -m imu_error_model.plugins validate lab --website
python -m imu_error_model.plugins validate --model lab_ideal
```

Listing reads installed metadata. Selecting a name imports and runs the
extension, so install and load only packages you trust. Duplicate names
within one group fail before either factory runs. Add the example through
one route per index to avoid registering the same device twice.

```python
from imu_error_model import catalog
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
