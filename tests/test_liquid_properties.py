"""Dynamic viscosity must not be passed as a kinematic solver coefficient."""

import pytest

from roboscenario.liquid_properties import WATER_20C, LiquidProperties


def test_water_si_viscosity_maps_to_acceleration_coefficient():
    parameters = WATER_20C.genesis_sph_parameters()
    assert parameters["rho"] == 998.2
    assert parameters["mu"] == pytest.approx(1.0038068523342016e-6)
    assert parameters["mu"] != WATER_20C.dynamic_viscosity_pa_s
    assert parameters["surface_tension"] == 0.0728
    assert WATER_20C.describe()["calibrated_in_this_solver"] is False


@pytest.mark.parametrize("density,viscosity", [(0, 0.001), (1000, -1), (float("nan"), 0.001)])
def test_invalid_physical_properties_are_rejected(density, viscosity):
    with pytest.raises(ValueError):
        LiquidProperties(density, viscosity, 0.0728, 20, "reference")
