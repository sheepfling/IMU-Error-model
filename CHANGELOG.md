# Changelog

## Unreleased

- Split the simulator and hardware catalog into separately installable
  distributions. Keep `ImuModel`, `ImuConfig`, measurement plugins and
  the original examples in `imu_error_model`. Import `catalog` and
  provider types from `imu_catalog`. Register device providers under
  `imu_catalog.providers.v1`. See the [installation guide](README.md#choose-a-package)
  and [plugin examples](docs/plugins.md).

- Compare the selected hardware profile and a separate slow-drift case
  with [model_guide](docs/catalog.md#choose-a-model-and-check-its-limits).
  Show where the primary readings agree and how independent startup
  uncertainty affects accumulated error. Add a reproducible
  [forecast review](research/allan/docs/prediction.md) with time and
  source exclusions. Existing hardware configurations are unchanged.

- Add a [review by time scale](examples/imu_profiles/scale-review.md) for
  each offering. Trace noise inputs to source values, compare model
  predictions with reported Allan curves and check elapsed run evidence
  separately. The optional `resolve_for_horizon` interface can warn or
  reject unsupported requests. The offline catalog shows manufacturer
  readings on the homepage and identifies simulated projections on
  device pages.

- Add integrated perception sensors, component links and separate Livox
  assembly fits. Compare Xsens MTi-630 white noise with digitized study curves.

- Share device presentation across built-in and external catalogs.
  Bind notes to reviewed profiles and drawings to inspected editions.

- Load local data packages and opt-in Python providers in isolated catalogs.
  Validate extensions, build offline plots and audit channel coverage.
  Reset omitted optional baseline terms when exporting alternate profiles.

- Add Apple iPhone 4, XR and 13 Pro to family discovery and comparison.
  All three have white noise baselines. XR and 13 Pro also support experimental
  bias walk. Retire `iphone_like` to regression tests. Both showcases now use
  `iphone_xr`, whose nominal profile replaces mean-axis noise and assumed
  drift with per-axis white noise.

- Support independent bias diffusion alongside stationary drift and
  finite-band flicker. Include the walk in checkpoints, covariance and
  Allan analysis. Demonstrate the combined processes with a synthetic
  gyro in Methodology.

- Add optional per-axis quadratic thermal bias, with six experimental
  profile exports from four Analog Devices figures. Existing profiles
  retain their zero-curvature behavior.

- Discover typed profile offerings and compare or export them from an
  offline catalog. Add ten isolated walk studies and an axis-specific
  ICM-42688-P density study.

- Revise eight packaged baselines. ICM-42688-P uses XYZ density covariance,
  Pulse-40 V1 follows its firmware 3.x calibration table, five HG1700
  variants share a single combined bias budget per channel, and HG9900
  separates startup and drift inputs. See the
  [baseline reconciliation](examples/imu_profiles/qualification.md#baseline-reconciliation)
  before comparing seeded results across revisions.

- Audit archived references, grade and temperature rows, conversion
  assumptions, Allan deviation and reset statistics across the catalog.

- Analyze recorded or simulated rates with NumPy. Install the optional
  `plot` extra for Allan curves and Welch spectra.

- Add 21 inactive Honeywell MEMS variants with source-unit performance
  tables and separate temperature, lifetime and standard estimates.

- Group five SBG configurations under sbg_pulse. Preserve the Pulse-40 V1
  baseline and expose separate instability and repeatability data,
  document revisions and isolated white-noise estimates.

- Group ADIS16470 under adis1647x and add 19 inactive Analog Devices
  variants with per-axis random walks and typed published performance.
  The ADIS16470 key and its numerical configuration remain unchanged.

- Browse manufacturers, families and sensor technologies across the catalog.
  Resolve model aliases and sourced part numbers with issuer and variant details.

- Validate catalog manifests, dimension-specific estimates, evidence,
  distributions and overrides with Pydantic. Keep device parameter draws
  separate from adjustable slider limits and from measurement noise.

- Discover device families, compare named estimates and construct seeded
  device populations through the public catalog. Add an optional ADIS16470
  noise estimate and a Trimble sensitivity study with an offline explorer.
  Default packaged configurations and hardware selections are unchanged.

- Add SI decoding for both output multipliers and use it throughout the
  examples. Ship inline typing information, trajectory test vectors and
  behavioral checks for alternate IMU implementations.

- Normalize radial accelerometer and gyro nonlinearity by measurement range.
  Nonzero coefficients now require a range. Keep fractional full-scale
  values unchanged. To reproduce an old inverse-square coefficient, multiply
  it by the squared range in the original units. Disable clipping if adding
  a range to a previously unlimited channel.

## 0.1.3 — 2026-07-27

- Ships versioned example profiles in the wheel with resource-based discovery
  and loading helpers.

- Adds a separate packaged `baselines/ideal.yaml` noiseless profile and the
  `load_noiseless_profile()` helper for deterministic tests and demonstrations.

- Resolves packaged profiles by exact path, filename, or unambiguous short name,
  with explicit errors for ambiguous matches.

- Adds versioned JSON checkpoints for exact `ImuModel` pause/resume, including
  RNG, latent process, misalignment, and truth-baseline state, plus a separate
  `CheckpointableImuModelProtocol`.

- Adds a format-neutral checkpoint codec protocol and a validated Pydantic JSON
  codec; alternate models can select another transport representation.

- Adds the pure `characterize_imu_error_process()` API for estimator-facing
  white-noise covariances, persistent-state transitions, elapsed-time priors,
  and conditional versus marginal increment covariances.

- Shares flicker-process calibration between the stateful sampler and the
  stateless characterization path.

- Adds an isolated wheel-install smoke test that checks packaged data and loads
  every shipped example profile without importing from the source tree.

- Derives the package version from Git tags with `setuptools-scm`, so tagged
  builds such as `v0.1.3` determine their own package metadata.

- Uses Pydantic's built-in `JsonValue` type for JSON-compatible checkpoint
  state, keeping checkpoint typing aligned with the supported Pydantic API.

## 0.1.2 — clean baseline

Focused baseline release of `imu-error-model`, a Python package for stochastic
and parametric IMU measurement-error models.

- Converts truth velocity without gravity and truth orientation into body-frame
  `delta_v` and `delta_theta` measurements.

- Includes white noise, correlated 3-axis noise, turn-on bias,
  Gauss–Markov/random-walk bias, finite-band flicker bias, thermal terms,
  misalignment, scale/nonlinearity, clipping, and quantization.

- Provides a runtime-checkable protocol for alternate IMU models.
- Includes JSON/JSONC configuration profiles, metadata-bearing JSON/JSONC/YAML
  profile documents, Allan-deviation analysis, and a dead-reckoning demonstration.

- Names temperature-bearing fields explicitly in Celsius, including
  `reference_temperature_celsius` and `ImuOutput.temperature_celsius`; Kelvin is
  reserved for future absolute-temperature models.

- Rejects non-finite numeric configuration values, including covariance entries
  and profile sample periods.

- All hardware-oriented profile values are notional, approximate, and
  non-official examples.
