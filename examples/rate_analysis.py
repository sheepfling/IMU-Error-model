"""Plot three stationary gyro channels from the notional GS520 profile."""

from pathlib import Path

import numpy as np

from imu_error_model import catalog
from imu_error_model.analysis import analyze_rates
from imu_error_model.plot import plot_analysis


def main() -> None:
    device = catalog["trimble_gs520"]
    profile = device.resolve()
    dt = profile.sample_period_s
    model = device.create(rng=np.random.default_rng(42))
    rotation = np.eye(3)
    model.measure(0, np.zeros(3), rotation)
    gyro = np.empty((32768, 3))
    for i in range(len(gyro)):
        t = (i + 1) * dt
        output = model.measure(t, np.array([0., 0., 9.80665 * t]), rotation)
        gyro[i] = output.to_si(profile.config).angular_rate
    ####
    result = analyze_rates(gyro, dt, overlapping=True, segment_length=256)
    print("Mean (rad/s)", result.mean)
    print("Standard deviation (rad/s)", result.std)
    figure = plot_analysis(result, unit="rad/s", title="GS520  /  Simulated stationary gyroscope")
    path = Path("artifacts/gs520-gyro.png")
    path.parent.mkdir(exist_ok=True)
    figure.savefig(path, dpi=140, bbox_inches="tight")
    print(path)
####


if __name__ == "__main__":
    main()
####
