"""Bind CAD joint dynamics that standard URDF cannot fully represent."""

import numpy as np


def numpy_values(value):
    return value.detach().cpu().numpy().reshape(-1)


def bind_cad_joint_dynamics(entity, asset):
    records = {}
    for link in asset["links"]:
        joint = link.get("joint")
        if not joint or joint["type"] == "fixed":
            continue
        indices = entity.get_joint(link["name"] + "_joint").dofs_idx_local
        if len(indices) != 1 or joint["type"] not in ("hinge", "slide"):
            raise ValueError("Qualify a separate dynamics binding for multi-axis CAD joints")
        indices = [int(indices[0])]
        record = dict(dof_idx_local=indices[0])
        for field in ("armature", "damping", "frictionloss"):
            expected = float(joint[field])
            if not np.isfinite(expected) or expected < 0:
                raise ValueError("CAD passive joint dynamics must be finite and nonnegative")
            getattr(entity, "set_dofs_" + field)([expected], dofs_idx_local=indices)
            actual = numpy_values(getattr(entity, "get_dofs_" + field)(dofs_idx_local=indices))
            np.testing.assert_allclose(actual, [expected], rtol=1e-6, atol=1e-9)
            record[field] = float(actual[0])
        lower, upper = entity.get_dofs_limit(dofs_idx_local=indices)
        limits = [float(numpy_values(value)[0]) for value in (lower, upper)]
        np.testing.assert_allclose(limits, joint["range"], rtol=1e-6, atol=1e-8)
        record["range"] = limits
        records[link["name"]] = record
    return records


def native_joint_efforts(entity):
    """Keep clamped controller output distinct from transmitted shaft effort."""
    control = numpy_values(entity.get_dofs_control_force())
    transmitted = numpy_values(entity.get_dofs_actuator_force())
    if not np.isfinite(control).all() or not np.isfinite(transmitted).all():
        raise RuntimeError("Native joint effort is nonfinite")
    return control, transmitted
