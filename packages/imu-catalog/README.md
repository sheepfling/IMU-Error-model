# IMU Catalog

Find hardware and compare documented profiles. Each standard profile
resolves to an `imu_error_model.ImuConfig`. The simulator is installed
as a dependency. The offline website and research tools live in the
repository.

```python
from imu_catalog import catalog

device = catalog.find(model="HG9900")
profile = device.resolve()
model = device.create()
```

Check each profile's evidence, assumptions and supported timescales
before using it for long-duration predictions.
