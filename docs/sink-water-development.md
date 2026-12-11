# Native CAD sink and finite water inlet

The flow experiment is private. The current laundry does not yet offer running
water. It creates native diagnostic checkpoints and source receipts, with no
robot episodes, datasets or Workspace jobs.

The CAD-contact candidate retains all 218,652 source visual triangles, source
link inertias and joint frames. The bowl and spout retain their full 33,816
contact triangles; cabinet/handle contacts use the explicit authored CAD
primitives. The assembled native model has 34,692 contact triangles. No visual
decimation or automatic watertight wrapping is enabled.

The liquid uses declared 20 °C water density, dynamic viscosity and surface
tension. The Genesis 1.5 SPH viscosity input is kinematic viscosity, calculated
as dynamic viscosity divided by density. Declaring SI properties does not
establish physical calibration. A finite native inlet follows the measured
valve angle, with a declared speed/angle law rather than simulated pipe pressure.
It stops before its native emitter could recycle an already active particle.

The independent native joint audit in `runs/utility-sink-joint-dynamics-v1`
found imported armatures of 0.1 for both hinges. Explicit CAD bindings restore
0.02 for the cabinet and 0.005 for the tap, with native readback of armature,
damping, friction and limits. Its tap controller peak is 0.172726 N·m and the
transmitted-effort peak is 0.003566 N·m. The inferred friction stays within the
declared 0.02 N·m tap friction. The final valve fraction is below 2%.

The controller-output getter reports the clamped native drive effort. The
transmitted-effort getter additionally accounts for armature acceleration and
passive damping/friction; it is a separate measured quantity. The flow checker
now records both and applies the 1.2 N·m controller cap to controller output.
Earlier receipts are retained and are not retrospectively relabeled as passes.

The corrected 4 mm / 0.5 ms flow candidate in
`runs/utility-sink-cad-flow-v3` closes the valve, stops emitting and conserves
its 1,739 particles (0.111096 kg). It still fails the declared basin-containment
target. Ballistic splash has been observed in earlier position/velocity traces;
low wall penetration and mass conservation alone do not establish realistic
water. Numerical resolution and physical calibration remain open.

`scripts/check-sink-water-resolution.py` compares bounded initial impact with
the same geometry, native joint dynamics, physical inlet and SI properties at
finer particle spacing/substeps. It retains particle identities, positions,
velocities, mass, speed quantiles and solver diagnostics. Completed comparisons
are in `runs/utility-sink-impact-2mm-v2` and
`runs/utility-sink-impact-2mm-half-step-v2`; the common-source comparison is
`runs/sink-water-convergence-v1/comparison.json`. At 1.9 s the 4 mm trial spills
0.383 g and the 2 mm trial spills 0.926 g. Halving the 2 mm timestep changes
the 0.8 s 99th-percentile speed by about 15%. Convergence is not established.
An independent source-distance query now filters exact mesh bounds and works
in bounded batches, preserving all source triangles; the first finer attempt's
large temporary-memory failure remains recorded separately.

`scripts/check-sink-capillary-drop.py` isolates capillarity from rigid contacts
using a native free drop, zero gravity, unchanged SI viscosity/density and no
post-initialization particle setters. The reference is the small-amplitude
Rayleigh mode-2 frequency, with radius derived from actual native mass. A fit
must show multiple resolved extrema and low residual; returning a fitted
number alone does not establish an oscillation.

The initial mesh-sampler diagnostic exposed a spacing mismatch: the pinned
regular sampler uses a rounded count and a linspace over mesh bounds. The
subsequent ellipsoid has exact integer lattice extents, verified on native
particle positions. With surface tension disabled, its 2,272 particles remain
stationary throughout 0.8 s (`runs/water-capillary-drop-zero-tension-v1`). With
standard native CSF enabled, 1 mm, half-timestep and 0.5 mm comparisons all
disperse before completing the reference check. Thus sink geometry alone does
not explain the unresolved water behavior.

`capillary_cohesion.py` is a private conservative cohesion alternative. Its
coefficient follows the planar-interface first moment of the cubic kernel;
independent numerical energy differentiation checks force, net momentum and
torque. Its process-local native neighbor task leaves installed engine files
and public workers untouched. Native droplet frequency and spatial convergence
must pass before considering sink contact or any room release. Compilation
failures of the initial native bindings are retained as failures.

The compiled cohesion candidate also fails the free-drop reference
(`runs/water-capillary-cohesion-1mm-v4`); conserved pair momentum is insufficient
evidence of correct fluid dynamics. Native pressure-solver ablations now report
the last-substep complementarity error and iteration count. Disabling pressure
warm-starting fails the domain-clearance check at 0.125 s. Tightening density
and divergence tolerances to 0.001% with a 500-iteration cap fails at 0.0875 s,
despite a final measured pressure error of 0.000857%. Receipts are in
`runs/water-capillary-no-warm-start-v1` and
`runs/water-capillary-tight-pressure-v1`. Thus these pressure settings do not
resolve the capillary instability; no physical water property or particle
trajectory was altered to pass the reference.

An independent initial-force audit now separates implementation agreement from
physical correctness (`runs/water-capillary-initial-force-v1`). It evaluates
the cubic kernel, density, color gradient and continuum surface force in NumPy,
then compares them with the unmodified native kernels before any time step.
The largest acceleration difference is 0.0000276 m/s², below one millionth of
the peak component. Native positions and velocities remain unchanged. The
initial net-force cancellation ratio is 3.13e-8, so this symmetric initial
configuration does not demonstrate a large momentum imbalance. However, local
surface curvature ranges from -86.6 to 594.6 m⁻¹, and 56 particles initially
accelerate outward despite the authored convex ellipsoid. Peak acceleration is
41.2 m/s². These results identify a local surface discretization issue to
investigate; matching the native implementation does not validate its physics
or establish the sole cause of the subsequent instability. Separate tests
check translation/permutation invariance, pair-force cancellation and the SI
length-scaling law for capillary acceleration.

The private surface-energy-gradient candidate in
`runs/water-surface-energy-initial-force-v3` matches an independent force
evaluation and conserves net force to native precision. Its energy uses the
one-sided planar-interface normalization; independent finite differences and
SI scaling checks pass. Nevertheless it disperses by 0.0575 s in
`runs/water-surface-energy-drop-v1`. A conservative gradient alone is not a
valid physical free-surface discretization.

The subsequent attractive/repulsive two-kernel candidate is derived from a
pair energy with zero continuum bulk-pressure moment and analytically
normalized planar interface energy. Both moments and the force gradient are
independently checked (`tests/test_capillary_bikernel.py`); its native initial
force audit is `runs/water-bikernel-initial-force-v1`. The 1 mm drop stays
bounded through 0.8 s (`runs/water-bikernel-drop-v1`), but no acceptable
Rayleigh oscillation is observed. It is still unqualified. Half-time-step and
half-spacing trials check whether this behavior converges; bounded particles
alone do not qualify water or the furnished sink.

The [SPlisHSPlasH Akinci implementation](https://github.com/InteractiveComputerGraphics/SPlisHSPlasH/blob/master/SPlisHSPlasH/SurfaceTension/SurfaceTension_Akinci2013.cpp)
was reviewed as an established cohesion/curvature comparison. Its coefficient
is not assumed to be the SI surface tension in these independent candidates.

The diagnostic-completion flag does not grant
containment, calibrated-water or room capabilities. No particle containment
forces, pose corrections or relaxed spill thresholds are added to pass a run.
