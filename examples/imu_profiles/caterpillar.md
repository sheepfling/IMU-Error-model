# Caterpillar inertial assemblies

These five inactive profiles support paired sensitivity studies. Each
family key identifies a Cat assembly for tracking purposes. The supplier,
chipset and number of distinct sensor designs remain unknown. Use the
part issuer to find them. The part numbers below open Cat listings.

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

| Cat listing | Supply and interface | Dimensions in mm (L × W × H) | Evidence and limits |
|---|---|---|---|
| [333-8538](https://parts.cat.com/en/catcorp/product/333-8538) | 7.2–17 V, 6 pin, CAN | 114.30 × 93.98 × 63.50 | −40 to +85 °C. Higher-layer protocol unknown. |
| [433-6936](https://parts.cat.com/en/catcorp/product/433-6936) | 9–32 V, 6 socket CA | 106.93 × 92.20 × 69.09 | Six degrees of freedom. GS420 is a secondary identification. |
| [563-0598](https://parts.cat.com/en/catcorp/product/563-0598) | 7–32 V, 6 pin AMPSEAL 16, PWM | 109.98 × 45.97 × 109.98 | Boom and stick position, aluminum alloy. No confirmed CAN mapping. |
| [596-7347](https://parts.cat.com/en/catcorp/product/596-7347) | 9–32 V, interface unknown | 109.98 × 74.93 × 33.27 | −40 to +85 °C, 0.44 lb (about 0.20 kg), aluminum alloy. [Kit 642-3881](https://parts.cat.com/en/catcorp/product/642-3881) lists this sensor. Magnetic outputs unconfirmed. |
| [670-0535](https://parts.cat.com/en/catcorp/product/670-0535) | Unknown | Unknown | Grade guidance. No verified electrical limits or replacement chain. |
| [552-6116](https://parts.cat.com/en/catcorp/product/552-6116) | 9–32 V, 4 pin DT, CAN | 138.43 × 70.61 × 33.02 | GS510, A4050, polyamide. Independent ranges and timing unknown. |
| [470-4959](https://parts.cat.com/en/catcorp/product/470-4959) | 9–32 V, 5 pin, CAN | 137.41 × 67.31 × 44.20 | GS520, A4050, aluminum. See model sheet below. |

Dimensions use Cat's rounded inch values multiplied by 25.4. Conversion
digits do not imply manufacturing tolerances. The [GS520 sheet, p. 1](https://www.sitechnorcal.com/sites/default/files/2022-08/SpecSheet-GS520_Sensor.pdf#page=1)
separately lists 138 × 68 × 44 mm, 0.5 kg, SAE J1939, IP67 and −40 to
+85 °C. Its ±20 g and ±250 °/s become ±196.133 m/s² and ±4.363323 rad/s.
[SITECH](https://sitech.dk/produkter/maskinstyring/trimble-maskinstyring-dozer)
reports 100 Hz output (10 ms). Internal sampling and bandwidth are unknown.

The [parts list, p. 14](https://img1.wsimg.com/blobby/go/45f2fee8-1776-4245-b6f4-c30725991390/Trimble%20Part%20Numbers%20%2B.pdf#page=14)
lists GS420 84420-10-625, GS510 205510-11 and GS520 95520-10-625.
The [archived parts list](https://web.archive.org/web/20261225215917id_/https://img1.wsimg.com/blobby/go/45f2fee8-1776-4245-b6f4-c30725991390/Trimble%20Part%20Numbers%20+.pdf#page=14)
and [GCS list, p. 4](https://web.archive.org/web/20261225215848id_/https://img1.wsimg.com/blobby/go/45f2fee8-1776-4245-b6f4-c30725991390/GCS%20Parts%204-12-25.pdf#page=4)
document part identities. Historical CAT links use the older part-number
route, including the [Spanish listing for 333-8538](https://web.archive.org/web/20211127090557id_/https://parts.cat.com/es/catcorp/333-8538).
[SITECH Germany](https://shop.sitech.de/products/gyro-sensor-gs520)
also lists 95520-10. Keep both identifiers searchable. Revision
equivalence and the underlying MEMS supplier remain unverified.

The [Options and Accessories Kit Guide, AEXQ4186-00, p. 25](https://web.archive.org/web/20260213083852id_/https://s7d2.scene7.com/is/content/Caterpillar/CM20250311-0e8c8-46c11#page=25)
identifies kit 642-3881 and references installation document M0162933.
The 2026-12-25 22:20:43 UTC Wayback capture of the kit listing identifies
596-7347 as the sensor. Replay required the original campaign query.
The clean URL returned HTTP 404, so this capture is excluded from catalog
coverage. The 596-7347 and both 670-0535 captures from the same review
showed bot checks instead of parts listings.

The [Monnoyeur training material](https://fr.scribd.com/document/818093833/5031-Technologie-Embarquees-Des-Tracteurs-Sur-Chaines) describes GS420 precision of 0.00875 °/s
and 0.0199 m/s². Its definition and test conditions are unclear. Leave
quantization, noise and accuracy independent of these figures.

[Australian NMI certificate 6/20A/15 revision 1](https://www.industry.gov.au/sites/default/files/nmi/certificates-approval/2026-01/6-20a-15_r1.pdf), [archived p. 3](https://web.archive.org/web/20261225215851id_/https://www.industry.gov.au/sites/default/files/nmi/certificates-approval/2026-01/6-20a-15_r1.pdf#page=3) and
figure 5, lists 563-0598, 596-7347 and 616-4042 as alternatives for chassis
tilt sensing in a Cat 966 weighing system. That evidence applies to the
weighing system. It establishes neither supersession nor common electronics.
616-4042 is a follow-up lead.

## Simulation and characterization

Run `python -m scripts.ci catalog` and open a device in `artifacts/catalog.html`.
Expand **Simulation settings and qualification** below the plots.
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
