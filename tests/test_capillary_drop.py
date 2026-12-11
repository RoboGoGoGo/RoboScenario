import numpy as np
import pytest

from roboscenario.capillary_drop import drop_moments, fit_shape_frequency, rayleigh_frequency


def test_rayleigh_modes_and_radius_scaling():
    properties = dict(density_kg_m3=1000, surface_tension_n_m=0.072)
    f = rayleigh_frequency(radius_m=0.001, **properties)
    assert f == pytest.approx(np.sqrt(8 * 0.072 / 1e-6) / (2 * np.pi))
    assert rayleigh_frequency(radius_m=0.002, **properties) == pytest.approx(f / np.sqrt(8))
    assert rayleigh_frequency(radius_m=0.001, mode=3, **properties) == pytest.approx(f * np.sqrt(30 / 8))


def test_shape_moments_ignore_translation_and_uniform_drift():
    p = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 2], [0, 0, -2]], dtype=float)
    v, m = np.zeros_like(p), np.ones(len(p))
    first = drop_moments(p, v, m)
    other = drop_moments(p + [2, 3, 4], v + [1, 2, 3], m)
    assert first["axisymmetric_shape_mode"] == pytest.approx(1)
    assert other["axisymmetric_shape_mode"] == pytest.approx(first["axisymmetric_shape_mode"])
    assert other["mass_covariance_m2"] == first["mass_covariance_m2"]
    assert other["angular_momentum_kg_m2_s"] == [0, 0, 0]


def test_frequency_fit_detects_oscillation_and_rejects_relaxation():
    t = np.arange(0, 0.8025, 0.0025)
    y = 0.01 + 0.002 * t + 0.1 * np.exp(-0.6 * t) * np.cos(2 * np.pi * 5.4 * t + 0.3)
    fit = fit_shape_frequency(t, y)
    assert fit["oscillation_observed"]
    assert fit["fitted_frequency_hz"] == pytest.approx(5.4, rel=1e-4)
    assert fit["fitted_decay_per_s"] == pytest.approx(0.6, rel=1e-3)
    assert not fit["reference_used_for_fit"]
    relaxation = fit_shape_frequency(t, 0.1 * np.exp(-10 * t))
    assert not relaxation["oscillation_observed"]
