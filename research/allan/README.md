# Catalog model audit and Allan figure study

The [coverage file](coverage.csv) records the 139 existing profiles for
64 physical devices and three reference models. Each profile has separate
gyro and acceleration rows. The [score table](scores.csv) and
[fit data](fits.json) describe additional experimental candidates.
They do not change the 136 physical-device profiles.

## Reading the audit

The two channels have the same counts of enabled terms across the hardware profiles.
All 136 include white noise. Of those, 45 include startup spread and
Gauss–Markov bias, two also include finite-band flicker, 41 include scale
error, 37 include nonlinearity, four enable clipping and one has nonzero
thermal bias and gain coefficients. None enable wandering bias, thermal
noise scaling, misalignment, off-diagonal covariance or quantization.
The schema has no separate fixed-offset or stochastic gain-drift field.
A startup draw is constant during a run. A profile called random_walk
uses published angle and velocity walks to set white noise.

The audit found reported nonzero stability with no dynamic bias in
85 hardware profiles across 50 devices. Of these, 44 are baselines.

| Baselines with omitted dynamics | Devices | Interpretation |
| --- | ---: | --- |
| ADIS16475, 16477, 16500, 16501, 16505, 16507, 16575, 16576, 16577 variants | 19 | White noise from published walks. Experimental figure comparisons below. |
| HG1120, HG1125, HG1930, HG4930 variants | 21 | Parameter tables describe grade and conditions. They do not fix the process spectrum. |
| Pulse-20, Pulse-40 V2, Pulse-80 and Pulse-80 OEM | 4 | White contribution only. Published figures recovered. No fitted dynamics applied. |

The other six are ADIS16470, HG5700AA01, BA01 and CA01, HG9900 and
Pulse-40 V1. Their noise isolation options omit dynamics included in
the baseline. HG1700 has a combined stability and repeatability budget,
so it is excluded from the separate-stability count. A blank stability
field means no separate value established here. This audit covers the
catalog evidence and 22 local PDF captures. It makes no completeness
claim about documents outside those sources.

Filter by device, profile and channel. The source fields preserve the
available catalog specifications, original units where recorded, revisions
and links. HG5700 uses the grade table on page 2 of N61-2474-000-001.
The model fields describe the resolved configuration in SI and the
evidence for using each term. A zero coefficient disables that effect
even if the physical quantity is unknown. Unset means absent or null.
A diagonal covariance may encode different white densities with no
correlation. A published clipping range provides a limit only. The actual
overload response remains unspecified. Estimate and assumed denote
engineering choices. For example, equating stability with stationary
standard deviation is an assumption. Stochastic device draws use seed 117.

## Figure sources and digitization

[Points and source hashes](points.json) record the exact figure, page,
revision, temperature, device applicability, plot rectangle in PDF points,
logarithmic bounds, original units and extracted ordinates. The source
documents are linked in the catalog bibliography and audit. Repeated
family traces are shared evidence. No raw numerical records accompanied
the archived plots.

| Analog Devices sheet | Gyroscope | Accelerometer |
| --- | --- | --- |
| 16470 C | 8 | 11 |
| 16475 D | 8–10 | 11 |
| 16477 E | 8–10 | 11 |
| 16500 A, 16501 B | 7 | 15 |
| 16505 C, 16507 A | 7–9 | 23 |
| 16575/76/77 Rev. 0 | 7–8 | 21–23 |

The extractor selects solid mean traces from vector paths, omitting
sigma envelopes. It uses X, Y and Z colors except for 16470, whose
single trace is axis-unspecified. That trace constrains a common model
and counts as one source. Sampling uses quarter decades inside the
common plotted support. Some 165xx graphs print −10 at a logarithmic
endpoint. Interior ticks 1, 10 and 100 establish the lower
endpoint as 0.1. The extractor uses that interpretation. A one-point reading offset
corresponds to roughly 3–7% vertically and 7–11% horizontally on these
plots, from ten raised to the number of decades per PDF point.
This is a sensitivity estimate. Line overlap, vector simplification,
ambiguous labels and unknown estimator variability add uncertainty.
The plotted 10-hour settling period where stated is separate from
record duration. The generic example on ADIS16501 page 15 is excluded.

## Fitting and checks

