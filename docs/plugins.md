# Measurement plugins

An independent simulator only needs the [measurement interface](measurement-v1.md).
Install it in the same environment as the application that will use it.
A distribution can publish a zero-argument factory under
`imu_error_model.models.v1`. The factory returns a fresh measurement model.
When callers supply a random generator, the factory must accept the
`rng` keyword.

For a family of models, [register one factory provider](factory-providers.md)
and generate the available names in Python.

## Install an extension

The [example project](../examples/model_plugin/pyproject.toml) registers
a [noiseless model](../examples/model_plugin/lab_model.py).

```toml
[project.entry-points."imu_error_model.models.v1"]
lab_ideal = "lab_model:NoiselessModel"
```

From the repository root, install the local projects and exercise the factory.

```sh
python -m pip install -e packages/imu-error-model ./examples/model_plugin
python -m imu_error_model.plugins list
python -m imu_error_model.plugins validate lab_ideal
```

Listing reads installed metadata. Loading or validating a named plugin runs
its code, so choose only trusted distributions. Duplicate names fail before
either factory runs.

```python
from imu_error_model.plugins import load_model_plugin
from imu_error_model.testing import verify_imu_model

sensor = load_model_plugin("lab_ideal")
verify_imu_model(lambda: load_model_plugin("lab_ideal"))
```

The command-line check probes initialization, measurement, reset and
finite increments. The Python verification function checks a noiseless
SI configuration against reference trajectories. Neither test establishes
physical sensor accuracy.
