# Current living room

The public `/living-room` workspace uses one full-detail profile for preview,
manual interaction and the mobile robot. The source scans and native geometry
retain 444,855 imported triangles and original map bytes/resolution. Eight
architectural surfaces use authored 4K wood/plaster. No source mesh is decimated.
The original MuJoCo 3.3.1 physical model, native contacts and controllers remain
in use; this appearance update does not silently change the physics runtime.

The complete browser sweep passed all 17 movable assets, seven articulated
fixtures and both switches. The detailed renderer now follows native lamp and
TV state, including the seven initially hidden colour-bar meshes and power LED.
Light mounts, colour, material opacity and emission come from the native model;
PBR intensity and penumbra are authored, not measured photometry. Same-pose and
camera framebuffer comparisons verify that both switches visibly change the
rendered scene.

Robot front, wrist and external Scene views use actual native camera frusta.
The pose packet and native JPEG cameras refer to the same cached native sample.
The browser renders PBR from those poses; workers retain their original native
JPEG sensor images for the existing observation contract.
The full-quality renderer queues at most one GPU frame at a time. This avoids
an accumulating render queue without lowering mesh or texture quality. It does
not establish real-time CPU physics or matching asynchronous wall-time trajectories.

The native toy-car browser test checks cancellation, a physical unsupported
lift greater than 15 cm, persistent finger contact and release onto a support.
The three existing scanned rigid toy choices remain available. This is not
all-asset robot grasp qualification. Teddy, pillows and other soft furnishings
remain rigid in this room; private soft-body experiments are preserved separately.

Additional current-room tests verify the train and wooden robot after a
collision-checked approach (`runs/living-pbr-train-approach-grasp-browser-v1`
and `runs/living-pbr-robot-toy-approach-grasp-browser-v1`). Their privileged test
controller drives the existing native API, then uses the normal browser grasp
and release controls. This verifies physically reachable pickups; automatic
navigation has not been added to the product. The original remote-stance train
attempt is retained as a failed check rather than a pickup result.

Exact artifacts, source hashes and native/browser receipts are referenced by
`assets/room_detail/living-pbr-current.json`. The previous native JPEG renderer
is tagged `archive/rooms/2026-12-11/living-native-renderer`; its locked scene
pack preserves all 1,522 native resources in
`runs/archives/living-native-renderer-20261211`.
