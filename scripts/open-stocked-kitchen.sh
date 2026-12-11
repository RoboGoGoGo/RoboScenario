#!/usr/bin/env bash
set -euo pipefail
scenario_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
core_root="$scenario_root/../robogogogo"
stock_workbench="${ROBOSCENARIO_NATIVE_WORKBENCH:-$core_root/runs/workbench}"
stock_python="${ROBOSCENARIO_NATIVE_PYTHON:-$stock_workbench/.venv-robocasa/bin/python}"
stock_core_deps="$stock_workbench/.venv/lib/python3.12/site-packages"
stock_room="${ROBOSCENARIO_NATIVE_ROOM:-kitchen}"
stock_mode="${1:-desktop}"
if [[ $# -gt 0 ]]; then
    shift
fi
if [[ "$stock_room" != kitchen && "$stock_mode" == desktop ]]; then
    printf '%s\n' 'Choose render, audit, or interact for this room.' >&2
    exit 2
fi
case "$stock_mode" in
    desktop)
        if [[ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
            printf '%s\n' 'The live viewer needs a desktop display. Run make kitchen-preview for PNGs.' >&2
            exit 2
        fi
        ;;
    render|audit|interact) ;;
    *) printf '%s\n' 'Choose desktop, render, audit, or interact.' >&2; exit 2 ;;
esac
if [[ ! -x "$stock_python" ]]; then
    printf '%s\n' "The local native RoboCasa environment is missing at $stock_python." \
        'Set ROBOSCENARIO_NATIVE_WORKBENCH to the prepared native workspace.' >&2
    exit 2
fi
export PYTHONPATH="$scenario_root/src:$core_root/src:$core_root/packages/robogogogo-sdk/src:$stock_workbench/vendor/robocasa:$stock_workbench/vendor/robosuite${PYTHONPATH:+:$PYTHONPATH}"
export OPENBLAS_NUM_THREADS="${OPENBLAS_NUM_THREADS:-1}" OMP_NUM_THREADS="${OMP_NUM_THREADS:-1}"
export ROBOSCENARIO_STOCK_CORE_DEPS="$stock_core_deps"

stock_graphics=true
if [[ "$stock_mode" == audit ]]; then
    stock_graphics=false
elif [[ "$stock_mode" == interact ]]; then
    for arg in "$@"; do
        case "$arg" in
            --asset-report|--access-report|--fridge-report|--fridge-transfer-report|--asset-report=*|--access-report=*|--fridge-report=*|--fridge-transfer-report=*)
                stock_graphics=false ;;
        esac
    done
fi
stock_renderer="${MUJOCO_GL:-egl}"
stock_osmesa_dir="${ROBOSCENARIO_OSMESA_LIB_DIR:-$scenario_root/runs/native-renderer/lib}"
stock_osmesa_path="${LD_LIBRARY_PATH:-}"
if [[ -d "$stock_osmesa_dir" ]]; then
    stock_osmesa_path="$stock_osmesa_dir${stock_osmesa_path:+:$stock_osmesa_path}"
fi
export LP_NUM_THREADS="${LP_NUM_THREADS:-4}"
export MESA_SHADER_CACHE_DISABLE="${MESA_SHADER_CACHE_DISABLE:-true}"

probe_renderer() {
    local renderer="$1"
    local loader_path="${LD_LIBRARY_PATH:-}"
    if [[ "$renderer" == osmesa ]]; then
        loader_path="$stock_osmesa_path"
    fi
    local platform="${PYOPENGL_PLATFORM:-}"
    if [[ "$renderer" == egl || "$renderer" == osmesa ]]; then
        platform="$renderer"
    fi
    local -a renderer_extra=()
    if [[ "$renderer" == osmesa && ! -v MESA_EXTENSION_OVERRIDE ]]; then
        renderer_extra+=("MESA_EXTENSION_OVERRIDE=-GL_ARB_clip_control")
    fi
    env "${renderer_extra[@]}" MUJOCO_GL="$renderer" PYOPENGL_PLATFORM="$platform" LD_LIBRARY_PATH="$loader_path" \
        timeout 12s "$stock_python" "$scenario_root/scripts/check-kitchen-renderer.py" >&2
}

if [[ "$stock_graphics" == false ]]; then
    stock_renderer="${MUJOCO_GL:-disable}"
