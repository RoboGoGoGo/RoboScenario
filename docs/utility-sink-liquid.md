# Native liquid contact with the CAD utility sink

`utility_sink_liquid.py` is a private Genesis 1.5.0 DFSPH experiment using the
current laundry sink's complete CAD bowl mesh. It is not flowing water in the
current room, faucet emission, robot pouring, cloth/liquid coupling or a
replacement room profile. The public laundry still reports that water flow is
not implemented.

The bowl's original 1,560 triangles remain intact, without decimation or convex
replacement. Coincident CAD face-seam vertices are welded only for independent
inside/outside surface queries. Genesis consumes the original source mesh. The
experiment uses a 4 mm SDF grid and a declared physical rubber stopper over the
CAD bowl's real 28 mm radius drain opening. It does not create an invisible
fluid floor or reposition particles after initialization.

The static pool starts with a nominal 7.962624 liters of authored liquid. Each case checks
all native active mass, particle count, finite state, density-solve residual,
floor/footprint containment and independent triangle-surface penetration at
current advected positions. Native solver boundary diagnostics are explicitly
labeled as pre-advection/coupling samples.

| Particle spacing | Substep | Particles | Native mass | Maximum sampled enamel penetration |
| --- | --- | --- | --- | --- |
| 12 mm | 2 ms | 4,608 | 7.962624 kg | 0 |
| 8 mm | 2 ms | 15,552 | 7.962625 kg | 0.038 mm |
| 12 mm | 1 ms | 4,608 | 7.962624 kg | 0 |

All three one-second static cases retain their initial native active mass, with
no particles below the bowl or outside its footprint. Maximum mean density-solve
residuals are 0.0935%, 0.0998% and 0.0333%, respectively. These two spacings and
two timesteps do not establish continuum convergence, calibrated water dynamics
or reliable pouring. Measured wall times include other concurrent checks and
are not a controlled performance comparison.

Those retained containment cases use the solver coefficient `mu=.001`. Its
viscous acceleration has kinematic-viscosity dimensions, so that coefficient
must not be read as water's dynamic viscosity in Pa·s. The later finite-flow
candidate uses explicit SI density, dynamic viscosity and surface tension,
converts dynamic to kinematic viscosity before native construction, and checks
the solver's viscosity timestep limit. Nominal properties alone still do not
establish calibrated water behaviour.

`runs/utility-sink-liquid-matrix-v1/qualification.json` records the source hashes,
individual receipts and scope. Reproduce a fresh case with the isolated Genesis
environment:

```sh
python scripts/check-utility-sink-liquid.py --output runs/sink-check-new
python scripts/check-utility-sink-liquid.py --particle-size .008 --output runs/sink-check-fine-new
```

Earlier trials remain intact. `utility-sink-liquid-v2` exposed the open drain;
`v3` added the physical stopper but its falling block splashed outside the bowl
and failed the containment criterion. The splash's fidelity is not qualified.
The passing cases check an initially contained pool, a separate physical
condition. None generates robot episodes, datasets or training data.

Genesis documents its [rigid coupling and SDF parameters](https://genesis-world.readthedocs.io/en/v1.4.0/api_reference/engine/material/rigid.html)
and [cross-solver coupling](https://genesis-world.readthedocs.io/en/v1.4.0/user_guide/theory/coupling/index.html).
The installed 1.5.0 implementation, exact CAD bytes and retained diagnostics
govern this experiment; documentation alone does not qualify room integration.
