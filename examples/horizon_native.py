"""Stream fixed-period, zero-input IMU errors in native sample order."""

import hashlib
import json
from pathlib import Path

import numpy as np

from imu_error_model import ImuConfig, ImuModel
from imu_error_model.checkpoint import ImuModelCheckpoint
from imu_error_model.distortions import clip, quantize
from imu_error_model.processes import flicker_component_parameters, gauss_markov_parameters

SENSORS = ("accelerometer", "gyroscope")
TIMES = (1, 10, 60, 300, 900, 1800, 3600, 7200)
ROOT = Path(__file__).resolve().parents[1]
ENGINE = hashlib.sha256(
    Path(__file__).read_bytes() + b"".join(p.read_bytes() for p in sorted((ROOT / "src/imu_error_model").glob("*.py")))
).hexdigest()


def fingerprint(config: ImuConfig, dt: float, seed: int) -> str:
    return hashlib.sha256(repr((config.model_dump_json(), dt, seed, ENGINE, np.__version__)).encode()).hexdigest()
####




def propagate(z: np.ndarray, initial: np.ndarray, phi: float) -> np.ndarray:
    """Vectorized first-order recurrence. Limit exponential rescaling on fast modes."""
    if not phi:
        return z
    ####
    size = len(z) if phi == 1 else max(1, int(20 / -np.log(phi)))
    for start in range(0, len(z), size):
        part = z[start : start + size]
        part[0] += phi * initial
        if phi == 1:
            np.cumsum(part, axis=0, out=part)
        else:
            power = (phi ** np.arange(len(part)))[:, None]
            np.cumsum(part / power, axis=0, out=part)
            part *= power
        ####
        initial = part[-1]
    ####
    return z
####




class Native:
    """Batched SI specialization of measure for zero truth and no temperature input."""

    def __init__(self, state: ImuModelCheckpoint, dt: float):
        self.base = state
        self.dt = dt
        self.rng = ImuModel.from_checkpoint(state).rng
        self.config = (state.config.accelerometer, state.config.gyroscope)
        self.offset = np.array([state.accelerometer_turn_on_bias, state.gyroscope_turn_on_bias])
        self.states = {}
        self.modes = []
        self.white = {}
        # Draw order matches measure: two biases, two flicker banks, white, then walks.
        for field in ("bias", "flicker_states", "white", "walk"):
            for i, c in enumerate(self.config):
                key = SENSORS[i] + "_" + field
                if field == "white":
                    if c.noise_covariance is not None:
                        # Generator.multivariate_normal uses the SVD square root.
                        _, s, v = np.linalg.svd(np.array(c.noise_covariance) / dt)
                        self.white[i] = np.sqrt(s)[:, None] * v
                    elif c.white_noise_density:
                        self.white[i] = np.eye(3) * c.white_noise_density / np.sqrt(dt)
                    ####
                    continue
                ####
                if field == "flicker_states":
                    components = list(zip(*flicker_component_parameters(c), strict=True))
                elif field == "bias":
                    components = [(c.bias_correlation_time, c.bias_std)] if np.any(c.bias_std) else []
                else:
                    components = [(None, c.bias_random_walk_density)] if np.any(c.bias_random_walk_density) else []
                ####
                if components:
                    self.states[key] = np.array(getattr(state, key)).reshape(-1, 3)
                ####
                for j, (time, std) in enumerate(components):
                    phi, var = gauss_markov_parameters(std, time, dt)
                    self.modes.append((i, key, j, phi, np.sqrt(var)))
                ####
            ####
        ####
    ####


    def checkpoint(self, timestamp: float) -> ImuModelCheckpoint:
        data = self.base.model_dump()
        for key, values in self.states.items():
            data[key] = values.tolist() if key.endswith("states") else values[0].tolist()
        ####
        data.update(previous_timestamp=timestamp, rng_state=self.rng.bit_generator.state)
        return ImuModelCheckpoint.model_validate(data)
    ####


    def sample(self, n: int) -> tuple[np.ndarray, np.ndarray]:
        z = self.rng.standard_normal((n, len(self.modes) + len(self.white), 3))
        values = np.broadcast_to(self.offset, (n, 2, 3)).copy()
        k = 0
        for i, key, j, phi, sd in self.modes:
            if key.endswith("_walk"):
                continue
            ####
            y = propagate(z[:, k] * sd, self.states[key][j], phi)
            self.states[key][j] = y[-1]
            values[:, i] += y
            k += 1
        ####
        for i, root in self.white.items():
            values[:, i] += z[:, k] @ root
            k += 1
        ####
        for i, key, j, phi, sd in self.modes:
            if key.endswith("_walk"):
                y = propagate(z[:, k] * sd, self.states[key][j], phi)
                self.states[key][j] = y[-1]
                values[:, i] += y
                k += 1
            ####
        ####
        clipped = np.zeros((2, 3), dtype=int)
        for i, c in enumerate(self.config):
            if c.apply_clipping:
                limited = clip(values[:, i], c.measurement_range)
                clipped[i] = (limited != values[:, i]).sum(axis=0)
                values[:, i] = limited
            ####
            if c.quantization_step is not None:
                values[:, i] = quantize(values[:, i], c.quantization_step)
            ####
        ####
        return values.reshape(n, 6), clipped.ravel()
    ####
