import json
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    "arguments,broken,selected,expected_status,extension_override",
    [
        (("interact",), "", "egl", 0, None),
        (("interact",), "egl", "osmesa", 0, None),
        (("interact",), "egl", "osmesa", 0, ""),
        (("interact",), "egl", "osmesa", 0, "-GL_EXT_texture_filter_anisotropic"),
        (("interact",), "", "egl", 0, "-GL_ARB_clip_control"),
        (("interact",), "all", None, 2, None),
        (("render",), "all", "disable", 0, None),
        (("audit",), "all", "disable", 0, None),
        (("interact", "--fridge-report", "report"), "all", "disable", 0, None),
    ],
)
def test_stocked_kitchen_renderer_fallback(
    tmp_path, monkeypatch, arguments, broken, selected, expected_status, extension_override
):
    launcher = Path(__file__).resolve().parents[1] / "scripts/open-stocked-kitchen.sh"
    python = tmp_path / "fake-python"
    python.write_text(
        """#!/usr/bin/env bash
if [[ "$1" == */check-kitchen-renderer.py ]]; then
    if [[ "$MUJOCO_GL" == osmesa && "${MESA_EXTENSION_OVERRIDE-unset}" != "$EXPECTED_OSMESA_OVERRIDE" ]]; then exit 3; fi
    [[ "$BROKEN_RENDERER" != all && "$BROKEN_RENDERER" != "$MUJOCO_GL" ]]
else
    printf '{"backend":"%s","library_path":"%s","disable_jit":"%s","mesa_extensions":"%s"}\n' "$MUJOCO_GL" "${LD_LIBRARY_PATH:-}" "${NUMBA_DISABLE_JIT:-}" "${MESA_EXTENSION_OVERRIDE-}"
fi
"""
    )
    python.chmod(0o755)
    monkeypatch.delenv("MUJOCO_GL", raising=False)
    monkeypatch.delenv("LD_LIBRARY_PATH", raising=False)
    monkeypatch.delenv("NUMBA_DISABLE_JIT", raising=False)
    monkeypatch.delenv("MESA_EXTENSION_OVERRIDE", raising=False)
    if extension_override is not None:
        monkeypatch.setenv("MESA_EXTENSION_OVERRIDE", extension_override)
    monkeypatch.setenv(
        "EXPECTED_OSMESA_OVERRIDE",
        "-GL_ARB_clip_control" if extension_override is None else extension_override,
    )
    monkeypatch.setenv("BROKEN_RENDERER", broken)
    monkeypatch.setenv("ROBOSCENARIO_NATIVE_PYTHON", str(python))
    monkeypatch.setenv("ROBOSCENARIO_OSMESA_LIB_DIR", str(tmp_path))

    result = subprocess.run(
        ["bash", str(launcher), *arguments], capture_output=True, text=True, check=False
    )
    assert result.returncode == expected_status, result.stderr
    reply = json.loads(result.stdout)
    if selected is None:
        assert "No working kitchen renderer" in reply["unavailable"]
    else:
        assert reply == {
            "backend": selected,
            "library_path": str(tmp_path) if selected == "osmesa" else "",
            "disable_jit": "1" if selected == "osmesa" else "",
            "mesa_extensions": extension_override
            if extension_override is not None
            else "-GL_ARB_clip_control"
            if selected == "osmesa"
            else "",
        }
