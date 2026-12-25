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

## Choose hardware first, then choose a noise model

The row identifies a device or reference model. For ADIS16475 and ADIS16477
the hardware suffix selects the gyro range. The catalog uses ±125, ±500 and
±2000 °/s for -1, -2 and -3 respectively. ADIS16475 uses ±8 g and ADIS16477
uses ±40 g. Pick the suffix that matches the unit being simulated.

Open **Error characterization** on a device page to see simulations of that
device. **Baseline** means the packaged configuration (`nominal` in Python).
The errors it includes vary by device.

| ADIS16470 profile | Gyro density (°/s/√Hz) | Accel density (µg/√Hz) | What the comparison tests |
|---|---:|---:|---|
| Baseline | 0.005667 | 62.88 | Published random walks plus modeled startup and correlated bias, flicker, scale error and nonlinearity |
| Band density | 0.008 | 100 | Replace only the white noise with the 10–40 Hz values. Keep the baseline drift and calibration assumptions. |
| Random walk | 0.005667 | 62.88 | Retain the baseline white noise alone to isolate the contribution of the other errors. |

The baseline uses 0.34 °/√h divided by 60 for the gyro and 0.037 m/s/√h
divided by 60 for acceleration. Divide the latter by 9.80665 × 10⁻⁶ to
express it in µg/√Hz. The simulator multiplies density by √(sample rate in Hz)
for the white noise standard deviation per sample. Band density is a direct
substitution for sensitivity testing. No filter is applied and the source
spectral convention may differ from the simulator's.

**ADIS16475 and ADIS16477** already use white noise alone in their baselines,
so a separate Random walk choice would duplicate them. For **ICM-42688-P**
and **legacy Pulse-40**, Band density keeps the baseline noise amplitudes
and drops other modeled errors. The ICM-42688-P accelerometer uses a
diagonal density covariance. Read `device.offerings[0].accel_noise_ug_sqrt_hz`
for the baseline X, Y and Z amplitudes.
Use **How the noise inputs compare** to see the configured values per axis.

**Measurement conditions** select different published walk tables for the
same hardware. Choosing a ten-year row does not simulate aging. **Scenarios**
use engineering bounds. A seeded draw samples device parameters once and the
simulation seed controls the subsequent measurement noise.

**Gyro XYZ** overlays three components on the same scale. Choose **Accel XYZ**
for acceleration or a single axis to isolate it. Each trace retains its own
channel in CSV and JSON exports. Equal references can coincide. Family
rollups compare one axis at a time.

## Reproduce numerical qualification

See the [model results and source exceptions](../examples/imu_profiles/qualification.md)
for the per-mode campaign, unit checks and unresolved ordering details.

## Review hardware sources

```python
from imu_error_model import DeviceKind, catalog

for device in catalog.search(kind=DeviceKind.HARDWARE):
    for source in device.documentation:
        print(device.name, source.role, source.url, source.date)
        print(source.snapshot_time, source.snapshot_url or source.wayback_history)
```