elif [[ "$stock_mode" == render || "$stock_mode" == interact ]]; then
    if [[ "$stock_renderer" == disable ]]; then
        stock_graphics=false
    elif probe_renderer "$stock_renderer"; then
        printf '%s\n' "RoboScenario $stock_room renderer: $stock_renderer" >&2
    elif [[ "$stock_renderer" == egl ]] && probe_renderer osmesa; then
        stock_renderer=osmesa
        printf '%s\n' "RoboScenario $stock_room renderer: osmesa (software fallback after EGL failed)" >&2
    else
        stock_graphics=false
        stock_renderer=disable
        printf '%s\n' 'No working headless renderer. Check EGL or configure a local OSMesa library.' >&2
    fi
    # Offline scene checks can still publish physics without camera output.
    if [[ "$stock_graphics" == false && "$stock_mode" == interact ]]; then
        if [[ "$stock_room" == laundry || "$stock_room" == laundry-current ]]; then
            printf '%s\n' '{"unavailable":"No working laundry-room renderer. Enable EGL or configure OSMesa."}'
        elif [[ "$stock_room" == bedroom* || "$stock_room" == current-bedroom || "$stock_room" == cad-bedroom ]]; then
            printf '%s\n' '{"unavailable":"No working bedroom renderer. Enable EGL or configure OSMesa."}'
        else
            printf '%s\n' '{"unavailable":"No working kitchen renderer. Enable EGL or set ROBOSCENARIO_OSMESA_LIB_DIR to a directory containing OSMesa. Saved camera views remain available."}'
        fi
        exit 2
    fi
fi
export MUJOCO_GL="$stock_renderer"
if [[ "$stock_renderer" == osmesa ]]; then
    export LD_LIBRARY_PATH="$stock_osmesa_path" PYOPENGL_PLATFORM=osmesa
    # OSMesa and llvmlite can export conflicting LLVM symbols. Apply the
    # same numerical fallback to the kitchen and household robot paths.
    export NUMBA_DISABLE_JIT=1
    # The bundled MuJoCo/Mesa clip-control path speckles shadowed surfaces.
    # Preserve an explicit override, including an empty value to opt out.
    export MESA_EXTENSION_OVERRIDE="${MESA_EXTENSION_OVERRIDE--GL_ARB_clip_control}"
elif [[ "$stock_renderer" == egl ]]; then
    export PYOPENGL_PLATFORM=egl
fi
if [[ "$stock_room" == bedroom-rover ]]; then
    if [[ "$stock_mode" != interact ]]; then
        printf '%s\n' 'The bedroom rover currently supports native interactive diagnostics.' >&2
        exit 2
    fi
    exec "$stock_python" -c 'import os, runpy, sys; sys.path.append(os.environ["ROBOSCENARIO_STOCK_CORE_DEPS"]); runpy.run_module("roboscenario.material_rover_view", run_name="__main__")' "$@"
fi
if [[ "$stock_room" == laundry ]]; then
    exec "$stock_python" -m roboscenario.laundry --mode "$stock_mode" "$@"
fi
if [[ "$stock_room" == laundry-current ]]; then
    if [[ "$stock_mode" == audit ]]; then
        exec "$stock_python" -c 'import os, runpy, sys; sys.path.append(os.environ["ROBOSCENARIO_STOCK_CORE_DEPS"]); runpy.run_path(sys.argv.pop(1), run_name="__main__")' "$scenario_root/scripts/check-laundry-current.py" --release "$scenario_root/src/roboscenario/assets/room_detail/laundry-current.json" "$@"
    fi
    exec "$stock_python" -c 'import os, runpy, sys; sys.path.append(os.environ["ROBOSCENARIO_STOCK_CORE_DEPS"]); from roboscenario.laundry_current import available; assert available(), "Current laundry qualification unavailable"; runpy.run_module("roboscenario.laundry_runtime", run_name="__main__")' --mode "$stock_mode" "$@"
fi
if [[ "$stock_room" == cad-bedroom ]]; then
    exec "$stock_python" -c 'import os, runpy, sys; sys.path.append(os.environ["ROBOSCENARIO_STOCK_CORE_DEPS"]); runpy.run_module("roboscenario.cad_room", run_name="__main__")' --mode "$stock_mode" "$@"
fi
if [[ "$stock_room" == current-bedroom ]]; then
    exec "$stock_python" -c 'import os, runpy, sys; sys.path.append(os.environ["ROBOSCENARIO_STOCK_CORE_DEPS"]); runpy.run_module("roboscenario.current_bedroom", run_name="__main__")' --mode "$stock_mode" "$@"
