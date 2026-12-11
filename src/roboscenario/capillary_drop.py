"""Free-drop capillary reference and read-only particle shape measurements."""

import math

import numpy as np


def rayleigh_frequency(*, radius_m, density_kg_m3, surface_tension_n_m, mode=2):
    """Small-amplitude inviscid drop in negligible-density surroundings, Hz.

    Rayleigh: omega² = l(l-1)(l+2) sigma / (rho R³). This reference excludes
    walls, gravity, rotation, compressibility and large-amplitude corrections.
    https://doi.org/10.1007/s00348-024-03926-6
    """
    if type(mode) is not int or mode < 2:
        raise ValueError("Choose an integer capillary shape mode of at least two")
    if not all(
        math.isfinite(v) and v > 0
        for v in (radius_m, density_kg_m3, surface_tension_n_m)
    ):
        raise ValueError("Declare positive finite SI drop properties")
    return math.sqrt(
        mode * (mode - 1) * (mode + 2) * surface_tension_n_m
        / (density_kg_m3 * radius_m**3)
    ) / (2 * math.pi)


def drop_moments(positions, velocities, masses):
    """Mass moments keep particle support radius and surface reconstruction out."""
    p, v, m = (np.asarray(a, dtype=float) for a in (positions, velocities, masses))
    if (
        p.ndim != 2 or p.shape[1] != 3 or v.shape != p.shape or m.shape != p.shape[:1]
        or not all(np.isfinite(a).all() for a in (p, v, m)) or not (m > 0).all()
    ):
        raise ValueError("Use finite native particles with positive masses")
    mass = float(m.sum())
    center, mean_velocity = (m[:, None] * p).sum(0) / mass, (m[:, None] * v).sum(0) / mass
    relative = p - center
    moment = (relative.T * m) @ relative / mass
    trace = float(np.trace(moment))
    if trace <= 0:
        raise ValueError("The droplet must have nonzero spatial extent")
    return dict(
        mass_kg=mass,
        center_m=center.tolist(),
        center_velocity_m_s=mean_velocity.tolist(),
        mass_covariance_m2=moment.tolist(),
        # A uniform sphere has variance R²/5 in each direction. This is a
        # moment-equivalent ellipsoid, not a rendered-surface measurement.
        moment_semi_axes_m=np.sqrt(5 * np.linalg.eigvalsh(moment)).tolist(),
        axisymmetric_shape_mode=float((2 * moment[2, 2] - moment[0, 0] - moment[1, 1]) / trace),
        kinetic_energy_j=float((m[:, None] * v**2).sum() / 2),
        angular_momentum_kg_m2_s=(
            m[:, None] * np.cross(relative, v - mean_velocity)
        ).sum(0).tolist(),
        maximum_radius_m=float(np.linalg.norm(relative, axis=1).max()),
        maximum_speed_m_s=float(np.linalg.norm(v, axis=1).max()),
    )


def fit_shape_frequency(times, shape):
    """Fit observed damped oscillation, independently of the reference frequency.

    A completed numerical fit does not establish an observable oscillation:
    require at least three separated extrema of each sign, two cycles, strong
    signal agreement and a decay time that resolves an oscillation period.
    """
    from scipy.optimize import least_squares
    from scipy.signal import detrend, find_peaks

    t, y = np.asarray(times, dtype=float), np.asarray(shape, dtype=float)
    if len(t) < 32 or t.shape != y.shape or not np.all(np.diff(t) > 0):
        raise ValueError("Use at least 32 ordered shape measurements")
    dt = float(np.median(np.diff(t)))
    if not np.allclose(np.diff(t), dt, rtol=1e-6, atol=1e-10):
        raise ValueError("Frequency analysis requires uniformly sampled native time")
    t = t - t[0]
    observed = detrend(y)
    spectrum = abs(np.fft.rfft(observed * np.hanning(len(y))))
    frequencies = np.fft.rfftfreq(len(y), dt)
    frequency = float(frequencies[1 + spectrum[1:].argmax()])
    amplitude = float(np.ptp(y) / 2)
    if amplitude <= 1e-12:
        return dict(oscillation_observed=False, reason="No measurable shape variation")

    def residual(parameters):
        offset, trend, a, b, decay, f = parameters
        phase = 2 * np.pi * f * t
        return offset + trend * t + np.exp(-decay * t) * (
            a * np.cos(phase) + b * np.sin(phase)
        ) - y

    fit = least_squares(
        residual,
        [float(y.mean()), 0, amplitude, 0, 1, frequency],
        bounds=(
            [-np.inf, -np.inf, -np.inf, -np.inf, 0, 0.1],
            [np.inf, np.inf, np.inf, np.inf, 500, 0.45 / dt],
        ),
        max_nfev=2000,
    )
    offset, trend, _, _, decay, f = fit.x
    corrected = y - offset - trend * t
    prominence = 0.1 * float(np.ptp(corrected))
    separation = max(1, round(0.5 / f / dt))
    positive, _ = find_peaks(corrected, distance=separation, prominence=prominence)
    negative, _ = find_peaks(-corrected, distance=separation, prominence=prominence)
    error = float(np.sqrt(np.mean(fit.fun**2)) / max(np.std(y), 1e-12))
    observed = bool(
        fit.success and len(positive) >= 3 and len(negative) >= 3
        and f * t[-1] >= 2 and error <= 0.2 and decay <= f
    )
    return dict(
        oscillation_observed=observed,
        fitted_frequency_hz=float(f),
        fitted_decay_per_s=float(decay),
        normalized_fit_rmse=error,
        fitted_cycles=float(f * t[-1]),
        positive_extrema_times_s=t[positive].tolist(),
        negative_extrema_times_s=t[negative].tolist(),
        reference_used_for_fit=False,
    )
