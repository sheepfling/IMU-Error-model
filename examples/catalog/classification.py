"""Catalog reading guide. Classify active terms separately from the evidence for them."""

from dataclasses import asdict, dataclass
from typing import Literal


@dataclass(frozen=True)
class Field:
    title: str
    meaning: str
    values: dict[str, tuple[str, str]]
####


BASIS = {
    "source": ("Source-supported", "A specification or reported reading supplies the input, possibly after unit conversion. This does not validate the complete model."),
    "fit": ("Fitted", "A study fitted coefficients to observations. The fit applies to that experiment and its assumptions."),
    "estimate": ("Estimated", "An engineering estimate interprets a specification. It is not a direct measurement of this parameter."),
    "assumed": ("Assumed", "The model supplies a value or convention that the source does not establish."),
    "proxy": ("Proxy", "A component or another device supplies inputs. The target assembly can behave differently."),
    "unknown": ("Unknown", "The term is enabled but the parameter origin is unresolved."),
    "off": ("Not modeled", "The selected configuration omits this mechanism, even if a source discusses it."),
    "na": ("Not applicable", "A physical evidence claim does not apply to this reference."),
}
FIELDS = {
    "evidence": Field("Evidence", "How a value was obtained. These labels describe provenance, not a quality ranking.", {
        "fitted": BASIS["fit"],
        "published": ("Published", "Stated in manufacturer documentation. Check the edition and test conditions."),
        "reported": ("Reported", "Recorded in a study or other supporting document."),
        "derived": ("Derived", "Calculated from other inputs. Their assumptions carry through the conversion."),
        "inferred": ("Inferred", "Indirect evidence suggests the value without stating it explicitly."),
        "proxy": BASIS["proxy"], "assumed": BASIS["assumed"], "estimate": BASIS["estimate"],
        "unknown": ("Unknown", "The available records do not establish this value."),
        "conflict": ("Conflict", "Sources disagree. Check the editions and measurement conditions before using a value."),
    }),
    "window": Field("Spectral window", "A window weights samples within one FFT segment. Tapering the ends reduces leakage into neighboring frequencies but spreads a narrow peak over more bins.", {
        "hann": ("Periodic Hann", "Tapers the segment edges. Welch averages spectra from overlapping segments to reduce scatter. This catalog removes each segment mean and overlaps adjacent segments by half."),
        "rectangular": ("Rectangular", "Weights every sample equally. The catalog uses this for the short FFT amplitude plot. A tone between bins can leak into nearby bins."),
        "hamming": ("Hamming", "An alternative taper with nonzero ends. It suppresses nearby sidelobes and is not used in these plots."),
    }),
    "averaging": Field("Allan averaging time", "An Allan window spans τ seconds. The estimator compares the means of adjacent windows. This is different from weighting samples for a spectrum.", {
        "native": ("Native rate", "Each successive pair advances one sample. Many pairs overlap and their differences are correlated."),
        "blocks": ("Multiscale", "A block represents several native samples at longer scales. Pairs advance one block. Each scale uses its own simulated runs."),
    }),
    "draw": Field("Scenario or draw", "An assumed scenario explores a set of inputs. It does not establish a measured hardware limit.", {
        "scenario": ("Scenario", "Uses a predefined combination of settings. Nominal values are the mode of the assumed triangular distributions."),
        "seed": ("Seeded draw", "A device seed repeats a draw of uncertain parameters. The measurement seed separately controls noise within the run."),
    }),
    "scope": Field("Model scope", "Additive stochastic processes in the selected profile. This describes inclusion, not quality. Electronics and deterministic errors are listed separately.", {
        "white": ("White noise only", "Independent sample noise. No startup distribution or evolving bias contributes."),
        "startup": ("Includes startup bias", "A random offset persists through each run. No evolving bias is included."),
        "dynamic": ("Includes time-varying bias", "One or more bias processes evolve during a run. Their timing may be assumed."),
        "none": ("No additive noise", "No additive stochastic terms are active. Other deterministic effects may remain."),
        "ideal": ("Ideal reference", "An intentional zero-error control without a physical sensor claim."),
    }),
    "basis": Field("Parameter basis", "Origin of the selected noise inputs. Other mechanisms can have different evidence.", BASIS),
    "provenance": Field("Source provenance", "Where the white-noise input comes from. A citation alone does not establish accuracy.", {
        "walk": ("Random walk", "Converted from a walk coefficient. Check whether the coefficient itself was estimated."),
        "density": ("Noise density", "Converted from density using the stated sampling convention."),
        "study_noise": ("Experimental study", "Noise reported for a specific sensor recording."),
        "figure_fit": ("Figure fit", "A catalog fit to manufacturer Allan readings at 25 °C. See individual terms for retained specification inputs."),
        "study_fit": ("Study fit", "A fitted profile uses a study’s noise or bias coefficients."),
        "assembly_fit": ("Assembly fit", "A recording of an integrated assembly supplies fitted coefficients."),
        "component_proxy": ("Component proxy", "Component data stand in for the assembly."),
        "scenario_proxy": ("Scenario proxy", "A related unit supplies context for assumed values."),
        "assumption": ("Engineering assumption", "An illustrative input without matched measurement evidence."),
        "extension": ("External profile", "See the extension’s own documentation for the parameter basis."),
        "zero": ("Ideal control", "No physical source is required."),
    }),
    "long": Field("Long-term behavior", "What is known about bias evolution. A single stability number cannot establish drift timing.", {
        "partial": ("Source readings only", "A matching Allan curve provides samples. The profile omits bias evolution."),
        "unknown": ("Not characterized", "No matching time-dependent bias evidence is established."),
        "modeled": ("Modeled, unvalidated", "The profile includes dynamics. Its long-run behavior depends on the assumed process."),
        "fit": ("Study fit", "The run uses fitted dynamics. Persistence beyond the study remains uncertain."),
        "na": BASIS["na"],
    }),
    "validation": Field("Physical duration validated", "Elapsed time for which independent physical tests establish prediction accuracy. Numerical checks and Allan intervals cannot establish this.", {
        "unknown": ("Not established", "No validated physical duration is recorded. This does not imply a short safe interval."),
        "known": ("Documented duration", "Only the independently validated elapsed time and test conditions apply."),
        "na": BASIS["na"],
    }),
    "fit": Field("Experimental fit", "Relationship of a study to the selected profile. An optional overlay never changes the selected model.", {
        "figure_fit": ("Recommended figure fit", "Uses reviewed 25 °C Allan curves. Independent elapsed-time accuracy remains unverified."),
        "reported_fit": ("Reported fit", "Uses coefficients from a study. Validation on another run is separate."),
        "experimental": ("Separate experiment", "A fit passed a comparison screen but remains outside the baseline."),
        "withheld": ("Fit withheld", "Evidence does not justify adopting the candidate."),
        "comparison_only": ("Comparison only", "Source readings are available for comparison without an accepted fit."),
        "inputs_only": ("Inputs only", "Source parameters do not establish an experimental fit."),
        "proxy": BASIS["proxy"], "reference": BASIS["na"], "assumption": BASIS["assumed"],
        "unknown": ("Unreviewed", "No fit review is available."),
    }),
    "projection": Field("Projection support", "How prediction times relate to source readings. Even inside a source interval, agreement is not guaranteed.", {
        "partial": ("Partial model", "Only configured noise terms are evaluated. No physical validity interval is implied."),
        "outside": ("Includes extrapolation", "Model points before, after or in gaps between source segments lack matching observations."),
        "inside": ("Within source span", "Model times fall inside the sampled span. This is not a validation interval."),
        "model": ("Model only", "There is no matching curve for the selected channel."),
    }),
}
# The keys below are emitted by terms(). Disabled fields do not inherit source evidence.
MECHANISMS = {
    "white": ("White noise", "Short-term independent sample noise.", ["white"]),
    "startup": ("Startup bias", "A random offset drawn when a run starts.", ["turn_on"]),
    "dynamic": ("Time-varying bias", "Any active drift, flicker or bias walk. Inspect the individual rows for mixed inputs.", ["gauss_markov", "flicker", "rate_random_walk"]),
    "drift": ("Gauss–Markov bias", "Correlated bias with a restoring time scale.", ["gauss_markov"]),
    "flicker": ("Flicker bias", "Bias fluctuations across a finite band of time scales.", ["flicker"]),
    "walk": ("Rate random walk", "Diffusing bias without a restoring force.", ["rate_random_walk"]),
    "scale": ("Scale-factor errors", "A fixed fractional gain error.", ["scale"]),
    "nonlinear": ("Nonlinearity", "Signal-dependent gain relative to full scale.", ["nonlinearity"]),
    "misalignment": ("Misalignment", "Axis rotation or coupling from mounting errors.", ["misalignment"]),
    "thermal": ("Thermal effects", "Temperature-dependent bias, gain or noise.", ["thermal_bias", "thermal_bias_quadratic", "thermal_scale", "thermal_noise"]),
    "cross": ("Cross-axis covariance", "Nonzero off-diagonal covariance couples axes. Diagonal variances alone do not.", ["cross_axis"]),
    "quantization": ("Quantization", "Rounding to a configured output step.", ["quantization"]),
    "clipping": ("Clipping", "Enabled saturation at the configured range. A range alone does not enable clipping.", ["saturation"]),
    "filter": ("Filtering", "A modeled sensor filter. Sampling at a chosen rate does not establish a filter response.", []),
}


def vocabulary() -> dict:
    fields = {k: asdict(v) for k, v in FIELDS.items()}
    for key, (title, meaning, terms) in MECHANISMS.items():
        fields[key] = dict(title=title, meaning=meaning, terms=terms, values=BASIS)
    ####
    return fields
####


Basis = Literal["off", "source", "proxy", "fit", "assumed", "estimate", "unknown"]


def parameter_basis(term: str, status: str, origin: str) -> Basis:
    if status == "fitted":
        return "fit"
    ####
    if status.startswith("disabled"):
        return "off"
    ####
    if status == "proxy" or (term == "white" and origin in {"component_proxy", "scenario_proxy"}):
        return "proxy"
    ####
    if term in {"white", "rate_random_walk"} and origin in {"study_fit", "assembly_fit"}:
        return "fit"
    ####
    if status in {"reported", "derived", "published"}:
        return "source"
    ####
    if status == "estimate":
        return "estimate"
    ####
    if status == "assumed":
        return "assumed"
    ####
    return "unknown"
####