fi
if [[ "$stock_room" == bedroom-current ]]; then
    exec "$stock_python" -c 'import os, runpy, sys; sys.path.append(os.environ["ROBOSCENARIO_STOCK_CORE_DEPS"]); runpy.run_module("roboscenario.furniture_room", run_name="__main__")' --mode "$stock_mode" "$@"
fi
if [[ "$stock_room" == bedroom-materials ]]; then
    if [[ "$stock_mode" == audit ]]; then
        exec "$stock_python" -c 'import os, runpy, sys; sys.path.append(os.environ["ROBOSCENARIO_STOCK_CORE_DEPS"]); runpy.run_path(sys.argv.pop(1), run_name="__main__")' "$scenario_root/scripts/check-bedroom-native-materials.py" "$@"
    fi
    exec "$stock_python" -c 'import os, runpy, sys; sys.path.append(os.environ["ROBOSCENARIO_STOCK_CORE_DEPS"]); runpy.run_module("roboscenario.bedroom_current_runtime", run_name="__main__")' --mode "$stock_mode" "$@"
fi
if [[ "$stock_room" == bedroom || "$stock_room" == living-room ]]; then
    exec "$stock_python" -c 'import os, runpy, sys; sys.path.append(os.environ["ROBOSCENARIO_STOCK_CORE_DEPS"]); runpy.run_module("roboscenario.domestic", run_name="__main__")' --room "$stock_room" --mode "$stock_mode" "$@"
fi
if [[ "$stock_room" == household-robot-view ]]; then
    if [[ "$stock_mode" != interact || "$stock_renderer" == disable ]]; then
        printf '%s\n' '{"unavailable":"The robot viewer needs a working native renderer."}'
        exit 2
    fi
    exec "$stock_python" -c 'import os, runpy, sys; sys.path.append(os.environ["ROBOSCENARIO_STOCK_CORE_DEPS"]); runpy.run_module("roboscenario.household_live", run_name="__main__")' "$@"
fi
if [[ "$stock_room" == household-cleanup-recording ]]; then
    if [[ "$stock_mode" != render || "$stock_renderer" == disable ]]; then
        printf '%s\n' 'The cleanup recording needs render mode and a working native renderer.' >&2
        exit 2
    fi
    exec "$stock_python" -m roboscenario.household_cleanup_trials "$@"
fi
if [[ "$stock_room" == household-cleanup ]]; then
    if [[ "$stock_mode" != audit ]]; then
        printf '%s\n' 'The experimental cleanup driver supports audit mode only.' >&2
        exit 2
    fi
    exec "$stock_python" -m roboscenario.household_cleanup "$@"
fi
if [[ "$stock_room" == household-mobile-probe ]]; then
    if [[ "$stock_mode" != audit ]]; then
        printf '%s\n' 'The experimental mobile probe supports audit mode only.' >&2
        exit 2
    fi
    exec "$stock_python" -m roboscenario.household_mobile_probe "$@"
fi
if [[ "$stock_room" == household-robot || "$stock_room" == household-qualification ]]; then
    exec "$stock_python" -c 'import os, runpy, sys; sys.path.append(os.environ["ROBOSCENARIO_STOCK_CORE_DEPS"]); runpy.run_module("roboscenario.household_qualification" if os.environ["ROBOSCENARIO_NATIVE_ROOM"] == "household-qualification" else "roboscenario.household_trials", run_name="__main__")' --mode "$stock_mode" "$@"
fi
if [[ "$stock_mode" == interact ]]; then
    exec "$stock_python" -c 'import os, runpy, sys; sys.path.append(os.environ["ROBOSCENARIO_STOCK_CORE_DEPS"]); runpy.run_module("roboscenario.kitchen_interact", run_name="__main__")' \
        "${ROBOSCENARIO_STOCK_MANIFEST:-$scenario_root/examples/kitchen-cedar-and-sage.json}" "$@"
fi
exec "$stock_python" -c 'import os, runpy, sys; sys.path.append(os.environ["ROBOSCENARIO_STOCK_CORE_DEPS"]); runpy.run_module("roboscenario.kitchen_stock", run_name="__main__")' \
    "${ROBOSCENARIO_STOCK_MANIFEST:-$scenario_root/examples/kitchen-cedar-and-sage.json}" --view "$stock_mode" "$@"
