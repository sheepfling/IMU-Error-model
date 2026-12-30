# Publish a family of IMU factories

A single entry point can advertise any number of models. Register a
provider in your package's `pyproject.toml` and include its module in
the distribution.

```toml
[project.entry-points."imu_error_model.providers.v1"]
lab_family = "lab_family:provider"
```

The [example provider](../examples/model_plugin/lab_family.py) follows
`ImuFactoryProviderProtocol`. It takes no arguments and returns a mapping
from model names to factories. Each factory takes no required arguments
and creates a fresh [measurement model](measurement-v1.md). Use classes,
functions or partials. You can generate the mapping from your own inventory.

```python
from collections.abc import Mapping
from functools import partial

from imu_error_model import AxisConfig, ImuConfig, ImuFactoryProtocol, ImuModel

def provider() -> Mapping[str, ImuFactoryProtocol]:
    return {
        name: partial(ImuModel, ImuConfig(gyroscope=AxisConfig(white_noise_density=density)))
        for name, density in (("lab_quiet", 1e-5), ("lab_noisy", 1e-3))
    }
```

These illustrative gyro densities are in rad/s/√Hz. An independent
implementation can supply its own class directly, without an `ImuConfig`.
Use letters A–Z or a–z, digits, underscores, periods and hyphens in names.

## Discover and construct

Install the [example package](../examples/model_plugin/pyproject.toml)
to try the following commands.

```sh
python -m pip install -e packages/imu-error-model ./examples/model_plugin
python -m imu_error_model.plugins list --providers
python -m imu_error_model.plugins list --provider lab_family
python -m imu_error_model.plugins validate lab_family:lab_quiet
```

`installed_model_providers()` and `installed_model_plugins()` read the names
of providers and standalone factories from package metadata. Discovering
the members of a provider runs its code. Select only trusted providers.

```python
from imu_error_model import ImuRegistry
from imu_error_model.plugins import installed_model_providers

print(installed_model_providers())
registry = ImuRegistry.from_plugins("lab_family")
print(registry.names())
factory = registry.factory("lab_quiet")
first, second = factory(), factory()
```

Pass multiple names to combine selected providers. Calling
`ImuRegistry.from_plugins()` without names executes **all installed providers**
and includes standalone factories. Use `ImuRegistry(provider)` for a local
callable without installation. Each registry snapshots its providers once.
Duplicate factory names raise an error. Select a single provider to isolate
a name shared by two packages.

For one lookup, `load_model_factory("lab_family:lab_quiet")` executes only
that provider. Plain names continue to select standalone entry points.
Pass `rng=` to either factory lookup to forward the same generator by
keyword on each construction. Reuse the resolved factory to avoid
rediscovering the provider on each trajectory.