####





def continuous(cfg: ImuConfig, dt: float, seed: int) -> dict:
    model = ImuModel(cfg, np.random.default_rng(seed))
    zero, rot = np.zeros(3), np.eye(3)
    model.measure(0.0, zero, rot)
    stream = Native(model.snapshot(), dt)
    hz = round(1 / dt)
    if not np.isclose(hz * dt, 1, rtol=1e-6):
        raise ValueError("This fixed grid requires a near-integer output rate")
    ####
    count = round(TIMES[-1] / dt)
    if count != hz * TIMES[-1]:
        raise ValueError("Two-hour sample count cannot be represented by one-second blocks")
    ####
    means = np.empty((TIMES[-1], 6))
    displacement = np.empty((TIMES[-1], 3))
    weights = (hz - np.arange(hz) - 0.5) * dt**2
    clipped = np.zeros(6, dtype=int)
    errors = []
    for start, stop in ((0, 3600), (3600, 7199), (7199, 7200)):
        state = stream.checkpoint(start * hz * dt)
        scalar = ImuModel.from_checkpoint(ImuModelCheckpoint.model_validate_json(state.model_dump_json()))
        resumed = Native(state, dt)
        probe = min(32, hz)
        uninterrupted, _ = stream.sample(probe)
        stream = resumed
        for first in range(start, stop, max(1, 32768 // hz)):
            end = min(stop, first + max(1, 32768 // hz))
            samples, hits = stream.sample((end - first) * hz)
            if first == start:
                expected = []
                for j in range(probe):
                    out = scalar.measure((first * hz + j + 1) * dt, zero, rot).to_si(cfg)
                    expected.append(np.r_[out.acceleration, out.angular_rate])
                ####
                np.testing.assert_array_equal(uninterrupted, samples[:probe])
                np.testing.assert_allclose(samples[:probe], expected, atol=1e-10, rtol=1e-7)
                errors.append(float(np.max(np.abs(samples[:probe] - expected))))
            ####
            clipped += hits
            if not np.isfinite(samples).all():
                raise ValueError("Nonfinite output")
            ####
            blocks = samples.reshape(end - first, hz, 6)
            means[first:end] = blocks.mean(axis=1)
            displacement[first:end] = np.einsum("i,bij->bj", weights, blocks[:, :, :3])
        ####
    ####
    sums = np.vstack([np.zeros(6), np.cumsum(means, axis=0)])
    positions = np.cumsum(displacement + sums[:-1, :3] * (hz * dt) ** 2, axis=0)
    allan = {}
    for m in (1, 10, 60, 300, 450):
        diff = (sums[2 * m :] - 2 * sums[m:-m] + sums[: -2 * m]) / m
        allan[m] = np.sqrt(np.mean(diff**2, axis=0) / 2).tolist()
    ####
    return dict(
        samples=count,
        duration_s=count * dt,
        clipped=clipped.tolist(),
        check_max_abs=errors,
        integral=(sums[list(TIMES)] * (hz * dt)).tolist(),
        position_m=positions[np.asarray(TIMES) - 1].tolist(),
        allan=allan,
        block_s=hz * dt,
        seed=seed,
        config_key=fingerprint(cfg, dt, seed),
    )
####




def run(key: tuple[str, str, bool]) -> str:
    from imu_error_model import catalog
    from zlib import crc32

    name, profile, draw = key
    p = catalog[name].resolve(profile, seed=117 if draw else None)
    result = continuous(p.config, p.sample_period_s, crc32((name + "/" + profile).encode()))
    path = Path("artifacts/native-horizon") / f"{name}-{profile}.json"
    path.write_text(json.dumps(result, allow_nan=False))
    return name
####




if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor
    from imu_error_model import catalog

    Path("artifacts/native-horizon").mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(6) as pool:
        for name in pool.map(run, [(o.device, o.profile, o.requires_seed) for o in catalog.offerings()]):
            print(name, flush=True)
        ####
    ####
####
