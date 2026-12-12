"""Check a real MuJoCo framebuffer before choosing NVIDIA EGL for a worker."""

import sys


def check_device(vendor, renderer):
    if "nvidia" not in vendor.lower() or not renderer or any(
        name in renderer.lower() for name in ("llvmpipe", "softpipe", "swiftshader", "software")
    ):
        raise RuntimeError(f"Expected NVIDIA hardware, got {vendor} / {renderer}")
    return renderer


def probe():
    import mujoco
    from OpenGL import GL

    model = mujoco.MjModel.from_xml_string(
        '<mujoco><worldbody><geom type="sphere" size=".2"/></worldbody></mujoco>'
    )
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    with mujoco.Renderer(model, height=64, width=64) as camera:
        camera.update_scene(data)
        pixels = camera.render()
        if pixels.shape != (64, 64, 3) or pixels.max() == pixels.min():
            raise RuntimeError("MuJoCo returned an empty test image")
        vendor = GL.glGetString(GL.GL_VENDOR).decode()
        renderer = GL.glGetString(GL.GL_RENDERER).decode()
        return check_device(vendor, renderer)


if __name__ == "__main__":
    try:
        print(probe())
    except Exception as exc:
        print(f"GPU probe failed: {exc}", file=sys.stderr)
        sys.exit(1)
