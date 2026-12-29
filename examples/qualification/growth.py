"""Numerical ensemble checks for the six-axis long-run sensitivities."""

import json
from pathlib import Path

import numpy as np

from examples.qualification.horizon import RUNS, WINDOWS, window
from imu_catalog.qualification import RunScenario
from research.ingestion import review
from research.allan.validation.replay import integral_rtol


def report(seed: int = 72190) -> dict:
    """Return native-block Allan and first-integral statistics keyed by model and channel, in SI."""
    cases = {}
    rng = np.random.default_rng(seed)
    # Consume nominal cases first to preserve the original seeded ensemble.
    for (name, profile), record in sorted(review().profiles.items(), key=lambda item: (item[0][1] != "nominal", item[0])):
        if record.comparison.decision == "reference":
            continue
        ####
        roles = record.comparison.growth_roles()
        for role in roles:
            case = record.comparison.opt_in[role]
            assert isinstance(case, RunScenario)
            dt = case.document.sample_period_s
            checks = {}
            for key, field in (("gyroscope", "scenario_gyro_rad"), ("accelerometer", "scenario_accel_m_s")):
                rows = []
                for hours in (2, 4, 8, 12, 24):
                    sample = case.comparison_at(hours * 3600)
                    assert sample is not None
                    block = window(getattr(case.config, key), dt, round(sample.seconds / dt), rng)
                    np.testing.assert_allclose(
                        block["sigma"][1],
                        getattr(sample, field),
                        rtol=integral_rtol(getattr(case.config, key), dt, sample.seconds),
                        atol=0,
                    )
                    rows.append(
                        dict(
                            hours=hours,
                            tau_s=block["tau_s"],
                            record_s=block["record_s"],
                            allan_sigma=block["sigma"][0],
                            allan_rms=block["rms"][0],
                            integral_sigma=block["sigma"][1],
                            integral_rms=block["rms"][1],
                        )
                    )
                ####
                checks[key] = rows
            ####
            key = name if profile == "nominal" else f"{name}/{profile}"
            cases[key if len(roles) == 1 else f"{key}/{role}"] = dict(
                role=role, case=case.model_dump(mode="json"), checks=checks
            )
        ####
    ####
    return dict(
        seed=seed,
        runs=RUNS,
        windows=WINDOWS,
        cases=cases,
        scope="Unqualified additive simulations. Allan uses adjacent blocks. Integral uses only the first block.",
    )
####


if __name__ == "__main__":
    path = Path("artifacts/growth-checks.json")
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(report(), allow_nan=False, indent=2) + "\n")
    print(path)
####
