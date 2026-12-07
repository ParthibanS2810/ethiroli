"""Loudness matching, adaptive background ducking, and -1 dBFS peak limiting."""

from __future__ import annotations

import math

CEILING_DBFS = -1.0
CEILING_LINEAR = 10.0 ** (CEILING_DBFS / 20.0)  # ~0.89125
GAIN_LIMIT_DB = 24.0


def measure_lufs_approx(samples: list[float]) -> float:
    """Compute gated RMS-based loudness approximation in LUFS."""
    if not samples:
        return -70.0
    powers = [s * s for s in samples if abs(s) > 1e-5]
    if not powers:
        return -70.0
    mean_p = sum(powers) / len(powers)
    return max(-70.0, -0.691 + 10.0 * math.log10(mean_p))


def limit_peak(samples: list[float], ceiling: float = CEILING_LINEAR) -> list[float]:
    """Soft-clip / scale samples so peak never exceeds `ceiling` (-1 dBFS default)."""
    if not samples:
        return []
    peak = max(abs(s) for s in samples)
    if peak <= ceiling or peak <= 1e-9:
        return list(samples)
    scale = ceiling / peak
    return [s * scale for s in samples]


def mix_ducked(
    vocals: list[float],
    background: list[float],
    *,
    sample_rate: int = 44_100,
    target_lufs: float = -18.0,
    duck_db: float = -8.0,
) -> list[float]:
    """Match vocal loudness, duck background under active speech, and peak-limit mix."""
    n = max(len(vocals), len(background))
    if n == 0:
        return []

    v_lufs = measure_lufs_approx(vocals)
    gain_db = max(-GAIN_LIMIT_DB, min(GAIN_LIMIT_DB, target_lufs - v_lufs))
    v_gain = 10.0 ** (gain_db / 20.0) if vocals else 1.0
    duck_lin = 10.0 ** (duck_db / 20.0)

    win = max(1, int(sample_rate * 0.02))  # 20 ms envelope
    out = [0.0] * n
    env = 1.0
    attack = 0.25
    release = 0.05

    for i in range(n):
        v = vocals[i] * v_gain if i < len(vocals) else 0.0
        b = background[i] if i < len(background) else 0.0

        if i % win == 0:
            end = min(len(vocals), i + win)
            active = any(abs(vocals[j] * v_gain) > 0.015 for j in range(i, end)) if i < len(vocals) else False
            target_env = duck_lin if active else 1.0
            coeff = attack if target_env < env else release
            env = env + coeff * (target_env - env)

        out[i] = v + b * env

    return limit_peak(out, CEILING_LINEAR)
