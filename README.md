# IMU Error Model

Composable stochastic and parametric error models for synthetic IMU increments.
The package receives truth orientation and truth velocity excluding gravity;
it returns imperfect accelerometer `delta_v` and gyroscope `delta_theta` over
each sample interval.

## Choose a package

| Package | Use it for | Import |
| --- | --- | --- |
| [imu-error-model](packages/imu-error-model/README.md) | Simulation, noise analysis, measurement plugins and 15 bundled examples | `imu_error_model` |
| [imu-catalog](packages/imu-catalog/README.md) | Searching hardware, selecting profiles, inspecting evidence and registering providers | `imu_catalog` |

Install the simulator alone from this checkout with
`python -m pip install -e packages/imu-error-model`. For the catalog,
install both local projects together.

```sh
python -m pip install -e packages/imu-error-model -e packages/imu-catalog
```

The catalog builds on the simulator. Use `device.resolve().config`
to pass a catalog configuration directly to `ImuModel`. Research, the paper
and the offline site build live alongside the packages. The repository
root coordinates development and has no installable project of its own.

The canonical measurement frame is the body frame at the beginning of the
interval. The orientation input is `R_world_from_body`, a proper 3x3 rotation
matrix. The model does not calculate gravity, dynamics, reconstruction, or
state estimation.

## First measurement

For a stationary, level sensor in a Z-up world, the input velocity
excludes gravity. Integrate the upward specific force for 10 ms.

```python
import numpy as np
from imu_error_model import ImuModel

model = ImuModel()  # No errors by default.
model.measure(0.0, np.zeros(3), np.eye(3))  # Establish the baseline.
raw = model.measure(0.01, np.array([0.0, 0.0, 0.0980665]), np.eye(3))
sample = raw.to_si(model.config)
np.testing.assert_allclose(sample.acceleration, [0, 0, 9.80665])
np.testing.assert_allclose(sample.angular_rate, [0, 0, 0])
```

For simulated hardware, construct `ImuModel(load_example_profile("ADIS16470").config)`
after importing `load_example_profile` from `imu_error_model`. Use the profile's
`sample_period_s` for native timing. Decode each raw output exactly once.
The decoder removes both output multipliers and preserves physical sensor
errors. For a new trajectory call `model.reset()`.

