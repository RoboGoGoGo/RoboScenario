"""Use the native solver to check diagnostics and reset, without rendering."""

import os
import unittest


def check_liquid_diagnostics(test):
    import genesis as gs
    import numpy as np

    assert gs.__version__ == "1.5.0"

    from roboscenario.material_scene import MaterialScene

    scene = MaterialScene("liquid")
    try:
        assert "solver_quality" not in scene.metrics()
        scene.advance(1)
        state = scene.scene.sim.sph_solver.sph_state
        fields = (
            state.particles.pos,
            state.particles.vel,
            state.particles.rho,
            state.particles.p,
            state.particles.drho,
            state.boundary.surface_dist,
            state.solve_loop.n_passes,
            state.envs_solve.is_solving,
        )
        before = [field.to_numpy().copy() for field in fields]
        metrics = scene.metrics()
        quality = metrics["solver_quality"]
        assert metrics["active_particles"] == 800
        assert quality["finite"] and quality["density_solve_converged"]
        test.assertAlmostEqual(quality["sample_time_s"], 0.008, places=8)
        assert quality["mean_density_residual_percent"] <= 0.1
        assert quality["maximum_boundary_penetration_m"] == 0
        assert scene.metrics() == metrics
        assert scene.ticks == 1
        for expected, field in zip(before, fields):
            np.testing.assert_array_equal(expected, field.to_numpy())
        # Reset the native state directly to avoid a renderer dependency here.
        scene.scene.reset()
        scene.ticks = 0
        assert "solver_quality" not in scene.metrics()
        np.testing.assert_array_equal(scene.particles(), scene.initial)
    finally:
        scene.close()


@unittest.skipUnless(
    os.environ.get("ROBOSCENARIO_LIQUID_TESTS") == "1",
    "requires isolated Genesis 1.5.0 material profile",
)
class LiquidQualityTests(unittest.TestCase):
    def test_native_diagnostics_and_reset(self):
        check_liquid_diagnostics(self)


if __name__ == "__main__":
    unittest.main()
