"""Independent native-block ensembles for the offline Allan figures (paper §§4, 6)."""

from hashlib import sha256
from pathlib import Path

import numpy as np

from imu_error_model.analysis import allan_variance
from imu_error_model.config import AxisConfig, ImuConfig
from imu_catalog.qualification.transitions import density_covariance
from imu_error_model.processes import flicker_component_parameters, gauss_markov_parameters
from imu_catalog.quantities import Specification

from examples.catalog.experiments import ou_variance

VERSION = 1
# Display horizon covers ten times the longest stationary time in the catalog.
# The independent simulation budget is in averaging seconds, not record seconds.
DAY_SECONDS = 86_400.0
# Keep existing samples and seeded block sizes before extending to one day.
PREVIOUS_GRID_END = 36_000.0
PREVIOUS_ENSEMBLE_END = 10_000.0
RUNS = 21
BLOCKS = 1024
CHANNELS = [f"{sensor} {letter}" for sensor in ("Accel", "Gyro") for letter in "XYZ"]
FACTORS = np.array([1.0] * 3 + [np.rad2deg(1.0)] * 3)
ROOT = Path(__file__).resolve().parents[2]
IMPLEMENTATION = sha256(
    b"".join(
        p.read_bytes()
        for p in [
            Path(__file__),
            Path(__file__).with_name("experiments.py"),
            *sorted((ROOT / "packages").glob("*/src/*/**/*.py")),
        ]
    )
).hexdigest()


class Ensemble(Specification):
    version: int
    implementation: str
    numpy_version: str
    cache_key: str
    seed: int
    runs: int
    blocks: int
    dt: float
    estimator: str
    scope: str
    tau: list[float]
    block_size: list[int]
    cluster_size: list[int]
    differences: list[int]
    duration_s: list[float]
    variance: dict[str, list[list[float]]]
    deviation: dict[str, list[list[float]]]
####




class Landmark(Specification):
    label: str
    seconds: float
####




class Prediction(Specification):
    tau: list[float]
    values: dict[str, list[float]]
    components: dict[str, dict[str, list[float]]]
    landmarks: dict[str, list[Landmark]]

    def minima(self) -> dict[str, list[float]]:
        """Map channels to interior minima in seconds. Endpoints carry no evidence of a turn."""
        return {
            key: [point.seconds for point in marks if point.label == "Local minimum"]
            for key, marks in self.landmarks.items()
        }
    ####
####









def horizon(config: ImuConfig) -> float:
    """At least a minute, ten decay times, or a decade past a walk crossover."""
    end = 60.0
    for cfg in (config.accelerometer, config.gyroscope):
        if np.any(cfg.flicker_bias_std):
            end = max(end, 10 * (cfg.flicker_max_correlation_time or 0.0))
        ####
        for walk, n in zip(
            np.broadcast_to(cfg.bias_random_walk_density, (3,)), np.sqrt(density_covariance(cfg).diagonal()), strict=True
        ):
            if walk:
                end = max(end, 10 * np.sqrt(3) * n / walk)
            ####
        ####
        for sigma, n in zip(
            np.broadcast_to(cfg.bias_std, (3,)), np.sqrt(density_covariance(cfg).diagonal()), strict=True
        ):
            if sigma:
                end = max(
                    end, 10 * cfg.bias_correlation_time if cfg.bias_correlation_time else 10 * np.sqrt(3) * n / sigma
                )
            ####
        ####
    ####
    return end
####




def landmarks(tau: np.ndarray, terms: dict[str, np.ndarray], total: np.ndarray) -> list[Landmark]:
    """Bracket changes in the largest independent variance, excluding flicker subterms."""
    if not terms:
        return []
    ####
    names = list(terms)
    dominant = np.argmax(list(terms.values()), axis=0)
    result = []
    for j in np.flatnonzero(np.diff(dominant)):
        a, b = names[dominant[j]], names[dominant[j + 1]]
        y = np.log(terms[a][j : j + 2] / terms[b][j : j + 2])
        point = np.exp(np.interp(0.0, y[::-1], np.log(tau[j : j + 2])[::-1]))
        result.append(Landmark(label=f"{a} → {b}", seconds=point))
    ####
    if "Gauss–Markov" in terms:
        i = int(np.argmax(terms["Gauss–Markov"]))
        if 0 < i < len(tau) - 1:
            result.append(Landmark(label="Gauss–Markov peak", seconds=tau[i]))
        ####
    ####
    if set(terms) == {"White model", "Rate random walk"}:
        # W/τ + Rτ has its minimum where the two variances cross. This also
        # resolves a turn between the first (or last) two grid samples.
        time = tau[0] * np.sqrt(terms["White model"][0] / terms["Rate random walk"][0])
        if tau[0] < time < tau[-1]:
            result.append(Landmark(label="Local minimum", seconds=time))
        ####
    else:
        for i in np.flatnonzero((total[1:-1] < total[:-2]) & (total[1:-1] < total[2:])) + 1:
            # Interpolate the vertex locally in log space, including where
            # the spacing changes. Neither the model nor plotted samples change.
            x = np.log(tau[i - 1:i + 2] / tau[i])
            y = np.log(total[i - 1:i + 2] / total[i])
            left, right = y[0] / x[0], y[2] / x[2]
            vertex = (x[0] * right - x[2] * left) / (2 * (right - left))
            result.append(Landmark(label="Local minimum", seconds=tau[i] * np.exp(vertex)))
        ####
    ####
    return result
