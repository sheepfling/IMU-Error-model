# IMU Error Model

Generate inertial measurement increments from truth orientation and velocity
with configurable sensor errors. This package includes the simulator, the
measurement interface, checkpointing, numerical analysis and 15 examples.

```python
from imu_error_model import ImuModel, load_noiseless_profile

model = ImuModel(load_noiseless_profile().config)
```

Install `imu-error-model[plot]` to plot rate analyses.
The project guide covers
measurement conventions and testing independent implementations.
