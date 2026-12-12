# Server-rendered household rooms

The living room, bedroom and laundry default to server rendering. Native
simulation and OpenGL rendering run in an isolated server worker. The browser
receives JPEG camera frames and small state/control messages. It loads no room
glTF, texture bundle, Three.js renderer or native mesh pose arrays.

The launcher tries NVIDIA EGL first and falls back to OSMesa on CPU. It is a frame stream over the existing
request/response API, not WebRTC, H.264 or hardware video encoding. The native
MuJoCo shading differs from the earlier Three.js PBR presentation. Full-detail
source geometry and the original room physics/controllers remain in their
existing native models; the browser PBR and offline detailed capture paths are
retained independently.

## Use

From the prepared checkout, restart the app once after updating:

```bash
make stop
make run ARGS="--no-browser"
```

Open the living room, bedroom or laundry and choose **Start live view** or
**Robot view**. Drag the scene image to orbit, scroll or pinch to zoom, and
right-drag or use two fingers to pan. **Reset view** restores the initial
camera. Robot orbit controls apply to **External scene**; front and wrist
cameras retain their physical robot mounts. Use **Assets** for selection,
focus, fixture and object actions. **Save snapshot** saves the displayed image
without starting an offline path trace.

The original browser presentation is available after stopping the app:

```bash
ROBOSCENARIO_ROOM_RENDERER=browser make run ARGS="--no-browser"
```

## Renderer selection

Each new manual or robot worker uses its own MuJoCo interpreter to render a
small test scene in a separate EGL process. Auto mode selects EGL only when
the test reads back a nonuniform image and OpenGL reports NVIDIA hardware.
The live image caption shows the device. The room worker log also records
the backend. Saved previews do not start a GPU session.

Set `ROBOSCENARIO_SERVER_GL=osmesa` to force CPU. Set
`ROBOSCENARIO_SERVER_GL=egl` to fail on a failed NVIDIA probe. In auto mode
a failed probe selects CPU. Errors opening a full room after a successful
probe still surface to the user.

To benchmark all six native sessions on a GPU host, run

```bash
python3 scripts/check-server-rooms.py --backend egl --output runs/server-gpu-$(date +%s)
```

Inspect `campaign.json` for device names, first frames, camera changes and
control timings. The GPU flag requires six passing sessions. Repeated frame
requests can return cached images and do not measure live frame rate.
The CPU measurements below predate automatic device selection.

## Startup and controls

The app no longer prepares/verifies the three unused browser bundles at startup
in server mode. A local construction check measured 0.36 seconds, compared with
32.11 seconds on the previous path. This measures app construction, not total
browser navigation or the first scene metadata request.

Each room validates its native sources and exact model identity when its worker
opens. The living room retains MuJoCo 3.3.1; bedroom and laundry retain MuJoCo
4.1.0. Their controllers, contact geometry, material dynamics and task semantics
are reused. A worker stays alive within its existing session, avoiding repeated
initialization per camera/control request. Closing or expiring a session closes
that worker. Cold initialization still takes seconds; no instant-start or
real-time throughput qualification is claimed.

Camera requests are bounded and coalesced: at most one camera request is pending,
with newer input retained. A response for an older session cannot replace the
current view. Camera-only updates in the request-stepped workers copy native
data, and the qualification checks exact integration-state preservation. The
living robot retains its asynchronous render thread and epoch/ready protocol.
Its frame polling can return a cached image; fast polling is not a render FPS
measurement. Client-side geometry raycasting/context menus are replaced by the
server-backed image picking and Assets controls.

## Measured CPU result

`runs/server-rooms-cpu-v2/campaign.json` retains all six native worker cases:
manual and robot mode in each room. All six passed startup, repeated-frame,
camera-motion and control checks. The three real robot-session route functions
also passed start, camera and stop calls through the app adapters.

| Room | Manual first frame | Median warm manual request | Manual frame payload | Robot first frame | Median warm robot request |
| --- | --- | --- | --- | --- | --- |
| Living room | 9.34 s | 0.110 s | 81 KB | 11.85 s | 0.003 s, cached |
| Bedroom | 16.36 s | 0.297 s | 79 KB | 12.73 s | 0.512 s |
| Laundry | 15.87 s | 0.379 s | 69 KB | 25.66 s | 0.582 s |

Robot packets include both camera feeds and were 130–217 KB. These measurements
exclude network latency and depend on the server's concurrent load. The
previous browser scenes referenced approximately 900 MB, 1.10 GB and 963 MB
respectively. They are no longer requested by the CPU client.

Run the local qualification again with a new output directory:

```bash
python scripts/check-server-rooms.py --output runs/new-server-room-check
PYTHONPATH=src python -m pytest -q tests/test_room_server.py
node tests/room-server-client.test.mjs
```

Use the prepared processing Python for the qualification script. It dispatches
each room into its existing native environment and retains failure logs, JSON
packets and exact transmitted JPEGs. No training episodes are generated.

Direct page/adaptor checks and native worker execution passed. Socket operations
are blocked in the execution sandbox (`Operation not permitted`), and an ASGI
HTTP check hit its thread-wakeup timeout there. Browser/network end-to-end
behavior and a live app restart were therefore not qualified. The running app
must be relaunched from a terminal that can open its local listening socket.

## Manual washer and dryer doors

The server viewer uses an acceleration and braking ramp for appliance doors.
The manual controller changes the speed and tracking gains. The joint targets,
14 N·m torque limit, native contacts, drum latches, and 1 ms physics steps
remain in effect. During door travel MuJoCo can put resting objects to sleep
when there is no held object, spinning drum or braking drum. The worker restores
the original model flags after each frame. Robot and offline runs keep their
existing controllers. Manual viewer trajectories can differ from those runs.

The browser requests the next sample when the current one arrives. EGL sends
an image every 50 simulation steps. Software rendering groups up to 100 steps
during isolated door travel. To time opening and closing both appliances with
images, run the following from the checkout.

```bash
python3 scripts/check-server-doors.py --output runs/server-doors-$(date +%s)
```

The output records the backend, angle and elapsed time for each worker response.
Measurements exclude room startup, browser painting and network latency.
