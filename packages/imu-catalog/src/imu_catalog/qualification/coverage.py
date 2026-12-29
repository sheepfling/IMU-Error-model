"""Two separate questions for catalog users, without selecting a different profile."""

from dataclasses import dataclass

from ..catalogs import Catalog, catalog
from .ledger import ChannelEvidence, load_evidence
from .scenarios import run_scenario, stress_case


@dataclass(frozen=True)
class ModelCoverage:
    """Reviewed inputs and alternatives for one profile. Times are isolated Allan checks.

    A match requires primary XYZ readings for both channels. Missing readings,
    provisional traces and a disagreement on any available repeat block a match.
    The long-run label describes what can be simulated, never a hardware rating.
    """

    device: str
    profile: str
    draw_seed: int | None
    short_basis: str
    source_device: str | None
    short_check: str
    close_xyz_s: tuple[int, ...]
    gyro_terms: tuple[str, ...]
    accel_terms: tuple[str, ...]
    long_basis: str
    scenario_kind: str | None
    limitation: str
    physical_run_limit_s: None = None
    stress_kind: str | None = None
    stress_donor: str | None = None
####


def _check(channels: tuple[ChannelEvidence, ...], seconds: int) -> str:
    """Summarize the nearest source readings without interpolating measurements."""
    outcomes = set()
    for channel in channels:
        fig = channel.figure
        if not fig:
            outcomes.add("No figure")
            continue
        ####
        if fig.provisional:
            outcomes.add("Provisional")
            continue
        ####
        if set(fig.axes) != set("XYZ"):
            outcomes.add("Partial axes")
        ####
        for local in fig.at(seconds).values():
            if local.status in ("underpredicts", "overpredicts", "mixed"):
                outcomes.add("Mismatch")
            elif local.status != "close" or local.edge_sensitive:
                outcomes.add("Inconclusive")
            ####
        ####
        for study in channel.repeats:
            sample = study.at(seconds)
            if sample.available != sample.close:
                outcomes.add("Repeat disagreement")
            ####
        ####
    ####
    for status in ("Provisional", "Mismatch", "Repeat disagreement", "Partial axes", "Inconclusive", "No figure"):
        if status in outcomes:
            return status
        ####
    ####
    return "XYZ agreement"
####


def model_coverage(device: str, profile: str = "nominal", *, index: Catalog = catalog) -> ModelCoverage:
    """Review the selected catalog configuration, using the ledger draw for stochastic profiles.

    An unreviewed extension raises KeyError. No grade, source, horizon or
    alternative is inferred from the manufacturer or a similar identifier.
    """
    gyro = load_evidence(device, profile, sensor="gyro", index=index)
    accel = load_evidence(device, profile, sensor="accel", index=index)
    return _coverage(gyro, accel, index=index)
####


def _coverage(gyro: ChannelEvidence, accel: ChannelEvidence, *, index: Catalog) -> ModelCoverage:
    """Summarize the same matched pair used to resolve a model guide."""
    row, scope = gyro.review, gyro.scope
    device,profile = row.device,row.profile
    if row.decision == "reference":
        raise ValueError("Coverage is defined only for hardware profiles")
    ####
    basis = {
        "walk": "Random walk specification", "density": "Noise density specification",
        "component_proxy": "Component proxy", "study_fit": "Reported study fit",
        "study_noise": "Study noise", "assembly_fit": "Assembly study fit",
        "scenario_proxy": "GS520 assumptions", "assumption": "Engineering assumptions",
    }[row.noise_input]
    checks = {t: _check((gyro, accel), t) for t in (1, 10, 60, 300, 900, 1800, 3600, 7200, 14400, 28800, 43200, 86400)}
    case = run_scenario(device, profile, index=index)
    stress = stress_case(device, profile, index=index)
    terms = scope.gyro.terms, scope.accel.terms
    if case:
        long_basis = case.label
        limitation = case.warning
    elif all(set(sensor).intersection(("drift", "walk", "flicker")) for sensor in terms):
        long_basis = "Configured bias dynamics"
        limitation = scope.restriction
    elif stress:
        long_basis, limitation = stress.label, stress.warning
    elif profile in ("band_density", "random_walk"):
        long_basis = "Isolated white input"
        limitation = "Check the nominal profile separately. Its slow terms cannot be assumed for this input."
    else:
        long_basis = "Missing bias dynamics"
        limitation = (
            "The slow terms failed to reproduce both sensors reliably. The white curve alone cannot predict drift."
            if row.decision == "withheld" else row.reason
        )
    ####
    return ModelCoverage(
        row.device, profile, row.draw_seed, basis, row.source_device,
        checks[1], tuple(t for t, status in checks.items() if status == "XYZ agreement"),
        *terms, long_basis, case.kind if case else None, limitation,
        stress_kind=stress.kind if stress else None, stress_donor=stress.donor_device if stress else None,
    )
####
