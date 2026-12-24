# Caterpillar inertial assemblies

These five inactive profiles support paired sensitivity studies. Each
family key identifies a Cat assembly for tracking purposes. The supplier,
chipset and number of distinct sensor designs remain unknown. Use the
part issuer to find them. The linked YAML files contain dated references.

```python
from imu_error_model import catalog

for device in catalog.search(issuer="Cat", tag="proxy_estimate"):
    print(device.name, device.identity.part_numbers)

device = catalog.find(issuer="Cat", part_number="563-0598")
print(device.hardware, device.identity.relationships)
sample = device.resolve("stochastic", seed=42)
assert not sample.metadata.active
```

## Evidence as of 2026-12-24

| Cat assembly | Available evidence | What remains open |
|---|---|---|
| [563-0598](../../src/imu_error_model/data/example_profiles/research/cat_5630598.yaml) | Cat lists the 320, PWM output, 7–32 V, six-pin AMPSEAL 16, acceleration, angular rates and roll and pitch angles. | Check serial-specific fit and signal encoding. No GS510 or GS520 derivation established. |
| [596-7347](../../src/imu_error_model/data/example_profiles/research/cat_5967347.yaml) | Cat kit 642-3881 lists this IMU for Smart Dozer and Smart Grader applications. Cat mentions magnetic sensing, −40 to +85 °C and 9–32 V. | Axis count and magnetic outputs remain unconfirmed. Simulation covers acceleration and angular rate only. |
| [670-0535](../../src/imu_error_model/data/example_profiles/research/cat_6700535.yaml) | Cat describes grade guidance. Its Spanish compatibility list includes D6XE. | No replacement chain or chipset generation established. |
| [333-8538](../../src/imu_error_model/data/example_profiles/research/cat_3338538.yaml) | Cat reports CAN capability and −40 to +85 °C operation. | Introduction date, frame definitions and magnetic sensing remain open. |
| [433-6936](../../src/imu_error_model/data/example_profiles/research/cat_4336936.yaml) | Cat reports six degrees of freedom. GCS Parts p. 4 pairs this assembly with Trimble GS420 number 84420-10-625. Monnoyeur training 5031 also names both GS420 and 433-6936 for blade slope sensing. | Confirm the cross-reference and revision with the OEM. |

The Monnoyeur training material describes GS420 precision of 0.00875 °/s
and 0.0199 m/s². Its definition and test conditions are unclear. Leave
quantization, noise and accuracy independent of these figures.

Australian NMI certificate 6/20A/15 revision 1, technical schedule and
figure 5, lists 563-0598, 596-7347 and 616-4042 as alternatives for chassis
tilt sensing in a Cat 966 weighing system. That evidence applies to the
weighing system. It establishes neither supersession nor common electronics.
616-4042 is a follow-up lead.

## Simulation and characterization

Run `python -m examples.trimble_catalog` and open `artifacts/trimble.html`.
The five profiles share the [GS520 study](trimble.md) controls. At equal
seeds their simulated parameters match. The 100 Hz output, ±20 g and
±250 °/s ranges are assumptions. Clipping is off. Ranges still normalize
nonlinearity. Thermal and alignment terms are omitted. No physical output
encoding, filtering, PWM, CAN or magnetometer model is implied.

Record assembly label, serial, firmware, mounting, temperature and signal
path before collecting data. Recover timestamps and scaling first. Check
for dropped frames, repeated samples and filtering. Compare stationary
records for noise and Allan deviation, repeated power cycles for startup
bias, and controlled orientations and rates for gain and cross-axis errors.
Keep each measured revision separate from these proxies.
