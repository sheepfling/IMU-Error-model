# IMU measurement contract v1

This project defines a Python trajectory interface and a portable set of
[noiseless test vectors](../packages/imu-error-model/src/imu_error_model/measurement_v1.json).
Implement `reset` and `measure` as specified by
[ImuModelProtocol](../packages/imu-error-model/src/imu_error_model/interfaces.py). No inheritance
is required. Checkpointing and thermal customization are optional.

## Create independent trajectories

`ImuFactoryProtocol` describes a callable that takes no arguments and returns
a fresh `ImuModelProtocol` instance. Use a model class directly when its
constructor takes no required arguments. A function or callable object can
supply private settings without exposing an `ImuConfig`.

To publish several models through one entry point, see
[factory providers](factory-providers.md).

For the [installed example](plugins.md#install-an-extension), resolve the
entry point once and create a model for each trajectory.

```python
from imu_error_model import ImuFactoryProtocol
from imu_error_model.plugins import load_model_factory

factory: ImuFactoryProtocol = load_model_factory("lab_ideal")
first = factory()
second = factory()
```

`load_model_factory(name, rng=generator)` binds a NumPy generator. Each call
forwards that same generator to the plugin by keyword, so the models share
a random stream. For separate streams, bind separate generators. Omitting
`rng` calls the plugin with no arguments. Use `load_model_plugin(name)` when
you need a single instance.

## Run the checks

From the repository root with the package installed, run
`python -m examples.noiseless_model`. The [example](../examples/model_plugin/lab_model.py)
keeps one previous state and computes its own rotation vector. This is
also the [standalone measurement plugin](plugins.md#install-an-extension)
in the example distribution.
For a third-party backend, pass a zero-argument factory that creates a
fresh instance with errors disabled and unit output multipliers.

```python
from imu_error_model import ImuModel
from imu_error_model.testing import verify_imu_model

verify_imu_model(ImuModel)  # Replace ImuModel with your factory.
```

A successful check returns None. A mismatch raises an exception identifying
the failing field or operation. The check covers representative deterministic
cases. It cannot establish stochastic fidelity, hardware accuracy or behavior
on every possible trajectory. Use static type checking for method signatures.

## Replay the vectors in another language

Read the JSON array in order, one call per row. Inputs are `end_time` in
seconds, `velocity_without_gravity` in world m/s, `orientation_world_from_body`
as a proper rotation matrix mapping body vectors to world axes, and
`temperature_celsius` in °C or null. Use finite values. In Python, pass
a flat `(3,)` velocity and a `(3, 3)` rotation matrix for each call.

1. Start fresh. Echo the first timestamp as both boundaries and return two
   zero 3-vectors. Preserve the current temperature, including null.

2. For each new state require strictly increasing time. In Python raise
   `ValueError` on duplicate or decreasing time. Keep the previous state's
   values even if the caller reuses its input buffers.

3. With errors disabled, compute `delta_v = R0.T @ (v1 - v0)` in m/s and
   `delta_theta = Log(R0.T @ R1)` as a principal rotation vector in radians.
   Both use the start body axes. At exactly π either equivalent axis sign
   represents the same rotation. Sample often enough to avoid turn ambiguity.

4. Compare the two vectors against the row with absolute tolerance 1e-9
   and relative tolerance 1e-7. Compare timestamps and temperature exactly.
   In Python return an `ImuOutput` with shape `(3,)` NumPy vectors.

5. Reset the model and start a new trajectory at an earlier timestamp.
   The first sample again has zero duration and zero increments.

## Feed an estimator

With the built-in model, call `raw.to_si(model.config)` once before using
encoded data. Other implementations should provide SI values or document
their decoder. Skip the zero-duration baseline. Use either increments or
rates times `dt`, never both. In the noiseless case recover the world
velocity change with `R0 @ delta_v`. When propagating physical velocity
from specific force, add the world gravity contribution separately.

An unexpected zero at rest often means the input was ordinary constant
velocity. In a level, Z-up frame with gravity `[0, 0, -g]`, integrate
`physical_acceleration - gravity` to generate the input velocity. A
stationary device gains `g * dt` on the input Z component each interval.
A device accelerating at 2 m/s² along world X also gains `2 * dt` on X.
