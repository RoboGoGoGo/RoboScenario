"""One-time export of verified, settled room geometry for the USD builder."""

import sys
from pathlib import Path

import numpy as np

from roboscenario.room_server_runtime import open_native_room

room, mode = sys.argv[1:]
out = Path("runs/isaac-source") / (room + ("-robot" if mode == "robot" else ""))
out.mkdir(exist_ok=True, parents=True)
view = open_native_room(room, mode, {"living-room": 4101, "bedroom": 5101, "laundry": 3101}[room])
lock = getattr(view, "lock", None)
if lock:
    lock.acquire()
try:
    import mujoco as mj

    m, d = view.model, view.data
    print(
        room,
        m.ngeom,
        m.nmesh,
        m.ntex,
        m.nbody,
        m.njnt,
        m.nflex,
        np.unique(m.geom_type, return_counts=True),
        flush=True,
    )
    keys = """geom_type geom_size geom_bodyid geom_matid geom_rgba geom_group geom_contype geom_conaffinity geom_dataid body_parentid body_mass body_jntadr body_jntnum body_inertia body_ipos body_iquat jnt_type jnt_bodyid jnt_range jnt_limited jnt_qposadr qpos0 mesh_vert mesh_vertadr mesh_vertnum mesh_face mesh_faceadr mesh_facenum mesh_texcoord mesh_texcoordadr mesh_facetexcoord mesh_normal mesh_facenormal mesh_normaladr mat_rgba mat_texid mat_texrepeat mat_shininess tex_adr tex_height tex_width tex_type tex_nchannel tex_data cam_bodyid cam_fovy flex_dim flex_vertadr flex_vertnum flex_elemadr flex_elemnum flex_elemdataadr flex_elem flex_vertbodyid flex_radius flex_rgba flex_matid""".split()
    data = {k: getattr(m, k) for k in keys if hasattr(m, k)}
    for (
        k
    ) in "geom_xpos geom_xmat xpos xmat xanchor xaxis qpos cam_xpos cam_xmat flexvert_xpos".split():
        data[k] = getattr(d, k)
    for k in ("body", "geom", "joint", "camera", "flex", "material"):
        n = getattr(m, "n" + {"joint": "jnt", "camera": "cam", "material": "mat"}.get(k, k))
        data[k + "_names"] = np.array(
            [
                mj.mj_id2name(
                    m,
                    getattr(
                        mj.mjtObj,
                        "mjOBJ_"
                        + {"joint": "JOINT", "camera": "CAMERA", "material": "MATERIAL"}.get(
                            k, k.upper()
                        ),
                    ),
                    i,
                )
                or ""
                for i in range(n)
            ],
            dtype=str,
        )
    data["source"] = getattr(view, "native_model_sha256", None) or view.identity
    print("missing", set(keys) - data.keys(), flush=True)
    np.savez(out / "native.npz", **data)
finally:
    if lock:
        lock.release()
    view.close()