See **References** on a device page in the [offline catalog](#find-a-runnable-profile). This includes inactive variants. The ideal,
human and iPhone-like examples have no physical part to confirm. Use
`device.sources()` for all references, including proxy assumptions.

For a phone-level comparison, use `catalog["iphone_xr"].resolve("nominal")`
for white noise or `catalog["iphone_xr"].resolve("bias_walk")` for an
experimental bias walk as well. Both use the axis order in Capuano et al.
(2023), Tables 4 and 5. Independent axes and 100 Hz are simulation choices.
The [phone evidence](../research/evidence/iphone.json) records the study
conditions. Use `iphone_like` to reproduce the older mean-axis benchmark.

The review date records when a contributor consulted a source. A Wayback
timestamp identifies a capture of that URL in UTC. A history link only
searches the index. No network requests occur during catalog lookup.
A missing capture means none has been recorded here.

For each model, compare the public and archived editions, order code,
test conditions, units and relevant table rows. Check the replay timestamp
after redirects. To reproduce a file hash, insert `id_` immediately after
the timestamp in the replay URL and hash the downloaded PDF with SHA-256.
Record the edition, inspection date, digest and any warning in
[archive checks](../examples/imu_profiles/archive_checks.json).
Record the date and result of a direct GET for each public link in
[public checks](../examples/imu_profiles/public_checks.json).
A failed request may reflect site access restrictions or a moved file.
File inspection leaves numerical confirmation open.

As of 2026-12-24, five Cat assemblies and the GS510 have parts listings
only. Pulse-20 still needs a dated datasheet. The HG1120 landing page PDF
is from March 2018. Use the October 2019 capture for the catalog estimates.
The Pulse-40 leaflet link now redirects to V2. Use the archived leaflet
and legacy performance page for V1. The archived MK012EN describes V1,
the Pulse-80 sheet is preliminary and the ADIS16575/76/77 sheet is Rev 0.
Check newer editions separately.

## Work with physical quantities

Use `catalog.family("trimble_earthworks")` for typed membership and the
shared envelope. A device exposes `identity`, `hardware`, `operating_modes`,
`capabilities` and `characterizations`. The configured operating mode
records the simulator period and clipping choices. It makes no claim about
other hardware modes or internal bandwidth.

```python
from numpy.random import default_rng
from imu_error_model import (
    AngularRateNoise, AngularRateNoiseUnit, GyroscopeOverrides,
    ImuModel, ImuOverrides, catalog,
)

device = catalog["trimble_gs520"]
estimate = device.default_characterization
noise = estimate.gyroscope.white_noise_density
print(noise.unit, noise.distribution, noise.evidence.kind, noise.exploration)

overrides = ImuOverrides(
    gyroscope=GyroscopeOverrides(
        white_noise_density=AngularRateNoise(
            value=0.015, unit=AngularRateNoiseUnit.DEG_PER_SEC_ROOT_HZ,
        ),
    ),
)
config = estimate.realize(overrides=overrides)
model = ImuModel(config, rng=default_rng(42))
assert config == device.resolve(gyro_noise=0.015).config
assert estimate.nominal() == device.resolve().config
population = estimate.population(count=10, seed=7)
```

The physical types validate units before converting to SI. The equivalent
gyro input in rad/s/√Hz uses `AngularRateNoiseUnit.SI`. Acceleration density
has its own type. For the built-in factory, `device.create(overrides=overrides)`
constructs the simulator directly. Use either typed overrides or the earlier
display-unit keywords per call. Shared Trimble scale and correlation settings
require matching typed overrides on both channels.

`Characterization.nominal()`, `realize()` and `sample(seed=...)` return
validated `ImuConfig` objects. `population()` returns a tuple of configs.
The device-level `resolve()` and `sample()` retain profile metadata and
timing. The simulator consumes only the resolved configuration.

### Evidence and uncertainty

A `ParameterEstimate` includes a dimension-specific unit, a discriminated
distribution, evidence, description and optional exploration bounds.
Use `EvidenceKind` to distinguish published, reported, measured, derived,
assumed, proxy and unknown values. The generic estimate classification
covers older profiles without per-field provenance.

| Declaration | Nominal value | Random realization |
|---|---|---|
| `Fixed` | Specified value | Same value |
| `Uniform` | Midpoint | Uniform between endpoints |
| `Triangular` | Mode | Triangular with the specified mode |
| `Gaussian` | Mean | Unbounded normal, suitable for signed errors |
| `Unknown` | None | Keep the documented baseline fallback |

Only `exploration` authorizes a slider override. Its limits never clip a
random draw. Positive quantities such as correlation time reject zero or
negative support. Nonnegative quantities reject unbounded normal laws.
The same device seed preserves the draw order when a parameter is overridden.

For unknown Trimble misalignment the estimate has no value and the numerical
fallback is zero. Unknown quantization leaves rounding disabled. Inspect
`estimate.gyroscope.thermal.evidence` for the status of thermal coefficients.
Three-axis settings and covariance matrices remain typed in `baseline`
when no scalar estimate applies. A random-walk drive uses the existing
baseline convention and is separate from the stationary bias estimate.

### Experimental thermal profiles

For ADIS16475/77 and ADIS16500/01/05/07 open **Detailed specifications →
Sensitivity error versus temperature**. Export one fitted profile or run
`python -m examples.thermal_study` to generate the complete study ZIP.
The [thermal study](../research/evidence/thermal.md) covers the supported
temperature interval, model comparison and limits on sweep direction.

Open **Detailed specifications → Bias error versus temperature** for signed
mean traces and linear or quadratic fits relative to 25 °C. Dashed lines
show linear fits and dotted lines show screened quadratic alternatives. The [bias study](../research/evidence/bias.md)
explains which fits support experimental exports. Run
`python -m examples.bias_study` to generate the ZIP including withheld results.

### Exchange and extend characterizations

Use `Characterization.model_dump_json()` on an instance and
`Characterization.model_validate_json(text)` to reload it. Generate schemas
with `Characterization.model_json_schema()`, `ImuOverrides.model_json_schema()`
and `CatalogManifest.model_json_schema()`. The catalog manifest is version 2.
Packaged device profile documents keep their version 1 format.

For a custom provider, `Estimate.from_characterization(profile, characterization)`
uses the supplied characterization for device parameters and the original
profile for timing and origin. Use a matching model identity and revision
in the characterization and its provenance. The catalog indexes extensible
device and estimate names. Physical quantities are explicit model fields.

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

## One chip, three estimates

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
| `random_walk` | 62.88 | 0.005667 | 0.34 |

The second row is an assumption about spectral conventions. It does not
establish a second physical operating mode or a broadband white spectrum.
Compare filtered measurements before choosing it for a hardware study.
The third row removes drift and other error sources for a white-only comparison.

## Extend the catalog

Use a data package for new sensors that run on the standard simulator.
Use a Python provider for programmatic estimates or a custom model factory.
Both produce an isolated catalog. Neither changes the shared index.

### Try a data package

The [teaching example](../examples/catalog_plugin/lab_imu/catalog.yaml)
contains two illustrative profiles. The first isolates white noise. The
second also includes gyro bias diffusion. Its paper reference explains
the analysis method. All coefficients are assumptions.

```sh
python -m scripts.ci catalog --include examples/catalog_plugin/lab_imu --validate
python -m scripts.ci catalog --include examples/catalog_plugin/lab_imu
```

Open `artifacts/catalog.html#/device/lab_demo`. Switch to **Diffusion**,
compare the profiles and export either configuration as JSON. A plain
`python -m scripts.ci catalog` rebuilds the standard site. Repeat
`--include` to combine packages. You can also pass a manifest filename.

```python
from imu_error_model import catalog
from imu_error_model.plugins import validate_catalog

local = catalog.with_package("examples/catalog_plugin/lab_imu")
validate_catalog(local, website=True)
profile = local["lab_demo"].resolve("diffusion")
assert profile.config.gyroscope.bias_random_walk_density == 1e-6
assert "lab_demo" not in catalog
```

To add hardware, copy the example directory and edit its manifest and
profile documents. Remove the example Python file for a data-only package.

1. Keep `schema_version: 1`. Give each device a stable unique name.
   Use letters, digits, underscores, dots and hyphens, starting with a
   letter or digit. The same naming rules apply to website profile IDs.

2. Set `product.kind` to `hardware`. Identify the manufacturer, aliases,
   part numbers with evidence, technologies and relationships as available.
   The optional `companies` list records company names and aliases.

3. Give each device a `nominal` profile and list only supported alternatives.
   Paths must resolve inside the package. Each JSON or YAML profile carries
   its own model name, family, vendor, revision, sample period and sources.
   Keep the model name, family and vendor consistent between profiles.
   Use distinct family identifiers across manufacturers.

4. Declare `noise_evidence`, `rate_evidence` and `range_evidence` separately.
   Their defaults are unknown, assumed and unknown respectively. Include
   limitations in `caveats`. The optional profile field `published` uses
   the existing PublishedPerformance schema for independent source values.
   Omit it when the required XYZ values are unavailable. Never substitute
   zero for missing measurements.

5. Run validation before building charts. Use the command below to inspect
   the complete manifest schema, including product and evidence fields.

```sh
python -m imu_error_model.plugins schema
```

### How device pages are assembled

Every device has an optional `presentation` record. Its defaults use the
model name, family and profile identifiers already supplied by the device.
A new IMU appears in search, comparison and the directory without any
presentation overrides.

The built-in [presentation register](../src/imu_error_model/data/example_profiles/presentation.json)
lists the exact devices reviewed for each group of notes, display labels
or figure links. A note can apply to a specific profile. Figure page
numbers apply only to the cited edition. The builder skips a figure when
it cannot match a reviewed citation. The [research bindings](../examples/imu_profiles/research_links.json)
associate specific devices with local studies, photographs and assembly
records. Shared words in a model name do not qualify a device for those
sources.

Keep scientific values in the profile and evidence records. Display names
and explanatory notes do not affect exported configurations or simulations.

### Install a trusted provider

The [example project](../examples/catalog_plugin/pyproject.toml) packages
the same records for installation. Its entry point is a zero-argument
factory returning a provider with a `devices()` method. The group name
selects version 1 of this contract.

```toml
[project.entry-points."imu_error_model.providers.v1"]
lab = "lab_imu:provider"
```

```sh
python -m pip install ./examples/catalog_plugin
python -m imu_error_model.plugins list
python -m imu_error_model.plugins validate lab --website
python -m scripts.ci catalog --plugin lab
```

Listing reads package metadata. Loading a named plugin runs its Python
code. Only load trusted packages. Use `catalog.with_plugins("lab")` in
Python and repeat `--plugin` on the command line for additional providers.
Do not include the same records through both paths.

Validation checks name collisions, companies, related devices, profile
identity and reproducible parameter draws. Website validation also checks
profile serialization and simulator compatibility. The static builder
uses the standard ImuModel for analytical and simulated plots. A custom
factory is supported through Python only. Test its behavior against the
[measurement contract](measurement-v1.md) before using it.

### Audit an extended catalog

Run the audit from the repository with the package installed. Use a
separate output file so local additions cannot overwrite the published
coverage register. The audit accepts both `--include` and `--plugin`.

```sh
python -m research.allan.audit --include examples/catalog_plugin/lab_imu --output local-coverage.csv
```

Each row describes a configured channel. A missing-dynamics flag requires
a known nonzero stability value. An unflagged row can still lack hardware
evidence. Passing structural validation does not establish calibration.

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
assert local.manufacturers() == catalog.manufacturers()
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

For paired devices use `catalog.family("trimble_earthworks").envelope.sliders()`
to generate controls after checking the envelope is available. Each `ScenarioParameter` specifies a configuration field, display
unit, SI multiplier, low/mode/high anchors, evidence, description and
presentation scale. Sampling uses independent triangular draws in display
units. A `both.` field shares a single draw across channels. Controls must
match the nominal value and produce valid configurations at both endpoints.
See the [catalog declarations](../src/imu_error_model/data/example_profiles/catalog.json)
and [offline explorer](../examples/catalog_explorer.py) for a working example.

## Browse manufacturers and part numbers

Start with `catalog.manufacturers()` to populate a manufacturer selector.
Each manufacturer exposes families, each family lists device identities,
and each identity has a stable name for retrieving the runnable device.

```python
from imu_error_model import DeviceKind, SensorTechnology, catalog

for name in catalog.manufacturers():
    for family in catalog.manufacturer(name).families:
        print(name, family.name, [item.model_name for item in family.devices])

device = catalog.find(model="HG1700-AG58")
print(device.list_profiles())
print(catalog.find(part_number="68905700-AA01").name)
print(catalog.find(part_number="470-4959", issuer="Cat").identity.part_numbers)
for device in catalog.search(kind=DeviceKind.HARDWARE, technology=SensorTechnology.GYRO_MEMS):
    print(device.name)
```

Use `grades()`, `tags()` and `technologies()` on the catalog to discover
filter values. Technology describes the profile. Unknown technologies
stay out of technology filters. Use `kind` to select the phone system
proxy, biological benchmark or synthetic baseline separately.

`companies()` also lists parent organizations, joint ventures and part
issuers. Inspect `catalog.manufacturer("Cat").oem_devices` for Caterpillar
references to Trimble products. Company links never expand a manufacturer
filter automatically. The existing `vendor` filter searches profile text.

Model names, aliases, company names and part numbers match exactly after
ignoring case, spaces, hyphens, underscores and slashes. Revision suffixes
matter. Use `search` to see all matches. Use `find` for one device, which
raises `KeyError` for no match and `ValueError` for ambiguous matches.
Use the canonical company name or an advertised alias for the issuer.
Some products have only a model name. Check each part's `variant` and
`evidence` before applying an estimate to specific hardware.

The [catalog manifest](../src/imu_error_model/data/example_profiles/catalog.json)
records part sources and distinguishes reported hardware integration from
reuse of numerical estimates. Providers can supply a typed `Product` on
each `Device` and advertise a tuple of `Company` records through the
optional `CompanyProviderProtocol`. Use canonical company names on products.

Use `catalog.debug_devices()` for the ideal baseline, human benchmark
and phone proxy. Hardware with an unknown manufacturer remains available
by issuer. See the [Caterpillar assembly study](../examples/imu_profiles/caterpillar.md)
for part lookup, shared slider assumptions and reported cross-references.

The [Analog Devices comparison](../examples/imu_profiles/analog-devices.md)
shows how to discover ordering suffixes and compare axis-specific
`device.published` values with the simulated noise estimates.

The [SBG Pulse study](../examples/imu_profiles/pulse.md) compares five
configurations, including separate bias instability and long-term
repeatability figures, source revisions and package dimensions.

The [Honeywell MEMS guide](../examples/imu_profiles/honeywell.md) covers
lookup by grade and ordering number. Use `estimate.published.original`
to inspect original units and conditions before comparing normalized data.

## Find a runnable profile

Use `catalog.search()` to find devices. Use `catalog.offerings()` to
filter individual estimates, including inactive studies of active devices.
The same typed rows are available on `device.offerings`. No device is
sampled during discovery.

```python
from imu_error_model import PerformanceCondition, catalog

rows = catalog.offerings(manufacturer="Honeywell", white_noise_only=True,
                         condition=PerformanceCondition.FULL_TEMPERATURE)
for row in rows:
    print(row.device, row.profile, row.gyro_noise_deg_s_sqrt_hz)

row, = catalog.offerings(model="ICM-42688-P", white_noise_only=True)
print(row.accel_noise_ug_sqrt_hz, row.caveats)
profile = catalog[row.device].resolve(row.profile)

draw, = catalog.offerings(part_number="470-4959", issuer="Cat", requires_seed=True)
realization = catalog[draw.device].resolve(draw.profile, seed=117)
```

`ProfileOffering` records the estimate's description, source references,
revision, activity flag, white noise amplitudes in XYZ order and known
device caveats. The condition field applies to reported performance
tables. A missing condition gives no temperature or lifetime guarantee.
A stochastic row shows nominal values. Pass a seed to resolve an actual
draw. A fixed device can still generate a different noise sequence on
every run. Use a separate measurement RNG for replay.

Run `python -m scripts.ci catalog` to build `artifacts/catalog.html`.
The catalog shows one row per device. Variants retain separate rows.
Open a device for baseline specifications, communication, error models,
plots and references. Link directly to a device with
`catalog.html#/device/ADIS16470` or a particular profile with
`catalog.html#/device/ADIS16470/band_density`. Use a current browser with gzip
decompression support. No server or package installation in the browser is required.

Keep `artifacts/catalog-data/` beside the HTML. Each generated script carries
one compressed dataset. The browser loads it on demand when a chart enters
view, including when opened directly from disk. The landing page uses
precomputed summaries. Apache ECharts 6.0.0 is bundled with its license and
notice from `examples/vendor/`. To generate a larger, self-contained file
instead, run `python examples/catalog_explorer.py --plots --standalone`.
The analytical `--light` build always embeds its datasets.

The bibliography distinguishes dated PDF captures, live references and
archive history searches. The builder checks any files already cached in
`artifacts/source-pdfs/` against the inspection register. A **Local PDF**
link requires a matching SHA-256 file named `<digest>.pdf`. Keep that
folder beside the HTML to use these links offline. No PDFs are embedded.

The [additional PDF register](../examples/imu_profiles/pdf_editions.json)
pins other retrieved editions by digest. A matching archive uses identical
bytes or, where recorded, matching printed edition, extracted text and
all pages rendered at 144 dpi. The link identifies the archived copy even
when another host serves the live PDF. Earlier captures remain separate
when the revision differs. An alternate page capture identifies a changed
URL and makes no claim of identical content.

### Inspect a device

Under **Error characterization**, select a parameterization or a
measurement condition. Only supported choices appear. For devices with
sensitivity presets choose a scenario or the saved draw. Expand
**Simulation settings and qualification** under the plots for adjustments,
numerical results and SI settings. Seeded draws have precomputed summaries. Custom sliders
export a separate configuration for evaluation in Python. Plots use the selected saved profile.

For profiles with adjustable controls, simulated builds include 256 seeded
draws and approximate 95% confidence intervals on their means. These
intervals describe sampling error under the chosen model only.

### Compare estimates and families

| Command | Generated plots |
|---|---|
| `python -m scripts.ci catalog --light` | Analytical white noise, nonlinear response and group comparisons |
| `python -m scripts.ci catalog` | Also simulate 2,048 samples per profile. Explicit `--plots` selects this default. |
| `python -m scripts.ci catalog --full` | Simulate 16,384 samples per profile |

The catalog compares baseline X-axis walk across multi-device families.
Select a family or manufacturer to compare individual devices.
Search matches part numbers, aliases, families, tags and device names.
Family bars start at zero and scale independently for angular and velocity
random walk. The preview groups analytical predictions only when their
component curves, time grids and totals match. **Figure data** lists
the individual profiles and the averaging times for each series.

Use **Add device** on **Compare** to choose up to four profiles, including
different profiles of one sensor. **Show differences only** compares raw
values, units, evidence classifications and distribution bounds. A dash
indicates a missing value. The URL retains the selection, filter, sensor
and axis. For example, open
`#/compare/ADIS16470~nominal/ADIS16470~band_density?diff=1&view=Accel+Z`.
Select an evidence marker to inspect the source or calculation.

Hover for a crosshair and numerical values. Toggle a channel or reference
in the legend. Use Ctrl + wheel, pinch, or **Zoom in** in the chart menu,
then drag to pan. **Reset zoom** restores the original domain. The
**Low assumption** and **High assumption** lines on supported Allan plots
use the optimistic and pessimistic white noise densities. These endpoints
describe engineering sensitivity, not statistical confidence.

SVG and PNG capture the displayed figure. CSV and JSON arrays export all
points in the selected channels, including hidden traces and values outside
the current viewport. JSON includes units, seeds, reference assumptions,
conditions and source URLs. Python computes every sample before rendering.
Dense series use bucket minima and maxima for display and recover detail
as you zoom. The full-resolution rate record subtracts stationary truth.
Integrated drift accumulates the rate errors without attitude or navigation
corrections. The single-sided FFT uses the first 64 centered rate residuals.
The native white reference uses the configured rate density.
The simulation uses a stationary input at standard gravity, seed 117 for
device draws and a fixed measurement seed per device. Overlapping cluster
lengths extend to one sixteenth of the record. Record duration varies with
output rate. Short records cannot establish long-term bias stability.

Spectra use mean-removed Welch segments of 256 or 1,024 samples with
50% overlap. Exports retain every bin. Log axes omit nonpositive coordinates.
One-sided ASD is the square root of PSD. For ideal white noise, the
one-sided ASD is √2 times the simulator density at interior bins. Check the manufacturer's
density convention before comparing. Display labels are rounded, while exported samples preserve
float64 precision. Full-scale residuals isolate the single-axis cubic term before
clipping. The browser renders SVG without Matplotlib.

### Supplementary research

Open **Supplementary research** above a device’s references to inspect
reported values, units, conditions and source revisions. Use **Export research
evidence** for the original arrays, nulls and source metadata. These records
are separate from the active profile. An archive index match alone does
not establish successful replay. The [research register](../research/evidence/README.md)
also covers historical variants without active profiles.

### Model coverage and datasheet fits

See the [profile coverage audit and figure study](../research/allan/README.md)
for the full term inventory, digitization procedure and fit scores.
On supported Analog Devices and SBG Pulse pages, diamonds trace the published figure.
Use **Toggle experimental fit** to overlay a separate stationary model.
The [long-term study](../research/allan/README.md#testing-long-term-growth)
also compares flicker plus wandering bias against stationary drift.
Magenta shows the walk candidate and simulation median inside figure support
on baselines passing the study screen. Use **Error contributions and reference data**
for the stationary alternative and candidate components. **Download figure study**
includes both configurations, scores and simulation quantiles.
Downloads of experimental profiles are separate from catalog exports.
The homepage compares X-axis analytical predictions for ADIS16470,
the original Pulse-40 and HG5700BA01. All three baselines include white
noise and stationary drift. ADIS16470 also includes finite-band flicker.
The original Pulse-40 uses assumed noise inputs. Pulse-40 V2 and Pulse-80
omit bias dynamics in their baselines. The plotted time ranges describe
the models, not verified hardware performance. **Compare these sensors**
opens the same profiles and sensor channel. The synthetic example remains
in Methodology.

### Reading the multiscale Allan plots

When axis inputs agree, one axis represents the model. Use **Chart options**
to inspect separate draws and original figure points. If specifications or
model inputs vary, the axis selector stays visible. The default shows X-axis gyroscope
Allan deviation. **All axes** keeps separate simulations and consolidates
identical predictions within each profile. **Chart options** lets you switch
to Allan variance in squared rate units or isolate the native simulation.
**Simulation details** lists the sampling and averaging limits.
The default figure uses three sources.

- **Solid** shows the actual seeded measurement record including configured
  output processing. Cluster starts advance by one native sample.

- **Dashed** gives the continuous-time additive expectation from sections
  4 and 6 of the paper. White noise, stationary or wandering bias and
  individual finite-band terms contribute independent variances. The
  square root is taken after summation. The flicker total already includes
  its individual components. Constant startup error cancels.

- **Dots** give the median of 21 independent additive simulations at each
  block scale. **Error contributions and reference data** includes the 10th and 90th
  percentiles across runs. These describe finite-record scatter. No
  confidence interval or effective degrees of freedom is inferred.

The analytical grid starts at the native period and reaches 36,000 s
for the current catalog. This common comparison window covers ten times
the longest configured stationary time scale. It expands if a future
profile requires more than that for 128 sample intervals, ten decay times
or ten times the continuous white noise and random walk intersection.
The plotted time span makes no claim about manufacturer test duration.

The independent ensembles retain the original short scales and extend
to at least 10,000 s of averaging time, or further for slower dynamics.
The empirical end rounds up to a realizable block multiple. Peak and local minimum labels
use grid points. Dominance changes use log interpolation between adjacent
points. A local minimum alone cannot establish a bias-instability coefficient.

Each scale has 1,024 equal blocks. An overlapping pair advances one block
and averages at most 64 blocks per side. This leaves at least 16 complete
averaging intervals. Overlapping differences share information. The
number of differences per realization is 1,025 minus twice the cluster
size in blocks. The exported JSON includes both the block size in native
samples and the cluster size in blocks, plus durations, seeds, version,
quantiles, settings and evidence.

For the linear Gaussian model, the block generator propagates the last
state and the sum of post-update states jointly. Doubling a block with
transition A and innovation covariance Q gives transition A² and
covariance AQAᵀ + Q. Dividing the sum by block length preserves the
dependence of the mean on the next starting state. White covariance
scales inversely with block duration. Each scale starts a fresh ensemble.
The dots do not form a continuous trajectory. Continuous predictions
can differ from sampled block statistics near the native interval.

Both extended products describe additive processes upstream of output
clipping and quantization. They cannot establish the behavior of a
saturated channel, undocumented filtering or physical hardware. Profiles
without additive terms have no ensemble. The light build skips simulations.

The builder caches reduced ensembles under `artifacts/allan-cache/`.
Keys include the configuration, period, seed, generator and package source
digests, settings and NumPy version. Deleting the cache forces regeneration.

### Check the offline interface

After generating the default catalog, optionally run
`PYTHONPATH=.:src python tests/catalog_browser.py --channel chrome`
with Playwright for Python and Chrome installed. Omit the channel to use
Playwright's Chromium. The check disables network access, navigates profiles,
exercises downloads and checks the mobile page width.

### Regenerate after changes

After editing a profile or catalog declaration, rerun the same command
from an editable checkout. It reads the catalog, source checks and
available numerical results locally. The comparison and index pick up
new devices automatically. The slider study includes devices that share
the GS520 controls and declare a uses-estimate relationship to it.
Optional Cat assembly details live in `examples/cat_specs.py`.
The full `python -m scripts.ci all` run generates the same page. GitHub
Actions uploads it as `imu-catalog` from the Python 3.12 job. A clean
checkout builds the page without saved numerical results.
Opening an external reference requires internet access.

Run `python examples/qualify_catalog.py` before building the browser
to include per-profile numerical evidence. The browser builder checks
the device, profile, period and resolved configuration before embedding
a run. Expand **Simulation settings and qualification** to inspect the
summary and download its JSON. Missing or incompatible results are
marked unavailable. Share the generated folder or use the standalone build.

The browser displays and exports seed 117 for a
stochastic selection. Load a downloaded JSON file with
`load_profile_document(path)`. The [qualification guide](../examples/imu_profiles/qualification.md)
explains the limits of each comparison.

## Paper and offline methodology

Open `#/methodology` for the signal path and eight interactive experiments.
The build embeds compressed datasets produced by
`examples/catalog_experiments.py`. Controls select reproducible Python
results. Expand **Figure data and controls** to download the selected
example, including its settings, units and paper section.

The HG5700 family photograph comes from Honeywell brochure
N61-2474-000-001 (June 2021), page 1. The catalog embeds the original
JPEG with a link to the source. The illustration represents the family
and does not identify an ordering suffix.

The methodology guide contains selected passages from
[the mathematical specification](imu_error_model.tex). The catalog renders
the equations as native MathML. The paper describes non-overlapping Allan
estimates in section 6.1. The catalog requests overlapping estimates from
the same Python analysis API. The number of contributing pairs differs.

A normal `python -m scripts.ci catalog` build uses the checked-in guide.
To include the PDF, run `python scripts/build_docs.py` first. The builder
embeds a current `docs/artifacts/imu_error_model.pdf` and otherwise links
to the LaTeX source. The documentation job builds the PDF before the
catalog. Standalone files link to archived hardware documents because
they travel without the local source PDF directory.

After changing the paper, style file or bibliography, rebuild the PDFs,
then run `python scripts/catalog_paper.py` with Pandoc 3 on PATH. This reads
the LaTeX syntax tree, resolves equation numbers from the compiled auxiliary
file and renders citations from the paper bibliography. Review and commit
`examples/catalog_paper.html` with the source changes. A test checks the
source digest. The PDF contains the complete derivations, figures, tables
and references.