####




def predictions(config: ImuConfig, dt: float, *, window_s: tuple[float, float] | None = None) -> tuple[Prediction, Prediction]:
    if window_s is not None:
        low, high = window_s
        if not dt <= low < high <= DAY_SECONDS:
            raise ValueError("Invalid Allan comparison window")
        ####
        tau = np.geomspace(low, high, 241)
    else:
        tau = np.geomspace(dt, max(PREVIOUS_GRID_END, dt * 128, horizon(config)), 241)
        if tau[-1] < DAY_SECONDS:
            tau = np.concatenate((tau, np.geomspace(tau[-1], DAY_SECONDS, 13)[1:]))
        ####
    ####
    components: dict[str, dict[str, list[float]]] = {}
    totals: dict[str, list[float]] = {}
    changes: dict[str, list[Landmark]] = {}
    for k, cfg in enumerate((config.accelerometer, config.gyroscope)):
        times, stds = flicker_component_parameters(cfg)
        levels = np.broadcast_to(stds[:, None], (len(times), 3)) if stds.ndim == 1 else stds
        for j, (sigma, q) in enumerate(
            zip(np.broadcast_to(cfg.bias_std, (3,)), density_covariance(cfg).diagonal(), strict=True)
        ):
            i = 3 * k + j
            key = CHANNELS[i]
            terms: dict[str, np.ndarray] = {}
            if q > 0:
                terms["White model"] = q / tau
            ####
            if sigma > 0:
                if cfg.bias_correlation_time:
                    terms["Gauss–Markov"] = ou_variance(tau, cfg.bias_correlation_time, sigma)
                else:
                    terms["Rate random walk"] = sigma**2 * tau / 3
                ####
            ####
            walk = np.broadcast_to(cfg.bias_random_walk_density, (3,))[j]
            if walk:
                terms["Rate random walk"] = walk**2 * tau / 3
            ####
            bank = {f"Flicker · {time:.5g} s": ou_variance(tau, time, std) for time, std in zip(times, levels[:, j], strict=True) if std > 0}
            if bank:
                terms["Flicker"] = np.sum(list(bank.values()), axis=0)
            ####
            if not terms:
                continue
            ####
            total = np.sum(list(terms.values()), axis=0)
            totals[key] = (total * FACTORS[i] ** 2).tolist()
            changes[key] = landmarks(tau, terms, total)
            components[key] = {name: (values * FACTORS[i] ** 2).tolist() for name, values in (terms | bank).items()}
        ####
    ####
    variance = Prediction(tau=tau.tolist(), values=totals, components=components, landmarks=changes)
    deviation = Prediction(
        tau=tau.tolist(),
        values={k: np.sqrt(v).tolist() for k, v in totals.items()},
        components={k: {name: np.sqrt(v).tolist() for name, v in terms.items()} for k, terms in components.items()},
        landmarks=changes,
    )
    return deviation, variance
####




def block_transition(dt: float, time: float | None, size: int) -> tuple[np.ndarray, np.ndarray]:
    """Transition for [last state, sum of post-update states], unit stationary or driving σ.

    Doubling composes two independent innovations. The off-diagonal preserves
    dependence of the block average on the state passed into the next block.
    """
    if size < 1 or size & (size - 1):
        raise ValueError("Block size must be a power of two")
    ####
    phi, q = gauss_markov_parameters(1.0, time, dt)
    a = np.array([[phi, 0.0], [phi, 1.0]])
    cov = np.full((2, 2), float(q))
    for _ in range(size.bit_length() - 1):
        cov += a @ cov @ a.T
        a = a @ a
    ####
    scale = np.array([1.0, 1.0 / size])
    return a * scale[:, None], cov * scale[:, None] * scale
####




def state_means(
    rng: np.random.Generator, dt: float, time: float | None, size: int, shape: tuple[int, int, int]
) -> np.ndarray:
    """Exact joint Gaussian block means. Parallel prefix scan along block time."""
    a, q = block_transition(dt, time, size)
    z = rng.standard_normal((*shape, 2))
    sd = np.sqrt(q[0, 0])
    loading = q[1, 0] / sd
    means = z[..., 0] * loading + z[..., 1] * np.sqrt(max(0.0, q[1, 1] - loading**2))
    starts = np.empty(shape)
    starts[0] = rng.standard_normal(shape[1:]) if time else 0.0
    starts[1:] = z[:-1, ..., 0] * sd
    stride = 1
    phi = a[0, 0]
    while stride < shape[0]:
        starts[stride:] += phi * starts[:-stride]
        phi *= phi
        stride *= 2
    ####
    return a[1, 0] * starts + means