Use the [datasheet conversion example](examples/imu_profiles/README.md#convert-a-datasheet-estimate)
to check gain, noise and full-scale units. See [measurement contract v1](docs/measurement-v1.md) for moving inputs,
estimator integration and checking an alternative implementation.

## Explore sensor families

The [device catalog](docs/catalog.md) supports search, comparison and
third-party profile providers. For researched estimates use
`from imu_catalog import catalog` and select a device and profile.
The simulator's `load_example_profile` continues to load its original
examples. A shared part number can have different parameters in the two
collections. Installing the catalog leaves existing simulations unchanged.

```python
from imu_catalog import catalog

print(catalog.manufacturers())
print([f.name for f in catalog.manufacturer("Honeywell").families])
for row in catalog.offerings(model="ADIS16470"):
    print(row.profile, row.white_noise_only, row.gyro_noise_deg_s_sqrt_hz)
device = catalog["trimble_gs520"]
noise = device.default_characterization.gyroscope.white_noise_density
print(noise.unit, noise.distribution, noise.evidence.kind)
model = device.create("nominal", gyro_noise=0.015)
```

With the [development dependencies](#development-and-ci) installed, run
`python -m scripts.ci catalog` and open `artifacts/catalog.html`
to search by part number, compare profiles and download a runnable JSON
profile. Keep the generated `artifacts/catalog-data/` folder beside the HTML
for offline charts. Browse a manufacturer or family to compare selected noise models.
Each device page includes specifications, plots and dated references.
Choose **Compare** to overlay up to four profiles on shared axes.

**Which model is selected?** On supported devices, **Recommended ·
25 °C fit** reproduces the manufacturer's Allan curves. The catalog uses
that same configuration for the analytical prediction, simulated samples,
accumulated error and profile JSON. Select **Specification-based** for
the original inputs. Extended scenarios are separate sensitivity tests.
A fit interval describes Allan averaging time. Physical accuracy over an
elapsed run remains unverified.

Use the exported JSON in Python to run the selected configuration.
The package's original `resolve("nominal")` call remains reproducible.

```python
from imu_error_model import load_profile_document

selected = load_profile_document("ADIS16475-1-figure_fit.json")
config = selected.config
```

Use `--light` for a quick analytical preview or
`--full` for longer records. Rerun the command after extending the catalog. See [profile discovery](docs/catalog.md#find-a-runnable-profile)
and [numerical qualification](examples/imu_profiles/qualification.md).

The [ingestion guide](research/README.md#from-a-family-to-an-offline-page)
follows a family through source recovery, transcription, SI conversion,
model comparison and offline publication. Run `python -m research --check`
to verify the built-in offerings before rendering. For one example, use
`python -m research ADIS16470 --flow` to see the exact source readings,
time limits, opt-in comparisons and resolved model. To find shared inputs,
run `python -m research ADIS16475-1 --sensor accel`. To save all reviewed
models, original readings, curves and schemas in one [offline bundle](research/README.md#reviewed-evidence-bundle),
run `python -m research --bundle`.
Use `python -m research sbg_pulse_40 --pair` to export one model with its
optional long-run comparison and original sources. The
[archive work list](research/README.md#archive-work-list) identifies missing
or partial backups by edition.

Before choosing a model for a time interval, check the
[review by time scale](examples/imu_profiles/scale-review.md) and
[request an evidence check in Python](docs/catalog.md#check-evidence-for-a-requested-time).
A match at a particular averaging time does not validate accumulated
error over a run of that length. Direct creation and parameter overrides
do not enforce these checks.

Use the [model guide](docs/catalog.md#choose-a-model-and-check-its-limits)
to compare the selected configuration with a slow-drift sensitivity
and isolate startup uncertainty. The [prediction review](research/allan/docs/prediction.md)
checks both underprediction and overprediction on withheld Allan readings.

[Extend the catalog](docs/catalog.md#extend-the-catalog) with local YAML or JSON
packages and explicitly selected Python plugins. Try the data-only example
with `python -m scripts.ci catalog --include examples/catalog_plugin/lab_imu`.

The [Trimble Earthworks study](examples/imu_profiles/trimble.md) includes
the GS510, GS520 and EC520, offline sensitivity controls, seeded parameter
sampling and reproducible stationary measurements. These opt-in candidates
are in the `research` category.

## Analyze a stationary recording

The numerical API uses NumPy. Install the optional plotting extra from
this checkout to visualize recorded or simulated data.

```bash
python -m pip install -e "packages/imu-error-model[plot]"
python examples/rate_analysis.py
```

The example saves a simulated three-axis GS520 chart to
`artifacts/gs520-gyro.png`. For your own uniformly sampled record, pass
rates shaped `(N,)` or `(N, channels)` and the period in seconds. Keep
accelerometer and gyro units separate. For model output, skip the initial
zero-duration sample and use `output.to_si(model.config).angular_rate`
or `.acceleration`. Check for gaps before analyzing logged data.

```python
import numpy as np
from imu_error_model.analysis import analyze_rates
from imu_error_model.plot import plot_analysis

# Replace these 100 Hz synthetic rates with your own N x 3 array in rad/s.
gyro = np.random.default_rng(42).normal(0, 0.002, (32768, 3))
result = analyze_rates(gyro, sample_period=0.01, overlapping=True)
print(result.mean, result.std, result.rms)
print(result.tau_s, result.pair_count)
print(result.allan_variance, result.allan_deviation)
print(np.rad2deg(result.random_walk_per_sqrt_hour))  # degrees/√h
fig = plot_analysis(result, unit="rad/s", title="Gyroscope")
fig.savefig("gyro.png", bbox_inches="tight")
```

Use `plot_analysis(result, unit="rad/s", spectrum="asd")` to display the
one-sided amplitude spectral density in the third panel. The same values
are available as `result.amplitude_spectral_density`.

For Allan curves alone, `allan_variance` and `allan_deviation` from
`imu_error_model.analysis` return `(tau_s, values)`. Set `cluster_sizes=[1, 10, 100]`
to request specific averaging lengths in samples. By default, pairs advance
one cluster. Set `overlapping=True` for a one-sample stride. Pair counts
are useful at long averaging times where data is scarce. Overlapping pairs
share samples and cannot be counted as independent observations.

- `white_noise_density` estimates deviation times √τ at each τ. Interpret
  it and the corresponding ARW or VRW only where deviation has slope −½
  on log-log axes. A curve minimum alone cannot establish bias instability.

- `frequency_hz` and `psd` contain a one-sided Welch spectrum in squared
  rate units per Hz. The default segment length is the smaller of 1024 and
  the record length. Each segment is demeaned and Hann-windowed with
  half overlap. For ideal white noise the interior PSD is twice the square
  of the package density. The log plot omits DC.

- The returned Matplotlib figure belongs to the caller. Use `plt.show()`
  interactively or `plt.close(fig)` after saving in a batch.

## Extension contract

See the [plugin guide](docs/plugins.md) for a runnable example of each contract.

Choose the extension point by what the provider supplies.

| Input | Contract | Use |
|---|---|---|
| Validated profiles for the standard `ImuModel` | [`imu_catalog.providers.v1`](docs/catalog.md#install-a-trusted-provider) | Discover devices, generate plots, export configurations |
| An independent measurement implementation | [`imu_error_model.models.v1`](docs/catalog.md#install-a-measurement-model) | Create a stateful model that consumes truth and reports IMU increments |
| Searchable custom implementation | [Both entry points](docs/plugins.md#list-an-independent-implementation-in-the-catalog) | Provide an independent model, source links and an optional simulated Allan curve |

Neither entry point is required to use `ImuModel` directly.

Alternate implementations satisfy `ImuModelProtocol` through structural typing.
They implement `reset()` and the following signature.

```text
measure(timestamp, velocity_without_gravity, orientation_world_from_body,
        temperature_celsius=None) -> ImuOutput
```

`ImuModelProtocol` is also runtime-checkable with `isinstance`; that check only
confirms that `reset` and `measure` attributes exist. Use Pyright or another
static type checker to validate their signatures.

The first call establishes the interval baseline and returns zero increments.
Subsequent calls require strictly increasing timestamps in seconds. Truth
velocity is a 3-vector in m/s, orientation is a proper `R_world_from_body`
rotation matrix, and `temperature_celsius` is an optional temperature in
degrees Celsius (°C). `None` means temperature is unavailable and disables
thermal corrections for that sample. The default thermal reference is 25 °C,
exposed as `DEFAULT_REFERENCE_TEMPERATURE_C`. `AxisConfig` noise
densities are continuous-time rate densities: accelerometer values use
m/s²/sqrt(Hz), gyroscope values use rad/s/sqrt(Hz). If supplied,
`noise_covariance` is the 3x3 covariance of the corresponding continuous-time
rate noise and must be positive semidefinite.

After decoding, `ImuOutput.delta_v` is a body-frame velocity increment in m/s, and
`ImuOutput.delta_theta` is a body-frame rotation vector in radians. Both use
the body axes at `start_time`; neither is expressed in world axes. To convert
an increment to world axes, multiply it by the supplied
`R_world_from_body` orientation at the interval start. Each output carries its
sampled interval as `start_time` and `end_time`; `dt` is derived from those
timestamps. The derived `acceleration` and `angular_rate` properties are also
body-frame quantities.

## Checkpointing and resume

`ImuModel` can pause and resume a stochastic run without changing the next
sample. `snapshot()` returns a validated `ImuModelCheckpoint` containing the
configuration, NumPy generator state, reset-level errors, persistent bias and
flicker states, misalignment, and the previous truth sample. Use
`save_checkpoint(path)` for an indented JSON file, or restore in memory with
`ImuModel.from_checkpoint(checkpoint)`:

```python
model.save_checkpoint("run-checkpoint.json")
resumed = ImuModel.load_checkpoint("run-checkpoint.json")
```

The checkpoint is taken between completed `measure()` calls and resumes the
same model implementation. `ImuModel` exposes a format-specific
`checkpoint_codec` whose byte boundary can be used for wire transport:

```python
payload = model.checkpoint_codec.encode(model.snapshot())
checkpoint = model.checkpoint_codec.decode(payload)
resumed = ImuModel.from_checkpoint(checkpoint)
```

The built-in codec uses validated UTF-8 JSON rather than pickle, with an
explicit schema version and model identifier. The generic
`CheckpointableImuModelProtocol` does not require JSON, Pydantic, or disk I/O;
another model can use a different checkpoint type and codec. Models that expose
the codec through `SerializableCheckpointableImuModelProtocol` provide a typed
byte-transport capability. The built-in checkpoint path supports
`LinearThermalModel`; custom thermal models need their own persistence contract.
Checkpoint files are written atomically. `save_checkpoint(..., codec=custom_codec)`
and `load_checkpoint(..., codec=custom_codec)` can use another typed byte codec
that produces and consumes the same `ImuModelCheckpoint` state.
Consumers that only need measurement can continue to depend on
`ImuModelProtocol`.

JSON profiles can be loaded with `load_profile()` or created with
`save_profile()`. The same `load_profile()` helper also loads JSONC, YAML, and YML
profiles based on their extension, returning a validated `ImuConfig` in all
cases. Use `load_profile_document()` when profile provenance metadata is needed.
Test-only JSON profile fixtures are in `tests/profiles/`.

Hardware-oriented best-effort estimates are bundled with the wheel as versioned
package resources. Use `list_example_profiles()` and `load_example_profile()`;
see the [profile examples guide](examples/imu_profiles/README.md) for loading
and interpreting those notional estimates. They are documentation/examples only
and are not package defaults or runtime configuration. Every numeric value is a notional, approximate estimate
derived from public datasheets or other cited source material; none is
authoritative. These profiles are not vendor specifications, certification
results, or performance guarantees. The
`load_example_profile()` maps their profile documents into the current model
while retaining metadata, sample period, a logical package-resource identifier,
and structured source metadata.
Use `list_example_profile_categories()` to discover categories and
`list_example_profiles(None)` to list every packaged profile using fully
qualified, directly loadable names. The default `list_example_profiles()` call
continues to list hardware estimates.
Each hardware profile also stores structured provenance in
`metadata.sources`, with a public URL and the date on which that source was
reviewed. `load_profile_document()` returns this metadata as typed
`ProfileMetadata` and `ProfileSource` models. These dates are provenance review
dates, not asserted publication dates. The links identify the evidence used to choose approximate parameters;
they do not turn the profiles into vendor specifications or certified models.

For deterministic tests and demonstrations, `load_noiseless_profile()` returns
the packaged zero-error baseline. It is intentionally separate from the
hardware-estimate profiles.

The built-in model supports independent white noise, correlated 3-axis noise
covariance, turn-on bias, independent random-walk and Gauss–Markov biases, a finite-band
flicker-bias approximation, fixed run-level misalignment, scale factor,
nonlinearity, thermal bias/noise coefficients, clipping, and quantization. Scale
factor, turn-on bias standard deviation, in-run bias standard deviation, and
quantization step may be scalar values broadcast to all three axes or explicit
three-axis values. Use `misalignment_covariance` for anisotropic reset
misalignment; `misalignment_std` remains the isotropic shortcut. More
elaborate thermal behavior can be supplied by implementing `ThermalModel`.
Thermal models bind their `AxisConfig` once when constructed and expose
`evaluate(temperature_celsius: float) -> ThermalState`; the per-sample
interface receives only the current temperature in °C. The built-in
`LinearThermalModel(config)` follows this contract.
For a temperature difference ΔT from the channel reference, bias changes by
`thermal_bias_coefficient` × ΔT + `thermal_bias_quadratic_coefficient` × ΔT².
Each coefficient accepts a finite scalar or an XYZ vector. Use m/s² per °C²
for accelerometer curvature and rad/s per °C² for gyroscope curvature. The
quadratic term defaults to zero. For example, the following illustrative
configuration gives +0.003 rad/s at both 15 °C and 35 °C on gyro X.

```python
from imu_error_model import AxisConfig, ImuConfig

config = ImuConfig(
    gyroscope=AxisConfig(thermal_bias_quadratic_coefficient=(3e-5, 0, 0))
)
```

Supply `temperature_celsius` to each measurement. An omitted temperature
disables all thermal terms for that sample. Bias curvature is independent
of input nonlinearity and introduces no thermal lag or hysteresis.

At model construction, immutable configuration vectors and covariance matrices
are compiled into cached read-only NumPy arrays for reuse on the sampling hot
path; temperature-dependent states and timestep-dependent transitions remain
dynamic.

For either channel, `nonlinear_factor` is the fractional gain error at
full scale. The model multiplies the scaled rate by
`1 + nonlinear_factor * ||input / measurement_range||²`. A nonzero
coefficient requires a positive range, even with `apply_clipping=False`.
The gain is shared across axes. For example, inputs `(3, 4, 0)` and
`(5, 0, 0)` have the same gain. A full-scale percentage alone does not
establish a per-axis response curve or a bound for mixed-axis inputs.
At 1 g on the ±40 g ADIS16470 estimate, this term adds 9.375 ppm.

For signed calibration data, use the optional `AxisCalibration` block.
This synthetic example uses a 200 ppm run-to-run gain spread, a 50 µrad
increase in the X–Y angle and a quadratic response on X.

```python
from imu_error_model import AxisCalibration, AxisConfig

channel = AxisConfig(
    measurement_range=40.0,  # m/s² for acceleration
    calibration=AxisCalibration(
        scale_factor_std=200e-6,
        nonorthogonality_rad=(50e-6, 0, 0),
        quadratic_factor=(0.001, 0, 0),
    ),
)
```

Each reset adds an independent zero-mean Gaussian gain draw per axis to
the fixed scale error. Checkpoints preserve those draws. The response
multiplier on each scaled axis is `1 + q*x + c*x²`, with signed input
`x = rate / measurement_range` and coefficients `quadratic_factor` and
`cubic_factor`. Choose this response or the shared radial law. After rigid
rotation the sensor projects onto unit axes with signed departures from
90° in XY, XZ, YZ order. Positive values widen the angle.

Pass `nominal_acceleration` (m/s²) or `nominal_angular_rate` (rad/s) to
`characterize_imu_error_process` to include the input-dependent gain
contribution in marginal covariance. Both inputs default to zero. This
calculation holds the rigid rotation at identity and omits clipping.

Clipping acts on individual rate components before quantization. Rounding
can therefore exceed a limit by up to half a step. Both increments and
their rate properties retain the product of channel and global output
scales. Divide by that product to recover SI values.

Configuration loading accepts plain mappings, streams, and extension-selected
files:

```python
config = config_from_mapping({"accelerometer": {"white_noise_density": 0.1}})
config = load_profile_stream(stream, format="yaml")  # text or binary stream
config = load_profile("profile.jsonc")  # .json, .jsonc, .yaml, .yml
```

JSON is the default stream format; YAML and JSONC require the explicit format
when a stream has no filename extension.

For estimator covariance work, `characterize_imu_error_process()` provides a
pure, deterministic description without sampling or mutating an `ImuModel`:

```python
noise = characterize_imu_error_process(
    imu_config,
    dt=imu_output.dt,
    process_age_at_interval_start_s=process_age_s,
    temperature_celsius=imu_output.temperature_celsius,
)
```

The result exposes continuous white-noise covariance, direct increment
covariance, exact persistent-state transitions and process covariance, reset,
start, and end priors, and conditional versus marginal increment covariance. It
also exposes the increment–state-process cross covariance needed by an exact
augmented filter. Use the direct covariance for fresh sensor noise, propagate
the full persistent state when modeling all configured blocks, and preserve the
returned cross covariance when injecting state process noise separately.
The marginal covariance includes the persistent prior and is a correlated-in-time
uncertainty envelope, not fresh independent noise for every sample. The six-dimensional ordering is
`[delta_v_x, delta_v_y, delta_v_z, delta_theta_x, delta_theta_y, delta_theta_z]`.

## Development and CI

Install the development tools and run the same task runner used by GitHub:

```bash
python3 -m pip install -e "packages/imu-error-model[dev]" -e "packages/imu-catalog[dev]"
python3 scripts/ci.py test
python3 scripts/ci.py coverage
python3 scripts/ci.py lint
python3 scripts/ci.py format
python3 scripts/ci.py typecheck
python3 scripts/ci.py build
python3 scripts/ci.py package
python3 scripts/ci.py docs --build
```

The documentation task builds both `docs/imu_error_model.tex` and the visual
companion `docs/imu_profile_showcase.tex`. To regenerate the showcase figures
and then build both PDFs in one step, run:

```bash
python3 scripts/build_docs.py
```

The helper assumes the development dependencies and a local LaTeX installation
(`latexmk` or `pdflatex`) are available. Outputs are written under
`docs/artifacts/`.

The simulator uses `setuptools-scm` to derive its version from Git tags
such as `v0.1.4`. Build from a checkout with full history and tags or from
a published source distribution. Between releases, simulator builds carry a
development version. The catalog declares its version in
`packages/imu-catalog/pyproject.toml`.

Publishing selects one distribution by matching its build metadata to
`v<version>` for the simulator or `imu-catalog-v<version>` for the catalog.
Release a compatible simulator before releasing a catalog that requires it.

`scripts/ci.py package` builds both wheels and the three plugin examples,
checks their resources and runs installation checks outside the source paths.
`scripts/ci.py all` runs Ruff linting, Pyright type checking, Markdown checks,
regression tests, coverage, catalog generation, distribution builds, and the isolated wheel smoke
test.
`scripts/ci.py format` is the canonical auto-fix command: it runs Ruff's
autofixes and formatter, then inserts the repository's required `####` scope
markers. Ruff has no native extension point for project-specific marker rules,
so the marker fixer is intentionally chained after Ruff. It also normalizes
Markdown trailing whitespace, final newlines, heading/list spacing, and blank
lines without rewriting fenced code contents.
`scripts/ci.py markdown` checks that local Markdown links are relative and resolve,
that nested Markdown files are linked, and that source-document references do
not enter the public documentation. Markdown and source comments must never
encode links or paths to gitignored source material. Profile notes in
`examples/imu_profiles` can cite external HTTPS evidence. The check rejects local source-material paths and provenance
strings that could disclose excluded documents.
The GitHub workflow calls this runner on Python 3.11 and 3.12 and uploads the
wheel, source distribution, and generated documentation artifacts.

The `Publish to PyPI` workflow uses the repository's `pypi` environment.
Each distribution needs its own trusted publisher entry before its first
release.

To regenerate the standard Allan-deviation analysis set, install the development
dependencies and run:

```bash
python3 -m pip install -e "packages/imu-error-model[dev]" -e "packages/imu-catalog[dev]"
python3 scripts/ci.py allan
```

This regenerates `artifacts/allan/` for all hardware profiles plus the two
short-correlation test fixtures. Use `--duration` and `--points` to change the
record length or plot density.

For polished storefront-oriented charts, run:

```bash
python3 scripts/ci.py showcase
```

This writes paired PNG/SVG assets under `artifacts/showcase/`:

- `hero-allan-ladder`: representative navigation, tactical, and consumer
  Allan-deviation curves.

- `error-anatomy-allan`: white noise, Gauss–Markov bias, finite-band flicker,
  and combined Allan signatures.

- `reconstruction-drift`: long-term position and attitude drift from identical
  truth motion.

- `measurement-time-series`: truth rates compared with sampled imperfect rates
  and their residual errors.

- `thermal-trends`: thermal-only accelerometer and gyroscope error trends.

Use `--allan-duration`, `--reconstruction-duration`, and
`--temperature-points` to control generation time and density. The assets are
notional showcase renderings, not vendor performance claims.

To regenerate the complete analysis bundle in one step:

```bash
python3 scripts/ci.py analysis
```

This combines the standard Allan-deviation plots and all showcase plots. Normal
`pytest` intentionally does not generate files
or require Matplotlib; the explicit analysis task owns generated artifacts.

## Analysis example

To compare dead-reckoning drift across all hardware-estimate profiles:

```bash
python3 -m examples.dead_reckoning --duration 10
```

This reconstructs position, velocity, and attitude from the model's `delta_v`
and `delta_theta` outputs and writes a CSV summary. It is deliberately kept
outside the core package; filters such as an MEKF belong in a separate
estimation project.

For rate samples in Python, `imu_error_model.analysis.allan_variance` and
`allan_deviation` return named tuples. Read `tau_s` and either `variance` or
`deviation`, or unpack the two arrays as before.

For datasheet-oriented noise characterization, generate Allan-deviation data
and charts across the same estimate profiles:

```bash
python3 -m pip install -e "packages/imu-error-model[dev]" -e "packages/imu-catalog[dev]"
python3 scripts/ci.py allan
```

This writes `artifacts/allan/allan_deviation.csv` plus accelerometer and
gyroscope PNG charts. The τ range can be controlled explicitly:

```bash
python3 -m examples.allan_variance --duration 1000 \
  --tau-min-s 0.01 --tau-max-s 250 --points 32
```

To visualize the finite-band flicker fixture as well:

```bash
python3 -m examples.allan_variance --duration 100 \
  --profile tests/profiles/test/flicker-band.json
```

The generated charts are analysis artifacts, not package runtime outputs. A
record should be several times longer than the largest τ of interest; a
120-second run cannot establish the long-term behavior of profiles with
250–3600-second bias correlation times. For the first-order Gauss–Markov model,
expect a short-time positive slope, a turnover near the correlation time, and
eventual averaging-down at long τ. A true bias-instability plateau would
require a different stochastic process. The model also supports a finite-band
flicker-bias approximation through `flicker_bias_std`,
`flicker_min_correlation_time`, `flicker_max_correlation_time`, and
`flicker_components`. It is calibrated to the requested Allan-deviation level
near the geometric-center τ of that band.

### Allan-variance meaning of the stochastic terms

The stochastic parameters are rate-domain parameters. With sample period
`dt`, `white_noise_density = N` produces independent rate samples with
standard deviation `N / sqrt(dt)`. Under the estimator used by the analysis
scripts, its short-time Allan deviation is therefore approximately

```text
sigma_A(tau) = N / sqrt(tau)
```

For a stationary Gauss–Markov bias with stationary standard deviation
`bias_std = sigma_b` and correlation time `T`, the continuous-time reference
curve below is the scalar per-axis case. A three-axis `bias_std` applies the
same process independently with its corresponding per-axis variance.

```text
sigma_A²(tau) = sigma_b² [
    2 T / tau
    - (T / tau)² (3 - 4 exp(-tau/T) + exp(-2 tau/T))
]
```

It rises with an approximately `+1/2` log-log slope at short averaging times,
turns over near `T`, and falls with an approximately `-1/2` slope at long
averaging times. If `bias_correlation_time` is omitted, `bias_std` instead
specifies the random-walk driving scale; that process has the expected
longer-term `+1/2` Allan slope rather than a stationary knee.

Use `bias_random_walk_density` to add a separate wandering bias alongside
stationary drift. Supply a nonnegative scalar or XYZ vector in (rad/s)/√s
for gyros or (m/s²)/√s for accelerometers. The new walk starts at zero.
When both fields are nonzero, supply `bias_correlation_time` so that
`bias_std` unambiguously denotes stationary spread. Existing configurations
without the new field keep their original meaning and seeded draw order.

```python
from imu_error_model import AxisConfig, ImuConfig

# Synthetic gyroscope used in the catalog's averaging-time demonstration.
reference = ImuConfig(gyroscope=AxisConfig(
    white_noise_density=0.004, turn_on_bias_std=0.01,
    bias_std=0.002, bias_correlation_time=4.0,
    bias_random_walk_density=0.00055,
    flicker_bias_std=0.002, flicker_min_correlation_time=0.05,
    flicker_max_correlation_time=80.0, apply_clipping=False,
))
```

The [catalog experiment](examples/catalog/experiments.py) uses 16 Hz,
seed 81 and 4,096 seconds of stationary input. The constant startup draw
cancels in adjacent averages. Deterministic distortion, clipping and
rounding are disabled to isolate the additive processes. For estimator
integration use the full state matrices and `state_block_labels`.
The original `in_run_bias` block and the new `bias_random_walk` block
have independent innovations and both enter the measured rate.

The finite-band flicker model is a practical datasheet-matching approximation,
not an infinite-band 1/f generator. It sums `flicker_components` independent
Gauss–Markov processes whose correlation times are logarithmically spaced from
`flicker_min_correlation_time` to `flicker_max_correlation_time`. The
`flicker_bias_std` value is the target Allan deviation at the geometric-center
averaging time

```text
tau_center = sqrt(flicker_min_correlation_time
                  * flicker_max_correlation_time)
```

The result is a finite plateau-like region with roll-off outside the selected
band. More components make the approximation smoother; they do not extend the
physical validity range beyond the configured correlation-time bounds.
Independent process contributions add in Allan variance, while finite records
and random seeds introduce normal Monte Carlo variation around these reference
curves. Use `python3 scripts/ci.py analysis` to regenerate the parity fixtures,
Allan charts, and showcase plots together.
