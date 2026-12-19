"""EN 1998-1 (Eurocode 8) Type 1 elastic/design response spectrum helpers."""

from __future__ import annotations

import math

import numpy as np

# EN 1998-1 Table 3.2 — Type 1 elastic response spectra: (S, T_B, T_C, T_D)
EC8_TYPE1_SOIL_PARAMS: dict[str, tuple[float, float, float, float]] = {
    "A": (1.00, 0.15, 0.40, 2.0),
    "B": (1.20, 0.15, 0.50, 2.0),
    "C": (1.15, 0.20, 0.60, 2.0),
    "D": (1.35, 0.20, 0.80, 2.0),
    "E": (1.40, 0.15, 0.50, 2.0),
}


def ec8_type1_accel_mps2(
    period_s: float,
    a_g_mps2: float,
    soil_class: str = "B",
    damping_ratio: float = 0.05,
    behavior_q: float = 1.0,
) -> float:
    """Return spectral acceleration S_e(T) / q [m/s^2] per EN 1998-1 §3.2.2.2."""
    if soil_class not in EC8_TYPE1_SOIL_PARAMS:
        raise ValueError(f"Unknown EC8 soil class: '{soil_class}'.")
    s_fac, t_b, t_c, t_d = EC8_TYPE1_SOIL_PARAMS[soil_class]
    xi_pct = 100.0 * damping_ratio
    eta = max(0.55, math.sqrt(10.0 / (5.0 + xi_pct)))

    t = max(period_s, 0.0)
    if t <= t_b:
        se = a_g_mps2 * s_fac * (1.0 + (t / t_b) * (2.5 * eta - 1.0))
    elif t <= t_c:
        se = a_g_mps2 * s_fac * 2.5 * eta
    elif t <= t_d:
        se = a_g_mps2 * s_fac * 2.5 * eta * (t_c / t)
    else:
        se = a_g_mps2 * s_fac * 2.5 * eta * (t_c * t_d / (t * t))

    return se / max(behavior_q, 1.0)


def ec8_spectrum_freq_curve(
    a_g_mps2: float,
    soil_class: str = "B",
    damping_ratio: float = 0.05,
    behavior_q: float = 1.0,
    n_points: int = 40,
) -> list[tuple[float, float]]:
    """Return sorted (frequency_hz, accel_mps2) points spanning 0.1–100 Hz."""
    _, t_b, t_c, t_d = EC8_TYPE1_SOIL_PARAMS[soil_class]
    base_freqs = set(np.geomspace(0.1, 100.0, n_points).tolist())
    # Always include exact corner frequencies for piecewise accuracy
    base_freqs.update([0.1, 1.0 / t_d, 1.0 / t_c, 1.0 / t_b, 100.0])
    sorted_freqs = sorted(base_freqs)
    return [
        (
            float(f),
            ec8_type1_accel_mps2(1.0 / f, a_g_mps2, soil_class, damping_ratio, behavior_q),
        )
        for f in sorted_freqs
    ]