####




def block_samples(
    cfg: AxisConfig, dt: float, size: int, rng: np.random.Generator, blocks: int, runs: int
) -> np.ndarray:
    shape = (blocks, runs, 3)
    values = np.zeros(shape)
    if cfg.noise_covariance is not None:
        values += rng.multivariate_normal(np.zeros(3), density_covariance(cfg) / (dt * size), shape[:2])
    elif cfg.white_noise_density:
        values += rng.standard_normal(shape) * (cfg.white_noise_density / np.sqrt(dt * size))
    ####
    if np.any(cfg.bias_std):
        values += state_means(rng, dt, cfg.bias_correlation_time, size, shape) * np.asarray(cfg.bias_std)
    ####
    if np.any(cfg.bias_random_walk_density):
        values += state_means(rng, dt, None, size, shape) * np.asarray(cfg.bias_random_walk_density)
    ####
    for time, std in zip(*flicker_component_parameters(cfg), strict=True):
        values += state_means(rng, dt, time, size, shape) * std
    ####
    return values
####




def estimate(config: ImuConfig, dt: float, seed: int, key: str) -> Ensemble:
    # Overlap the domain of the native simulation. Each scale is an independent
    # ensemble, never a splice of trajectories or a low-rate call to measure().
    target = horizon(config)
    sizes: list[int] = []
    clusters: list[int] = []
    results = []
    size = 1
    while True:
        rng = np.random.default_rng([seed, size, VERSION])
        samples = np.concatenate(
            [block_samples(c, dt, size, rng, BLOCKS, RUNS) for c in (config.accelerometer, config.gyroscope)], axis=2
        )
        low = 1 if not sizes else clusters[-1] * sizes[-1] // size + 1
        # Stay inside the analytical domain at the last power-of-two scale.
        final_scale = target == DAY_SECONDS and 64 * size * dt >= DAY_SECONDS
        high = int(DAY_SECONDS / (size * dt)) if final_scale else min(64, int(np.ceil(target / (size * dt))))
        if final_scale and low > high:
            break
        ####
        factors = np.unique(np.rint(np.geomspace(low, high, 14)).astype(int))
        _, variance = allan_variance(samples.reshape(BLOCKS, -1), dt * size, factors, overlapping=True)
        results.extend(variance.reshape(len(factors), RUNS, 6) * FACTORS**2)
        clusters.extend(factors.tolist())
        sizes.extend([size] * len(factors))
        if final_scale or high * size * dt >= target:
            # Retain existing profile-specific records, then add coarser scales.
            if final_scale or high * size * dt >= DAY_SECONDS:
                break
            ####
            target = PREVIOUS_ENSEMBLE_END if high * size * dt < PREVIOUS_ENSEMBLE_END else DAY_SECONDS
        ####
        size *= min(16, 2 ** max(1, int(np.ceil(np.log2(target / (64 * size * dt))))))
    ####
    variances = np.asarray(results)

    def quantiles(values: np.ndarray) -> dict[str, list[list[float]]]:
        q = np.quantile(values, [0.1, 0.5, 0.9], axis=1, method="nearest")
        return {k: q[:, :, i].tolist() for i, k in enumerate(CHANNELS) if q[:, :, i].any()}
    ####


    return Ensemble(
        version=VERSION,
        implementation=IMPLEMENTATION,
        numpy_version=np.__version__,
        cache_key=key,
        seed=seed,
        runs=RUNS,
        blocks=BLOCKS,
        dt=dt,
        estimator="Overlapping adjacent block means, stride one block. Rows are nearest run quantiles P10, P50, P90.",
        scope="Independent additive processes before clipping and rounding. Constant offsets cancel. Each scale uses seed [device seed, block size, version].",
        tau=[dt * s * m for s, m in zip(sizes, clusters, strict=True)],
        block_size=sizes,
        cluster_size=clusters,
        differences=[BLOCKS - 2 * m + 1 for m in clusters],
        duration_s=[BLOCKS * s * dt for s in sizes],
        variance=quantiles(variances),
        deviation=quantiles(np.sqrt(variances)),
    )
####




def ensemble(config: ImuConfig, dt: float, seed: int, cache: Path = Path("artifacts/allan-cache")) -> Ensemble:
    inputs = (config.model_dump_json(), dt, seed, RUNS, BLOCKS, VERSION, IMPLEMENTATION, np.__version__)
    key = sha256(repr(inputs).encode()).hexdigest()
    path = cache / f"{key}.json"
    if path.exists():
        result = Ensemble.model_validate_json(path.read_bytes())
        if result.cache_key == key:
            return result
        ####
    ####
    result = estimate(config, dt, seed, key)
    cache.mkdir(exist_ok=True, parents=True)
    path.write_text(result.model_dump_json(), encoding="utf-8")
    return result
####
