"""Optional native liquid geometry, camera, snapshot and reset checks."""

import os
import unittest


@unittest.skipUnless(
    os.environ.get("ROBOSCENARIO_LIQUID_DETAIL_TESTS") == "1",
    "requires isolated Genesis and CPU detail renderer",
)
class NativeLiquidSnapshotTests(unittest.TestCase):
    def test_geometry_camera_and_rendering_preserve_physics(self):
        import numpy as np

        from roboscenario.genesis_snapshot import native_liquid_geometry, render_liquid_snapshot
        from roboscenario.material_scene import MaterialScene

        scene = MaterialScene("liquid", liquid_particle_size=0.008)
        try:
            scene.advance(1)
            state = scene.scene.sim.sph_solver.sph_state
            fields = (
                state.particles.pos,
                state.particles.vel,
                state.particles.rho,
                state.particles.p,
                state.particles.drho,
                state.boundary.surface_dist,
            )
            before = [field.to_numpy().copy() for field in fields]
            joints = scene.fixture.get_dofs_position().detach().cpu().numpy().copy()
            velocity = scene.fixture.get_dofs_velocity().detach().cpu().numpy().copy()
            wide = scene.frame()
            close = scene.command({"camera": "material"})
            assert close["camera"] == "material" and close["time_s"] == wide["time_s"]
            assert close["image"] != wide["image"]
            np.testing.assert_allclose(scene.camera.pos, [0.7, -0.9, 1.42])
            meshes = native_liquid_geometry(scene)
            assert len(meshes) == 8 and sum(mesh["vessel"] for mesh in meshes) == 2
            assert next(mesh for mesh in meshes if mesh["liquid"])["entity"] == scene.material.idx
            # A native sharp box has exactly its twelve triangles, with planar
            # normals rather than rounded corner normals that shade incorrectly.
            for mesh in meshes:
                if mesh["entity"] not in (1, 2):
                    continue
                points, faces, normals = mesh["points"], mesh["faces"], mesh["normals"]
                assert len(faces) == 12
                triangles = points[faces]
                face_normals = np.cross(
                    triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
                )
                face_normals /= np.linalg.norm(face_normals, axis=1, keepdims=True)
                np.testing.assert_allclose(normals[faces[:, 0]], face_normals)
            snapshot = render_liquid_snapshot(scene, width=128, height=96, spp=4)
            assert snapshot["rendering"]["rigid_meshes"] == 7
            assert snapshot["rendering"]["liquid_triangles"] > 5000
            assert snapshot["rendering"]["denoised"]
            for expected, field in zip(before, fields):
                np.testing.assert_array_equal(expected, field.to_numpy())
            np.testing.assert_array_equal(
                joints, scene.fixture.get_dofs_position().detach().cpu().numpy()
            )
            np.testing.assert_array_equal(
                velocity, scene.fixture.get_dofs_velocity().detach().cpu().numpy()
            )
            assert scene.ticks == 1
            reset = scene.command({"action": "reset"})
            assert reset["time_s"] == 0 and reset["camera"] == "material"
            assert "solver_quality" not in reset["metrics"]
            np.testing.assert_array_equal(scene.particles(), scene.initial)
        finally:
            scene.close()


if __name__ == "__main__":
    unittest.main()
