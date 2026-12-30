# Discover and compare IMU estimates

Install the checkout with `python -m pip install -e packages/imu-error-model -e packages/imu-catalog`. Catalog entries
are indexed when first used. Importing the package and measuring an IMU
require no catalog lookup.

The measurement contract lives in `imu_error_model.interfaces` and its
standard implementation in `imu_error_model.model`. The
`imu_catalog.catalogs` package groups device discovery, specifications
and presentation. Use `from imu_catalog import catalog` for the
ready-to-query index. The plural package name keeps that object distinct
from its implementation. The [provider](#install-a-trusted-provider) and
[measurement factory](#install-a-measurement-model) entry points are opt-in. The catalog owns
`imu_catalog.plugins` and the simulator owns `imu_error_model.plugins`.

```python
from numpy.random import default_rng
from imu_catalog import catalog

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

Choose a profile under **Error model** on the device page. See
**Characterization** for the resulting curves. **Baseline** means the packaged configuration (`nominal` in Python).
The errors it includes vary by device. On supported ADIS pages the
catalog opens a reviewed 25 °C figure fit. Select **Baseline** to recover
the original specification model. The Python default stays the same.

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

## Set independent flicker levels

`AxisConfig.flicker_bias_std` accepts one nonnegative target for all
axes or a three-element sequence in X, Y, Z order. Values are Allan
deviations at the geometric center of the correlation times, in rad/s
for the gyroscope and m/s² for the accelerometer. Every active axis
shares the same band and component count. The driving draws are
independent. Zero disables that axis. These example targets are illustrative.

```python
from imu_error_model import AxisConfig

gyro = AxisConfig(
    flicker_bias_std=(1e-5, 2e-5, 0.0),
    flicker_min_correlation_time=1.0,
    flicker_max_correlation_time=10_000.0,
    flicker_components=16,
)
```

The X and Y targets apply at 100 seconds. Z has no configured flicker.
Use a scalar for older readers that cannot parse an array. The
[axis study](../research/allan/docs/horizon.md#axis-specific-gyro-flicker)
explains why these additional parameters require separate evidence.

## Trace a catalog decision

Use [the evidence ledger](../research/README.md) to see how a published
value, a digitized figure and a proposed change relate to one another.
The installed package includes these records. Reading a candidate leaves
the device configuration unchanged.

In the checkout, `python -m research hg1930ca50 --profile standard --flow`
shows the printed roll and pitch/yaw coefficients, their SI conversions,
the selected model and the separate family-based comparison. On a device
page, choose an axis under **Error model**, open **Characterization limits and source conversion**
and compare the printed readings with the SI inputs. **Compare assumptions**
leads to the optional cases when available. A comparison never switches the
active profile. The [ingestion guide](../research/README.md#from-a-family-to-an-offline-page)
describes the review required to publish a built-in model.

```python
from imu_catalog.qualification import load_evidence, load_ledger

print(load_ledger().review("ADIS16475-1").reason)
evidence = load_evidence("ADIS16470", sensor="gyro")
print(evidence.review.decision, evidence.channel.coverage)
if evidence.fit:
    print(evidence.fit.changes, evidence.fit.validation_s)
```

Use `evidence.scope.source_inputs` for the selected source cells and
`evidence.figure` for the original readings paired with analytical
predictions. Each can be absent independently. The [retrieval register](../research/README.md#source-and-decision-tables)
distinguishes matching archived bytes, equivalence by page rendering
and leads that still need verification.

## Check evidence for a requested time

Use the optional resolver before simulation. Existing `Device.resolve`
and `Device.create` calls retain their original behavior.

```python
from imu_catalog.qualification import horizon_evidence, resolve_for_horizon

scope = horizon_evidence("iphone_xr", "bias_walk")
print(scope.source_record_s, scope.screened_intervals_s, scope.physical_run_limit_s)
# 14400, {}, None

check = resolve_for_horizon(
    "sbg_pulse_80", "long-fit-v1", averaging_s=7200, mode="strict"
)
print(check.figure_ranges_s, check.limitations)
config = check.profile.config
```

`averaging_s` checks a stationary Allan deviation prediction. Select
`sensor="gyro"`, `"accel"` or the default `"both"`. Strict mode requires
a screened experimental fit inside each requested figure range. At the
two neighboring digitized readings, or the exact tick if present, every
reported axis must agree within 0.15 decades (a factor of about 1.41).
The comparison reserves part of that tolerance for plot resolution.
A one-point coordinate shift in the Analog Devices PDFs, or two pixels
in the Pulse images, can change a marginal decision. Compare
`primary_fit_intervals_s` with `coordinate_fit_intervals_s` before
using `screened_intervals_s` on a requested experimental fit. These
checks give no confidence interval between points. Conditions,
unspecified axes and shared figures remain limitations.
Where independent repeats identify a matching axis, strict resolution
also requires agreement across those traces. For example, the ADIS16470
experimental gyro fit loses its original interval under this check.

Inspect a profile before selecting a run duration.

```python
from imu_catalog.qualification import figure_comparison, profile_scope, repeated_studies

scope = profile_scope("hg1930ca50", "standard")
print(scope.gyro.terms, scope.gyro.density_si, scope.restriction)
if scope.source_inputs:
    for cell in scope.source_inputs.cells:
        print(cell.field, cell.axes, cell.printed, cell.unit, cell.page)
study = figure_comparison("bmi088", sensor="accel")
if study:
    print(study.at(7200)["X"])
for panel in repeated_studies("ADIS16470"):
    print(panel.group, panel.at(1800))
```

A ratio above one means the observed deviation exceeds the model
prediction. Each ratio uses the actual source time. At an intermediate
time both neighbors must be available and sufficiently close in time.
The code never manufactures an observation at the requested time.
`scope.gyro.stability` is a separate specification or study value, if
available. Its `white_equal_s` is a sensitivity calculation for a hypothetical
constant residual. It cannot identify the start of drift.

`scope.source_inputs` supplies the original values, interpreted units,
conditions and document locations where a coefficient was reconciled.
A component proxy identifies its donor. Scenarios without an external
coefficient return `None`. A warm-up time, a data sheet test window and
a supported operating duration are separate quantities.
`scope.gyro.white_below_minimum_s()` applies only to a white-only gyro
with an explicitly defined Allan minimum. The
[scale review](../examples/imu_profiles/scale-review.md#when-the-manufacturer-explicitly-defines-an-allan-minimum)
explains why the crossing is a diagnostic rather than an operating limit.

`duration_s` asks whether the evidence supports accumulated physical error
over a run. No current profile passes this stricter question. The default
`mode="warn"` emits a `HorizonWarning` for unsupported use. Strict mode
raises `ValueError`. Research mode returns the same `issues` silently.
Keep the result with the simulation. Exporting only the configuration
does not enforce the checks.

### Choose a model and check its limits

Start with `model_guide` for a reviewed hardware profile. It returns
the original runnable configuration and the recorded parameter draw.
Every one of the 81 nominal devices also has a separate six-axis
growth test. Fifteen Honeywell conditions also have their own tests.
Use these to see whether a result depends on an assumption about slow
drift. Keep the selected model and the alternative together.

```python
from math import degrees
from imu_catalog.qualification import model_guide

guide = model_guide("sbg_pulse_40")
config = guide.selected.config
print(guide.instrument, guide.coverage.short_basis)
print(guide.coverage.gyro_terms, guide.coverage.physical_run_limit_s)
if guide.extended:
    comparison_config = guide.extended.config
    print(guide.extended.source, guide.extended.warning)
    for startup in (None, 0.0):
        run = guide.project(3600, gyro_startup_rad_s=startup)
        if run.extended:
            print(degrees(run.selected.angle_rad[0]), degrees(run.extended.angle_rad[0]))
```

Pulse-40 V1 illustrates why both rows matter. The first uses one-year
repeatability as a proxy for startup standard deviation. Both one-hour
results are about 250°. The second assumes the independent turn-on offset
is known. The same two models then give **0.324° and 2.40°** of unwrapped
angle standard deviation. The larger value tests continuing drift.
It supplies no upper bound. Neither computation measures startup accuracy.

Use `angle_rad` and `velocity_m_s` for the three axes. The calculation
rounds to the nearest native sample between one sample and 24 h. The
growth test is available within its example range. An alternate profile
without its own six-axis comparison returns `extended=None`. Look up
the nominal profile separately. Use the full evidence check for
additional cases and to enforce a physical-duration requirement.

On the device page, open **Export → Individual studies, scenarios and
calculations** and choose **Download model pair** where a comparison exists. Both configurations
use the selected sample period. The file keeps each configuration's role,
source links, assumptions and the distinction between an Allan interval and
a physical run limit. For all profiles, including those with no comparison,
use the [Python export](../research/README.md#load-the-two-configurations).
The [archive work list](../research/README.md#archive-work-list) tracks missing
copies independently of scientific qualification.

For source agreement, ask a different question. On Pulse-80 use
`model_guide("sbg_pulse_80").agreement("gyro")["X"]` and repeat with
`agreement("gyro", extended=True)`. At the last eligible reading,
τ ≈ 13,290 s, the source deviation is 27.2 times the white-only model
and 0.991 times the experimental gyro fit used by the growth test.
That fit uses the same source. It cannot validate a 13,290 s flight.
The added hypothetical walk on this variant affects acceleration only.

`brackets_s` gives consecutive matching **primary Allan readings**.
The final ratio `observed_over_model` can fall outside those brackets.
An empty mapping means the primary figure is missing or provisional.
An empty bracket list means no matching interval was established.
Check `guide.gyro.repeats` or `guide.accel.repeats` for separate studies.
The [prediction review](../research/allan/docs/prediction.md) explains
when withheld data contradict a plausible-looking model.

The [independent recording checks](../research/allan/docs/independent.md)
show why the axis matters. At the last averaging time in a 100 Hz CPT7
recording, the HG4930 family model predicts too much gyro noise on X
and too little on Y. The recording does not identify the ordering suffix.

### Compare long runs before choosing a model

For an error budget, run the selected configuration alongside each applicable
sensitivity case. Keep the same truth, correction policy and sample interval.
Use ensembles of runs. A single seed does not determine the spread.

```python
from math import degrees
from imu_catalog.qualification import resolve_for_horizon

run = resolve_for_horizon("hg4930ca51", duration_s=86400, mode="research")
print(run.issues)
baseline = run.profile.config
for case in run.duration_cases:
    alternative = case.config
    print(case.label, case.source, case.warning)
    pair = case.comparison_at(86400)
    if pair:
        print(pair.seconds, degrees(pair.gyro_rad[0]), degrees(pair.scenario_gyro_rad[0]))
```

Both numbers are unwrapped X angle standard deviations before clipping and
quantization. The HG4930CA51 example gives 0.196° from white noise alone
and 85.18° using the bias walk from a family study with unresolved grade.
With stationary bias scaled to the grade, the
[separate diagnostic](../research/README.md#honeywell-study-checks)
gives 1.04°. The wide spread shows how much a 24-hour prediction
depends on the choice of bias dynamics. None of the three values
establishes a bound on physical accuracy. Some scenarios change the white
coefficient too. A dominant startup offset can hide slow drift differences
in the total. Check the [Allan residuals](../research/allan/docs/agreement.md)
separately.

`duration_cases` contains only alternatives for this profile inside their
example ranges. An empty tuple means there is no applicable alternative.
`comparison_at` returns a stored pair only on the corresponding native sample
grid. Between examples it returns `None`. The actual seconds may differ
slightly from the requested time due to sample rounding. Use the case's
`document` to retain provenance. Neither the baseline nor strict qualification
changes when an alternative exists.

### Separate initial calibration from evolving drift

Use `check.engineering_runs()` on the result of a duration check to obtain
runnable comparisons followed by the unchanged selected control. Each
entry has a role, an ImuConfig, and the originating case if applicable.
A study uses reported parameters or a fit screened on both sensors at
2 h Allan averaging time. A proxy transfers the HG4930 family diffusion
estimate with unidentified grade. Sensitivity cases explore weaker
assumptions. The ordering carries no hardware accuracy ranking. If no
alternative applies the result contains just the control.

```python
check = resolve_for_horizon("sbg_pulse_40", duration_s=86400, mode="research")
print(check.issues)
for run in check.engineering_runs(gyro_startup_rad_s=0.0):
    print(run.role, run.config.gyroscope)
```

The zero here isolates an exactly known independent gyro turn-on offset.
The accelerometer retains the selected startup spread. Supply a measured
scalar or XYZ residual standard deviation through `gyro_startup_rad_s` or
`accel_startup_m_s2` when available. This assumes the offset is independent
of the remaining stochastic state. A finite calibration using noisy samples
can violate that assumption. The intervention preserves the initial drift
draw even in cases where it was combined with the startup term. An adjusted
run's configuration is in `run.config`. Its parent case and saved examples
still describe the original assumptions.

The catalog's accumulated-error disclosure evaluates this same isolation.
With the Pulse-40 V1 gyro startup draw removed, the 24 h modeled angle
spread changes from roughly 6,000° to 1.65° under stationary drift and
from 6,006° to 267° under the hypothetical unbounded walk. Neither value
estimates actual calibration quality. The second deliberately removes
mean reversion while keeping the initial drift and one-step innovations.

### Check both levels of evidence

The directory's **Time horizon evidence** table separates the short input,
a fixed 1 s Allan check and the longer-run choice. The sensor columns
follow the selected averaging time. Use the same review in Python.

```python
from imu_catalog.qualification import model_coverage

review = model_coverage("ADIS16507-1")
print(review.short_basis, review.short_check, review.close_xyz_s)
print(review.long_basis, review.scenario_kind, review.limitation)
```

A match requires both sensors and all named axes at the neighboring
figure readings. A disagreement on an available repeat blocks a match.
An inconclusive result can reflect a gap, an endpoint or reading uncertainty.
A missing figure leaves the input specification available for simulation.
The times are discrete comparisons. They do not define a continuous
interval or a safe duration between corrections.

For a catalog-wide view, run `python -m research.allan.validation.export_scenarios`
after the [scale review](../examples/imu_profiles/scale-review.md).
Open `artifacts/catalog-scales/model-coverage.csv` for the nominal profile of
each device and `run-index.csv` for every configuration. The companion
`run-scenarios.zip` includes both tables, inactive configurations and their reviews.
See the [two-level coverage](../research/allan/docs/horizon.md#two-level-coverage)
and [group register](../research/README.md#source-and-decision-tables) before
using a longer-run alternative.

For a [whole-trace check](../research/allan/docs/stress.md#can-changing-the-bias-fit-fix-the-curve),
call `trace.additive_limits(channel.white_input_si(axis))` on an axis
from `figure_comparison` and the corresponding channel in `profile_scope`.
The results bound how closely the independent additive prediction can
match the printed data, even after fitting. A missing obstruction gives
no support beyond the measured points.

### Check short averaging times

For ADIS16475 and ADIS16477, all three variants have a separate
white-noise approximation of the manufacturer's 25 °C figures. Each
uses five readings per axis from 0.1 to 1 s. The output rate comes from
the catalog. The ADIS16475 acceleration Z trace changes sharply below
0.03 s, outside this fit. Keep that distinction when using these
profiles to investigate short-term noise.

Use **Short averaging times** on BMI088 or ICM-20948 to inspect a
100 Hz study configuration and its comparison with sampled 0.1–1 s
Allan readings. The chart overlay ends at the final selected reading
on each axis. Use the original 200 Hz profile for the datasheet input
comparison. These studies do not identify the installed LiDAR response.

```python
from imu_catalog.qualification import short_noise_case

board = short_noise_case("bmi088")
if board is not None:
    print(board.condition, board.held_out_error_with_allowance)
    board_profile = board.document.model_dump_json()
```

### Compare a longer run

Choose a time **between independent corrections**. On device pages,
**Longer runs** compares the selected model with a separate sensitivity
case where one has been reviewed. A family study can supply a plausible
mechanism without establishing its strength for your grade. A grade
sensitivity test uses that grade's own stability figures under explicit
assumptions. Neither extends the evidence interval. Use both runs to check whether your
engineering conclusion depends on the assumption.

```python
from imu_error_model import ImuConfig
from imu_catalog import catalog
from imu_catalog.qualification import run_scenario

baseline = catalog["hg4930ca51"].resolve()
case = run_scenario("hg4930ca51")
if case is not None:
    print(case.kind, case.source, case.warning)
    print(next(x for x in case.examples if x.seconds == 7200))
    alternative = ImuConfig(gyroscope=case.document.gyroscope,
                            accelerometer=case.document.accelerometer)
    review_json = case.model_dump_json()  # Includes the profile and assumptions
```

Use the profile's configured sample period in both runs.
Inspect `case.basis_profile` and `case.changes_white_input` before
attributing a difference to bias. Livox assembly fits replace both
component noise densities. The optional
document loads through the usual profile reader and is marked inactive.
Keep its companion review with exported results. A missing comparison
returns `None`. No alternative is selected automatically. See the
[transfer rules and checks](../research/allan/docs/horizon.md#optional-run-comparisons)
before interpreting a projection.

**Axis-by-axis fit review** shows why a paired fit was withheld and
whether separate XYZ estimates are useful for sensitivity testing. The
[axis screen](../research/allan/docs/horizon.md#separate-axis-fits-for-previously-withheld-profiles)
keeps short-term white inputs fixed. Use the overlay to compare
predictions with the digitized readings and the simulated points.

**Figure reproduction** is a separate retrospective option. It uses
the full original grid to estimate amplitudes. These profiles failed
a separate prediction check. Use the readings and overlay to compare
curve shapes. The longer duration table shows what would happen *if*
the fitted processes persisted. It cannot establish that they do.

**Bounded figure fit** is available for ADIS16477-2 and ADIS16477-3.
It changes the white inputs as well as the slow model. Inspect
`case.allan_window_s` for the comparison range in seconds. The selected
25 °C figure points cover 0.1–7,200 s of averaging time. Reading
uncertainty can change the outcome. Do not infer an elapsed-run rating
or extend this fit to a day. See the [checks and source readings](../research/allan/docs/horizon.md#bounded-figure-check).

**Drift stress test** removes the assumed return to zero from the
nominal Caterpillar and Trimble bias models. They share one engineering
assumption. Seeing the same rise on eight pages supplies no independent
evidence of that behavior.

### Compare an extrapolation

On supported devices, open **Compare alternative assumptions** under
**Error accumulation** to compare estimates for the selected axis and
duration. For the corresponding Allan curve, choose the stress scenario
under **Allan chart options**. For direct reconstructions the default
view stops at the last calibration sample. Select **Show projections
beyond source figures** to see the continuation. The dots test the simulation against its
equations. Only the diamonds come from published figures.

```python
from imu_catalog.qualification import stress_case

case = stress_case("ADIS16475-1")
if case:
    print(case.source, case.warning)
    for trace in case.traces:
        print(trace.sensor, trace.axis, trace.last_s, trace.tail_rms_decades)
    print(case.examples[-1].scenario_gyro_rad)  # XYZ angle standard deviations
```

The inactive document is available as `case.document`. Selection is
explicit. A call returns `None` when there is no reviewed stress case.
For the HG1700 grades, `run_scenario` holds the initial offset constant
while `stress_case` adds an acceleration bias walk from an unidentified
HG1700 grade. The [two published studies](../research/allan/docs/stress.md#hg1700-acceleration-walk)
disagree on its size. The alternative keeps gyro walk disabled.
On HG9900, the [separate timing trial](../research/allan/docs/stress.md#hg9900-correlation-time)
uses 100 s for both bias correlation times while keeping the same
startup, white and stationary amplitudes.
A separate `run_scenario` can exist on the same device. For instance,
ADIS16477-2 retains its bounded comparison through 7,200 s. Turning on
an extrapolation cannot extend that comparison or change the default
model. See the [methods and residuals](../research/allan/docs/stress.md).

### Test continued drift

Each of the 81 physical devices has a separate runnable six-axis growth
comparison under its nominal profile. On 28 devices, `walk_case(device)`
from `imu_catalog.qualification` tests an extra walk on the axes named
in its label. Its contribution equals the parent comparison’s Allan
variance at two hours by construction. Use it to test sensitivity to
omitted drift. It cannot establish when a physical sensor starts drifting.
See the [intake check](../research/README.md#stage-four--check-long-run-coverage).

For 21 Honeywell nominal profiles and 15 further conditions, use
[continued bias growth](../research/allan/docs/stress.md#honeywell-growth-comparisons).
Choose `full_temperature` on HG1120, `standard` on HG1930 or `ten_year`
on HG4930 where available. Each comparison retains that profile’s own
short-term inputs.
In the offline catalog, open **Allan chart options** for the hypothetical
overlay or **Compare alternative assumptions** for accumulated error.
Choose the accelerometer on HG1700 to compare the Hou and Yi studies.

```python
from imu_catalog.qualification import model_guide

guide = model_guide("hg1930ca50", "standard")
trial = guide.extended
if trial is not None:
    print(trial.warning, trial.comparison_at(86400))
    config = trial.config
```

The same alternatives appear in duration-based `engineering_runs()`.
Iterate over the returned runs by role. Several sensitivity cases can
share the same role. The control remains last. Neither the direction
of a modeled Allan curve nor a sensitivity result establishes hardware
accuracy.

### Reproduce a published curve

For a figure comparison, use the
[characterization archive](../research/README.md#what-the-two-hour-figure-fits-can-predict).
Run `python -m research.characterization` from a checkout with the research
dependencies installed. Open `artifacts/research/characterization/README.md`
and follow the device link. Each row distinguishes the fit using all
the readings from a forecast using earlier data. The 100 Hz board studies
use a different sample interval from the corresponding chip profiles.

From the extracted archive, load a comparison with the usual profile reader.

```python
from imu_error_model import load_profile_document

two_hours = load_profile_document("models/ADIS16475-1.json")
four_hours = load_profile_document("four_hour/ADIS16475-1.json")
print(two_hours.sample_period_s, four_hours.config.gyroscope)
```

Both documents describe a 25 °C figure. The
[four-hour check](../research/README.md#checking-later-readings)
uses readings farther along the same plotted line. Use `honeywell.md`
to compare elapsed-time scenarios instead. Fitting Allan deviation alone
cannot identify the constant startup offset that accumulates during a run.

### Inspect the evidence

Open **Time horizon evidence** beneath the directory filters to compare
all profiles or download the filtered JSON. The [sensor register](../research/README.md#curve-and-fit-reports)
also gives per-axis comparisons with the reviewed figures. A source record
duration is not a validated run length. Empty intervals mean no screened
support. Use strict resolution when a prediction requires support.

On device and comparison pages, **Allan evidence** checks the selected
axis and averaging time against the available trace. On a device page,
**Optional models at the same readings** compares alternatives against
those points. Ratios above one mean that the prediction is low.
A trend note compares the direction of the change between two actual
points. A close magnitude can still miss that change. See the
[paired checks](../research/allan/docs/stress.md#checking-the-same-readings)
for the exact limits and held-out tests.

**Run duration and bias sensitivity** asks how much uncorrected bias could matter.
These analytical checks are available even in a clean checkout. Only a
matching saved run contributes numerical simulation results to this review.
If stationary bias is present, the device page also shows what changes
when the same stationary variance acts over 1 h or 12 h. Those are
assumed correlation times. The table reports Allan deviation and
accumulated angle or velocity uncertainty separately.

For the phone, BMI088 board and Livox profiles with white noise and a bias walk,
`profile_scope("iphone_xr", "bias_walk").gyro.walk_crossings` gives the
first modeled crossing on each axis. Read `allan_s` as averaging time
and `integral_s` as time since initialization. An empty tuple means the
two-term comparison does not apply. A missing time means no crossing
through one day. The [walk register](../research/README.md#source-and-decision-tables)
includes the sources and nearby readings where available.

Use the [time-scale review](../examples/imu_profiles/scale-review.md) for the
source conditions, per-family recommendations and transfer tests.
The [numerical review](../research/allan/docs/horizon.md) covers simulation
checks through 24 hours.

### Why a curve can keep falling

An Allan deviation chart measures the difference between adjacent averages.
White noise averages down even as the spread of the accumulated angle grows.
A stationary bias can produce a shoulder, then average down too. A bias walk
can eventually dominate white noise and make the curve rise. A minimum in
that prediction describes the selected processes. It does not identify a
safe integration time.

For **Bosch BMI088**, the device page opens on **Board study · 100 Hz**.
Choose **Compare chip and board study** to see the effect of the model
choice at the same averaging times. Python keeps the original component
control as its default.

```python
from imu_catalog import catalog

chip = catalog["bmi088"].resolve("nominal")
board = catalog["bmi088"].resolve("huang_experimental")
print(chip.sample_period_s, board.sample_period_s)  # 0.005, 0.01
```

On gyro X the [board model](../research/lidar/README.md#bmi088-board-study)
reaches its minimum near 314 s. The lowest digitized reading occurs near
799 s. The 200 Hz chip control contains no bias walk. Neither choice
establishes the behavior of a BMI088 installed in a LiDAR.

On **HG4930BA51**, choose **Compare family proxy** to see the effect of
borrowing bias dynamics from an ungraded HG4930 study. On **HG9900**,
**Compare drift scenario** removes the assumed return toward the mean.
Both overlays leave the selected configuration intact. Use
`model_guide("hg9900").extended` from `imu_catalog.qualification`
to inspect the alternative separately.

## Integrated perception sensors

Open **Integrated perception sensors** above the manufacturer directory.
The first chart compares predictions from independent M3DGR assembly fits.
Avia and MID-360 open on these fits in the web catalog. Python still
defaults to the component proxy. Use the explicit profile name below
to reproduce the web selection. Existing comparison links keep the
specified profile. The calibration reports coefficients without the
record length or a supported averaging interval. Neither profile
qualifies a two-hour run.
Select **Compare XYZ fits** to switch axes or inspect the white noise and
bias walk contributions. For a single device, **Compare component and
M3DGR fit** shows the two noise sources side by side.

```python
from numpy.random import default_rng
from imu_catalog import catalog

for device in catalog.search(tag="integrated_perception"):
    print(device.name, device.profiles, device.identity.relationships)

avia = catalog["livox_avia"]
proxy = avia.create("nominal", rng=default_rng(42))
experiment = avia.create("m3dgr_experimental", rng=default_rng(42))
fast = catalog["intel_realsense_l515"].resolve("rate_400_hz")
print(fast.sample_period_s)
```

| Catalog identifier | IMU output | Noise source |
| --- | --- | --- |
| `livox_avia`, `livox_horizon` | 200 Hz | BMI088 proxy. Avia also offers the M3DGR fit. |
| `livox_mid_360` | 200 Hz | ICM-40609-D proxy or M3DGR fit. The ordering suffix remains uncertain. |
| `intel_realsense_l515` | 200 Hz baseline, `rate_100_hz`, `rate_400_hz` | BMI085 proxy. Assembly ranges are ±4 g and ±1000 °/s. |
| `ouster_os1_rev_c`, `ouster_os1_rev_d` | 100 Hz | ICM-20948 proxy |
| `ouster_os0_rev_7_1`, `ouster_os1_rev_7_1` | 100 Hz | IAM-20680HT proxy |
| `xsens_mti_630` | 2000 Hz selected maximum | Standalone reference. Expand the three-hour study for digitized XYZ curves. |

Use `catalog.search(tag="imu_component")` for the five chips and
`catalog.search(tag="lidar_research")` for all 14 runnable devices.
The chip controls assume 200 Hz. The BMI088 board study uses 100 Hz.
The Livox fits replace all six proxy
densities and add six independent bias diffusion coefficients. Choose
the model's sample period when stepping the simulator. No profile here
applies a clipping limit, thermal model or startup distribution.

See [research scope and reproducibility](../research/lidar/README.md) for
the remaining hardware entries and uncertainty in the component proxies.

## Reproduce numerical qualification

See the [model results and source exceptions](../examples/imu_profiles/qualification.md)
for the per-mode campaign, unit checks and unresolved ordering details.

## Review hardware sources

Run `python -m examples.qualification.source_review` to build the archive
work list. Open `artifacts/source-review.html#archive-needed` locally.
Filter by model, part number or URL. The source details retain partial copies,
other editions and study pages that still need a matching document.

Run `python -m research.evidence.source_coverage` from the checkout.
The offline audit writes `artifacts/device-source-review.csv` and
`artifacts/source-coverage.csv`. The first groups direct datasheet
evidence by hardware identity. The second includes profile references,
donor devices, assembly listings and individual source links. A matching
digest establishes file identity only. Review the revision warnings,
source conditions and supported claims before using a profile. Link
response dates come from the stored registers. The audit rehashes
available local copies without requesting remote URLs.

```python
from imu_catalog import DeviceKind, catalog

for device in catalog.search(kind=DeviceKind.HARDWARE):
    for source in device.documentation:
        print(device.name, source.role, source.url, source.date)
        print(source.snapshot_time, source.snapshot_url or source.wayback_history)
```

See **References** on a device page in the [offline catalog](#find-a-runnable-profile). This includes inactive variants. The ideal
and human examples have no physical part to confirm. Use
`device.sources()` for all references, including proxy assumptions.

### Apple iPhone family

Open **Apple → iPhone** to compare the three baselines and export any
of the five configurations. Each model describes one study of phone
output. Apple identifies the phone manufacturer. Use `device.sources()`
to find the study. The installed IMU and configured API limits remain uncertain.

```python
from numpy.random import default_rng
from imu_catalog import catalog

for phone in catalog.search(manufacturer="Apple", family="iphone"):
    print(phone.name, phone.profiles)
    model = phone.create("nominal", rng=default_rng(7))

drifting = catalog["iphone_13_pro"].create("bias_walk", rng=default_rng(7))
```

| Device | Baseline at 100 Hz | Optional bias walk |
| --- | --- | --- |
| `iphone_4` | Per-axis white noise using the one-second scale of Niu Figure 2 | Unavailable. The study gives no diffusion coefficient. |
| `iphone_xr` | Per-axis white coefficients from Capuano Tables 4 and 5 | Per-axis K |
| `iphone_13_pro` | Lago Table 5.2 scalar density repeated on each axis | Scalar K repeated on each axis |

All three assume independent axes. The XR rate is a simulation choice.
The other studies report nominal logging rates. See the
[unit checks](../research/evidence/README.md#phone-studies) before comparing
devices. Both showcases use the XR nominal profile with per-axis white noise.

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
from imu_error_model import ImuModel
from imu_catalog import AngularRateNoise, AngularRateNoiseUnit, GyroscopeOverrides, ImuOverrides, catalog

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

For ADIS16475/77 and ADIS16500/01/05/07 open **Validation and limitations →
Sensitivity error versus temperature**. Export one fitted profile or run
`python -m examples.studies.thermal_study` to generate the complete study ZIP.
The [thermal study](../research/evidence/docs/thermal.md) covers the supported
temperature interval, model comparison and limits on sweep direction.

Open **Validation and limitations → Bias error versus temperature** for signed
mean traces and linear or quadratic fits relative to 25 °C. Dashed lines
show linear fits and dotted lines show screened quadratic alternatives. The [bias study](../research/evidence/docs/bias.md)
explains which fits support experimental exports. Run
`python -m examples.studies.bias_study` to generate the ZIP including withheld results.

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

The [ADIS16470 profile](../packages/imu-catalog/src/imu_catalog/data/example_profiles/hardware_estimates/ADIS16470.yaml)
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

To add devices to an isolated catalog, supply a data package or a
[profile provider](#install-a-trusted-provider) that returns validated
Python records for the standard simulator. Both leave the shared index
unchanged. To supply a different measurement algorithm, install a
[measurement factory](#install-a-measurement-model) and call it directly.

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
from imu_catalog import catalog
from imu_catalog.plugins import validate_catalog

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
python -m imu_catalog.plugins schema
```

### How device pages are assembled

Every device has an optional `presentation` record. Its defaults use the
model name, family and profile identifiers already supplied by the device.
A new IMU appears in search, comparison and the directory without any
presentation overrides.

The built-in [presentation register](../packages/imu-catalog/src/imu_catalog/data/example_profiles/presentation.json)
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
[project.entry-points."imu_catalog.providers.v1"]
lab = "lab_imu:provider"
```

```sh
python -m pip install ./examples/catalog_plugin
python -m imu_catalog.plugins list
python -m imu_catalog.plugins validate lab --website
python -m scripts.ci catalog --plugin lab
```

Listing reads package metadata. Loading a named plugin runs its Python
code. Only load trusted packages. Use `catalog.with_plugins("lab")` in
Python and repeat `--plugin` on the command line for additional providers.
Do not include the same records through both paths.

Validation checks name collisions, companies, related devices, profile
identity and reproducible parameter draws. Website validation also checks
profile serialization and simulator compatibility. The static builder
uses the standard `ImuModel` for profile predictions. An independent
implementation can supply a [searchable device page](plugins.md#list-an-independent-implementation-in-the-catalog)
with an optional simulated Allan curve.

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

To publish already validated Python objects, return a `ProfileProvider`
or implement `ImuProfileProviderProtocol.devices()`. Each device holds
named estimates with a `LoadedProfile` for the standard `ImuModel`.
No YAML file or filesystem lookup is required by this interface.
The same provider can be passed directly to `catalog.with_provider` or
returned from an installed `imu_catalog.providers.v1` factory.

```python
from imu_error_model import LoadedProfile
from imu_catalog import Device, Estimate, catalog, load_noiseless_profile
from imu_catalog.plugins import ProfileProvider, validate_catalog


def profiles(loaded: LoadedProfile) -> ProfileProvider:
    estimate = Estimate(loaded, "Zero-error reference")
    return ProfileProvider([Device("lab_reference", {"nominal": estimate})])


local = catalog.with_provider(profiles(load_noiseless_profile()))
validate_catalog(local, website=True)
assert "lab_reference" not in catalog
```

File packages adapt to this same interface. Missing evidence retains the
configured baseline while leaving the corresponding physical estimate
unknown. For correlated noise the chart uses each marginal density and
keeps the full covariance in both simulation and export.

### Install a measurement model

Use the second entry point for a model with its own state, integration
or configuration. The factory supplies a fresh
[measurement contract](measurement-v1.md) implementation. It needs no
catalog identity, `ImuConfig` or source metadata. The
[measurement example](../examples/model_plugin/pyproject.toml) works
with just the simulator installed.

```toml
[project.entry-points."imu_error_model.models.v1"]
lab_ideal = "lab_model:NoiselessModel"
```

```sh
python -m pip install ./examples/model_plugin
python -m imu_error_model.plugins list
python -m imu_error_model.plugins validate lab_ideal
```

```python
from imu_error_model.plugins import load_model_plugin
from imu_error_model.testing import verify_imu_model

model = load_model_plugin("lab_ideal")
verify_imu_model(lambda: load_model_plugin("lab_ideal"))
```

Call `load_model_plugin(name, rng=generator)` for a factory that accepts
a NumPy generator. Without `rng` the factory takes no arguments. Only
load trusted entry points. Listing names executes no provider code.
The CLI probes the initial measurement, a later interval and reset on a
disposable instance. The full noiseless check above additionally tests
the expected numerical increments. A model can implement the contract
without any analytical Allan prediction. To add it to device search,
register a provider using `Device.from_model(identity, measurement)`.
The provider names an installed measurement factory. Only configured
profiles participate in the standard profile comparison.

Existing Python callers can still use `Device.factory` for a backend
that accepts a standard configuration and an optional generator. Keep
that adapter in a local `Catalog`. For configured estimates, installed providers and
the offline builder require the standard factory. Independent devices
use `device.create()` and have no configuration factory.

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
See the [catalog declarations](../packages/imu-catalog/src/imu_catalog/data/example_profiles/catalog.json)
and [offline explorer](../examples/catalog_explorer.py) for a working example.

## Browse manufacturers and part numbers

Start with `catalog.manufacturers()` to populate a manufacturer selector.
Each manufacturer exposes families, each family lists device identities,
and each identity has a stable name for retrieving the runnable device.

```python
from imu_catalog import DeviceKind, SensorTechnology, catalog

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
stay out of technology filters. Use `kind` to select hardware, the biological
benchmark or the synthetic baseline separately.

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

The [catalog manifest](../packages/imu-catalog/src/imu_catalog/data/example_profiles/catalog.json)
records part sources and distinguishes reported hardware integration from
reuse of numerical estimates. Providers can supply a typed `Product` on
each `Device` and advertise a tuple of `Company` records through the
optional `CompanyProviderProtocol`. Use canonical company names on products.

Use `catalog.debug_devices()` for the ideal baseline and human benchmark. Hardware with an unknown manufacturer remains available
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
from imu_catalog import PerformanceCondition, catalog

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
notice from `website/vendor/`. To generate a larger, self-contained file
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

Select a device name to open its overview. In the directory or a
manufacturer table, select its profile count to go straight to **Error
model**. Use **On this page** to jump between sections. Section links
include the selected profile and channel.

Beside the device title, **Model configuration** leads to the selected
parameters. **View profile JSON** shows the exact input in SI units,
with a copy action. **Use in Python** gives an example for that profile.
**Sources and archives** leads to the original documents and their
available dated captures. The numbers beside **Profile sources** link
to the documents cited by the selected configuration.

**Hardware specifications** lists source
values, including selectable ranges when available. **Error model**
identifies the configured rate, clipping and model inputs separately.
Select an evidence label to see its basis or a numbered citation to
jump to **References**.

Use **Export** beside the device name to save the selected profile,
parameters and provenance, or the available study files. **Selected
profile · JSON** saves the same configuration as **View profile JSON**.
The offline ZIP
includes the selected model, plot arrays and supporting data. It excludes
original documents. Each figure keeps its own export menu.

Under **Error model**, choose a profile, sensor and axis. These
selections apply to the Allan plot, accumulated error and assumptions.
The summary names the noise source, turn-on offset and changing bias
processes. A missing process contributes nothing to the calculation.
Its physical magnitude may still be unknown.

The time rows in **Validation and limitations** answer four different questions.

| Row | Interpretation |
|---|---|
| Source Allan interval · τ | Averaging times read from the source curve. Check the axis, gaps and test conditions. |
| Recording duration | Duration of the underlying experiment when reported. A separate study keeps its own duration. |
| Model projection · T | Time since the modeled run started, at the selected output rate. |
| Physical duration validated | Independent evidence for elapsed prediction accuracy. No hardware profile currently has such a limit. |

**Error accumulation** shows the per-axis standard deviation of the
uncorrected angle or velocity change. Python evaluates the first integral
on the native sample grid with the same moments as `examples/qualification/horizon.py`.
Independent additive variances sum, including the persistent turn-on
variance multiplied by T². This calculation precedes clipping and
quantization. It excludes changing temperature, deterministic motion
errors, gravity coupling and navigation corrections. An angle can exceed
one revolution.

The selector covers 1 s to 24 h and starts at 1 h. A sensitivity case is
optional and leaves the profile untouched. Its value is neither a measured
limit nor a probability bound. For instance, the RealSense L515 uses
BMI085 component noise. A separate study of the component cannot
validate the assembly. The gyro X projection at 1 h is 0.84° with the
selected white noise and about 6.26° under the hypothetical component
trend. Use **Export → Individual studies, scenarios and calculations** for full-precision projection JSON or CSV,
including the selected profile, supplied alternatives and their
limitations. A missing physical duration remains null in JSON and blank
in CSV. No scenario is continued beyond its available elapsed examples.

**Characterization** includes spectral and time-domain plots in simulated
builds. Under **Validation and limitations**, review source conditions,
individual averaging times and numerical reports. **Evidence and
reproducibility** groups simulation settings, SI values and adjustments. Seeded draws have precomputed summaries. Custom sliders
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
| `python -m scripts.ci catalog --figure-runs 256` | Also check each primary digitized curve with 256 independent additive simulations per scale |

Open **Allan chart options → Show long simulations** to see the generated
points. Plotted builds include this check for ICM-20948 by default. Use
`--figure-runs N` with at least 128 paths for the full set. The generator
rounds each source averaging time to a native sample count. At each scale
it generates 16 consecutive window averages per path using the exact
discrete additive state transitions. Each dot represents mean Allan variance
or its square root. These simulations exclude clipping and quantization.
They check the numerical implementation. They cannot establish physical
agreement or replace a continuous measured record.

Use **View digitized readings** beside the figure link for the underlying
point comparisons. **Export** includes the readings CSV and, for generated
ensembles, the comparison JSON with seeds, factors and exact discrete
expectations. The [ICM-20948 board study](../research/allan/docs/horizon.md#icm-20948-board-fit)
shows why an experimental fit can track a rising curve while remaining
unsuitable as a default chip model.

For ADIS16470 and supported ADIS16475 and ADIS16477 variants, select
**Compare experimental 25 °C figure fits** on a baseline device or
comparison page. Dotted curves use a separate fitted configuration
within the indicated averaging interval. Use **Export** on the device
page to download its inactive JSON profile. The [fit checks](../research/allan/docs/horizon.md#adis1647x-figure-comparisons-at-25-c)
explain why a close match to a datasheet can still fail on a later
interval or an independent recording.

The catalog compares baseline X-axis walk across multi-device families.
Select a family or manufacturer to compare individual devices.
On family pages, **Hardware variants** shows common settings once above
the table when their values and evidence agree. Numbered links lead to
the documents for each variant. **Evidence and limitations** separates
family studies from measurements of a specific grade. Use **Export** for
the displayed profiles, full-precision noise values for each axis and
available research files. **Compare all variants** opens families of up
to four devices together.
Open **Directory** to search by part number, alias, family, tag or device
name. Sort by the unrounded X-axis angular or velocity random walk and
configured rate. **Hardware columns** adds available range and ADC fields.
On phones, use **Sort by** above the compact rows. **Filter by model,
evidence or noise** limits the displayed profiles. Noise limits are
inclusive, in °/√h for ARW and m/s/√h for VRW. The experimental study
filter selects profiles whose noise comes from a study or assembly fit.
Source Allan readings require a matching digitized trace.

**Select for comparison** keeps your picks when you change filters.
The comparison uses the profile shown beside each device, including
the M3DGR fit for Livox Avia and MID-360 and the 100 Hz BMI088 board study.
The separate characterization
coverage review describes baselines and the time horizon review includes
all available profiles of matching devices.

Family bars start at zero and scale independently for angular and velocity
random walk. The preview groups analytical predictions only when their
component curves, time grids and totals match. **Figure data** lists
the individual profiles and the averaging times for each series. Use
**Show simulated checks** to compare the predictions with generated data.

Use **Add device** on **Compare** to choose up to four profiles, including
different profiles of one sensor. **Show differences only** compares raw
values, units, evidence classifications and distribution bounds. A dash
indicates a missing value. Use **Copy link** on a figure or the accumulated
error section to reopen it with the selected profiles, sensor, axis, elapsed
time, chart options and series visibility. For example, open
`#/compare/ADIS16470~nominal/ADIS16475-1~nominal?elapsed=86400&section=accumulation`
for a 24-hour comparison. Zoom and pan remain local. A file link refers
to the catalog on the current computer. To use the same view in another
copy, append the part starting with `#` to its address.
Select an evidence marker to inspect the source or calculation.

Use **On this page** to jump between the aligned columns, Allan plot,
accumulation results, spectra, validation and numbered references.
**Additional specifications and source values** expands the table in place.
The filter leaves the error mechanisms visible. For example, an uncertain
startup offset contributes to accumulated angle but cancels from Allan
deviation. Check which terms each profile includes before interpreting a
smaller prediction. **Export** packages the selected profiles, evidence,
plot arrays and projections together. Use the figure menu for one chart.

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

To trace a particular profile in the checkout, run
`python -m research ADIS16475-1 --sensor accel`. The
[device lookup](../research/README.md#find-one-imu) locates the model,
printed inputs, shared panels and applicable research records.

See the [profile coverage audit and figure study](../research/allan/README.md)
for the full term inventory, digitization procedure and fit scores.
Diamonds trace the published figure where one is available. Provisional
readings keep their qualifications. Only the original manufacturer study
has experimental fit overlays.
Use **Toggle experimental fit** to overlay a separate stationary model.
The [long-term study](../research/allan/README.md#testing-long-term-growth)
also compares flicker plus wandering bias against stationary drift.
Magenta shows the walk candidate and simulation median inside figure support
on baselines passing the study screen. Use **Allan chart options**
for the stationary alternative and candidate components. **Download figure study**
includes both configurations, scores and simulation quantiles.
Downloads of experimental profiles are separate from catalog exports.
The homepage shows digitized manufacturer figures for ADIS16470,
Pulse-40 V2 and Pulse-80. ADIS16470 has no identified axis. The
SBG points use X. Pulse-80 shares its figure with the OEM variant.
Diamonds are approximate readings and the connecting lines guide the
eye. Test conditions differ. **Figure data and sources** links to the
original figures and available reviewed copies. **Compare these sensors** opens the
corresponding models alongside the readings.

On device and comparison charts with matched figures, later model
projections are hidden initially. Use **Allan chart options → Show projections
beyond source figures** for the full grid. Without a matching figure the
entire model is unverified. The visible span alone gives no assurance
of agreement. Source points earlier than the first digitized reading
are unavailable. CSV and array exports retain the complete model data.
CSV marks the time evidence for each detailed Allan point.

The screened fit and its simulation markers remain restricted to
eligible intervals. A baseline request through `resolve_for_horizon`
suggests a separate fit only if the requested averaging time passes
for all selected sensors and no physical run duration was requested.
The resolver never silently substitutes a fit.

### Reading the multiscale Allan plots

The default shows X-axis gyroscope Allan deviation. **All axes** keeps
separate simulations and consolidates identical predictions within each
profile. **Allan chart options** switches to Allan variance in squared
units. **Native-rate simulation** shows the record simulated at the
configured rate. **Simulation details** lists the sampling and averaging
limits.

- **Diamonds** show digitized source readings where available. Unnamed
  axes remain unnamed. The chart leaves gaps in the readings. Fainter
  dashes identify model values outside a matched trace or inside a gap.
  Enable later projections in **Allan chart options**. A prediction without a
  source curve is entirely model-based.

- **Dashed** gives the continuous-time additive expectation from sections
  4 and 6 of the paper. White noise, stationary or wandering bias and
  individual finite-band terms contribute independent variances. The
  square root is taken after summation. The flicker total already includes
  its individual components. Constant startup error cancels.

Below the legend, **Allan chart options** groups the display mode,
individual contributions, simulation statistics and available comparisons.
Switching between deviation and variance preserves the visible series.
These settings affect the Allan chart alone.

Under **Error accumulation**, choose **Time since startup** to see the
predicted spread of angle or velocity errors after an uncorrected run.
One standard deviation (1σ) describes variation across runs. The error
on any particular run can be larger. Open **Compare alternative assumptions**
to see how different assumptions change the estimate for that same duration.
Selecting multiple cases compares them separately with the profile.
The 2 h averaging point in a bias random walk test stays fixed even
when you change elapsed time.

A solid line shows one seeded measurement record including configured
output processing. Cluster starts advance by one native sample. The optional multiscale dots
give the median of 21 independent additive simulations at each block
scale. Select the **i** beside **Simulation** for a worked example
using the current channel and units. With 21 results in ascending order,
the dot marks the 11th. The bar spans the 3rd to the 19th (P10–P90).
A taller bar means the simulated results vary more at that averaging time.
Agreement with the prediction checks the implementation. Physical
validation requires separate measurements.

### How the catalog checks a prediction

A model can reproduce the first few seconds of an Allan curve and miss
the trend at longer averaging times. Select **How this model is checked**
below the plot to see how the catalog compares a prediction with published
readings. On the device page, **Characterization limits and source conversion**
identifies the readings available for the selected profile and axis.
The [ADIS1647x study](../research/allan/docs/horizon.md#adis1647x-figure-comparisons-at-25-c)
illustrates how the catalog [selects a fitted profile](../examples/catalog/recommendations.py)
and where the evidence ends.

To see why the long-term trend matters, open the **ICM-42688-P** baseline
and select the X-axis gyroscope. Under **Allan chart options**, choose
**Allan variance** and **Let bias keep drifting**. The two curves nearly
coincide at one second. At one hour, the random walk predicts about
55 times the baseline variance. Select **Why the drift curves separate**
for the [bias assumptions](../research/allan/docs/stress.md#persistence)
and the worked example in [Chapter 6](imu_error_model.tex).

The **Stress simulation** points check the calculation for the alternative
model. At each averaging time the [block simulator](../examples/qualification/horizon.py)
generates 16 adjacent block means per run. The [case generator](../research/allan/models/stress_cases.py)
averages the resulting Allan variances across 512 runs. Switching to
deviation takes the square root of that average. The
[verification study](../research/allan/docs/stress.md#verification-and-reproduction)
explains why this agreement alone cannot establish which model better
describes the physical sensor.

### Analytical and simulated averaging times

The analytical grid starts at the native period and reaches 86,400 s
for the current catalog. Points through 36,000 s keep their original
locations. It expands if a future
profile requires more than that for 128 sample intervals, ten decay times
or ten times the continuous white noise and random walk intersection.
The plotted time span makes no claim about manufacturer test duration.

The independent ensembles retain the original short scales and extend
toward 24 hours. The final plotted median uses the last complete
block multiple within the daily window. For the exact requested
horizons open **Numerical checks and projection tables** under **Model
assumptions** when the corresponding report has been generated.
A separate ensemble of 512 paths checks 2, 4, 8, 12 and 24 hours to the
nearest native sample. Its simulated deviation is the square root of
mean variance, which differs from the chart median. The 4–24 h values
are extrapolations for every physical device. Peak and local minimum labels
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
`PYTHONPATH=. python tests/catalog_browser.py --channel chrome`
with Playwright for Python and Chrome installed. Omit the channel to use
Playwright's Chromium. The check disables network access, navigates profiles,
exercises downloads and checks the mobile page width.

### Regenerate after changes

After editing a profile or catalog declaration, run
`python -m scripts.ci catalog` from the repository root. The builder reads
the catalog, source checks and available numerical results locally. The
comparison and index pick up new devices automatically. The slider study includes devices that share
the GS520 controls and declare a uses-estimate relationship to it.
Optional Cat assembly details live in `examples/studies/cat_specs.py`.
The full `python -m scripts.ci all` run generates the same page. GitHub
Actions uploads it as `imu-catalog` from the documentation job. A clean
checkout includes analytical accumulated errors and source readings even
when the optional numerical run reports are absent.
Opening an external reference requires internet access.

Run `python examples/qualification/qualify_catalog.py` before building the browser
to include per-profile numerical evidence. The browser builder checks
the device, profile, period and resolved configuration before embedding
a run. Expand **Simulation settings and qualification** to inspect the
summary. Its JSON is available from **Export**. Missing or incompatible results are
marked unavailable. Share the generated folder or use the standalone build.

The browser displays and exports seed 117 for a
stochastic selection. Load a downloaded JSON file with
`load_profile_document(path)`. The [qualification guide](../examples/imu_profiles/qualification.md)
explains the limits of each comparison.

## Paper and offline methodology

Open `#/methodology` for the signal path and eight interactive experiments.
The build embeds compressed datasets produced by
`examples/catalog/experiments.py`. Controls select reproducible Python
results. Expand **Figure data and controls** to download the selected
example, including its settings, units and paper section.

The HG5700 family photograph comes from Honeywell brochure
N61-2474-000-001 (June 2021), page 1. The catalog links to that page.
If the verified brochure is in `artifacts/source-pdfs/` at build time,
the builder also embeds its original JPEG for offline viewing. It never
downloads a photo. The image represents the family as a whole.

The methodology guide contains selected passages from
[the mathematical specification](imu_error_model.tex). The catalog renders
the equations as native MathML. The paper describes non-overlapping Allan
estimates in section 6.1. The native record uses overlapping estimates
from the same Python analysis API. The separate stress ensemble uses
the block estimator described in section 6.8.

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
`website/paper.html` with the source changes. A test checks the
source digest. The PDF contains the complete derivations, figures, tables
and references.