We preserve each baseline's configured white density, including diagonal
axis differences. We fit one stationary contribution jointly across axes.
Candidates use either a single Gauss–Markov process or the implementation's
normalized 16-component flicker bank with assumed time constants spanning
1–10,000 s. The latter band is a modeling choice. The search uses 25
log-spaced correlation times from 1 s to half the largest extracted time
and 201 positive amplitudes from one tenth of the training minimum to
ten times the median of the final three training ordinates across axes.
The fit minimizes RMS log10 deviation error. Variances add before the
square root. An isolated upturn does not identify a random-walk driver.
Startup bias cancels. No extra drift budget was stacked on top of flicker.

Even-indexed points train the candidate. Odd-indexed points screen it.
These correlated points from the same printed curve cannot validate a
population of sensors. The engineering screen requires RMS below 0.15
decades and at least a 20% improvement over both current and white-only
models. A time constant at either search boundary fails. Thirteen devices
pass on both channels. The acceleration fits for 16500, 16501, 16507-1/-2/-3
and 16577-2/-3 reach the upper bound. Their diagnostics remain visible
and profile exports are withheld.

The simulation columns compare the median of 21 independent native-block
runs per scale against the figure and analytical candidate at the same
averaging times, using log interpolation of the references inside their
support. See [the estimator and covariance contract](../../docs/catalog.md#reading-the-multiscale-allan-plots).
The study seed is CRC32 of the device ID followed by /figure-fit.
Scores are in decades. A score of 0.1 corresponds to a multiplicative
factor of about 1.26. Short and long time residuals can differ substantially.

- **ADIS16470** uses a fitted gyro flicker target of 8.78 °/h over
  0.0316–3,162 s of extracted support. The current baseline assigns the
  same 8 °/h magnitude to both stationary drift and flicker, risking
  overlap. The candidate uses flicker alone with white noise.

- **ADIS16475-1** uses a fitted gyro stationary spread of 4.72 °/h and
  correlation time of about 2,459 s over 0.01–10,000 s. Its published
  stability remains 2 °/h. The shared fit does not reproduce all axis
  differences or the final X-axis downturn.

- **Pulse-80** retains 0.010 °/√h and 0.1 °/h from the selected support
  data and current sheet.
  The earlier local MK062EN v1.2 (March 2025) reports 0.012 °/√h and
  0.05 °/h. No August 2025 edition was verified here. Neither combination
  identifies a correlation time or flicker band. No fit was generated.

## Characterization clips

The [crop manifest](clips.json) records the source SHA-256, edition, direct
URL, archived copy where available, and the exact image or PDF rectangle.
Page numbers start at one. Both rectangles use the original top-left origin.
The crop includes labels. The frame identifies the inner plotting area
where recorded. The SBG log ticks pair a source pixel coordinate with a
printed value. The two-pixel reading allowance concerns grid placement
only. It does not quantify uncertainty in a digitized trace.

With PyMuPDF installed, run from the repository root.

```sh
python -m research.allan.clip --fetch
```

Omit `--fetch` for offline use with cached files under `artifacts/source-pdfs`
and `artifacts/source-images`. A changed edition fails hash verification.
Open `artifacts/characterization-clips/index.html` or unpack the adjacent
ZIP. Its copy of the manifest adds output hashes. PDF rendering at 216 dpi
can vary by renderer version. Native attachments are copied byte for byte.

- **SBG** supplies separate gyro and accelerometer Allan deviation figures
  in the Pulse-20, Pulse-40 OEM and Pulse-80 guides. The Box and OEM
  Pulse-80 guides link to the same files. Count those figures once.
  These are mean and spread traces by axis. Test records and the statistical
  population behind the spread remain unverified. Two archived Pulse-40
  V1 leaflets are separate legacy evidence. Their variance heading and
  unsquared units require clarification.

- **Honeywell** tables cover the 21 related catalog variants across HG1120,
  HG1125, HG1930 and HG4930. A device list indicates relevance only.
  The June 2017 HG4930 guide figures 2–5 show gain and phase versus
  frequency. They cannot identify bias dynamics. No grade-specific Allan
  curves were verified in these sources.

- **Analog Devices** crops use the original frames in [points.json](points.json).
  The figure study below documents interpretation and fitting limits.

## Reproduction

Run from the repository root in the project environment with the package
installed. Only the first command requires the hash-matched local PDFs
under artifacts/source-pdfs and optional PyMuPDF. The committed digitization
allows the other steps to run offline without a PDF dependency.

```sh
python research/allan/digitize.py
python -m research.allan.audit
python -m research.allan.fit
python -m scripts.ci catalog
```

Device charts display the figure points as diamonds. Under **Error
contributions and reference data**, select **Toggle experimental fit**.
Under **Manufacturer curves and experimental fits**, download the study
or a screened candidate in the existing profile JSON format.
