"""Explicit SI liquid properties, separate from numerical solver coefficients."""

import math
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class LiquidProperties:
    density_kg_m3: float
    dynamic_viscosity_pa_s: float
    surface_tension_n_m: float
    temperature_c: float
    reference: str

    def __post_init__(self):
        if not all(
            math.isfinite(v) and v > 0
            for v in (self.density_kg_m3, self.dynamic_viscosity_pa_s, self.surface_tension_n_m)
        ) or not math.isfinite(self.temperature_c):
            raise ValueError("Declare finite SI liquid properties")

    @property
    def kinematic_viscosity_m2_s(self):
        return self.dynamic_viscosity_pa_s / self.density_kg_m3

    def genesis_sph_parameters(self):
        # The pinned SPH acceleration uses mu * (mass_j / rho_ij), with no
        # further density divisor. Dimensional analysis gives m²/s for mu.
        return dict(
            rho=self.density_kg_m3,
            mu=self.kinematic_viscosity_m2_s,
            surface_tension=self.surface_tension_n_m,
        )

    def describe(self):
        return {
            **asdict(self),
            "kinematic_viscosity_m2_s": self.kinematic_viscosity_m2_s,
            "calibrated_in_this_solver": False,
        }


WATER_20C = LiquidProperties(
    density_kg_m3=998.2,
    dynamic_viscosity_pa_s=1.002e-3,
    surface_tension_n_m=0.0728,
    temperature_c=20.0,
    reference="https://assets.cambridge.org/97813165/13095/excerpt/9781316513095_excerpt.pdf",
)
