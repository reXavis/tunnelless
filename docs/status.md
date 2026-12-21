# Status (21 Dec 2026)

## Verified

- **Tests** (`pytest`, no Ansys): STEP reading and plan, naming rules, every Fluent settings
  path against `settings_252` of ansys-fluent-core 0.40.2 (simulated session,
  `tests/fluent_mock.py`), report file and coefficients, validator, GUI core, worker in
  dry-run, zip download, login, language/theme preferences.
- **Ansys 2025 R2 with E_V1** (17-18 Dec), stage by stage: SpaceClaim (subtraction with
  `Body.Subtract`, 21 named selections), mesh (10.38 M poly-hexcore cells), solver, results
  ($\sum$ groups - total ~1e-6 N) and post. Details in [phase0_lessons.md](phase0_lessons.md).
- **Deployment** (19 Dec): NSSM services, Caddy with a real domain, DDNS and web login.
- **Real runs from the Windows service** (E_V2, 20 Dec): SpaceClaim in batch without a user
  session, `.pmdb` export (`Workbench.Fluent.ExportPMDB`) and import in Fluent Meshing with
  the named selections, mesh and solve. The solve runs exactly the requested iterations
  (the default residual stop at 1e-3 is disabled; E_V2 had stopped at iteration 52).
- **Post with `graphics: null`** (no window, null driver): verified from a terminal (E_V2,
  100 images). With `hidden`, Fluent exits when launched from the service.

## Not verified on the compute PC

All of this has only been tested in dry-run (Linux):

- Post with `graphics: null` launched by the worker service (the repo default is still
  `hidden`).
- Several runs in the queue on the compute PC (queue, orphan recovery and single worker
  were reworked on 21 Dec and tested in dry-run).
- Cancelling a run with Fluent open (psutil kills the tree and runs `cleanup-fluent-*`).
- Live residuals with `solver.transcript.start(file_name=...)` of PyFluent 0.40.
- Response format of `surface_integrals.get_*` for the y+ per group.
- GUI validator with the real E_V1.STEP (same logic as the plan stage, which was verified).
- Download of a several-GB `.dat` over the internet.
- Autosave (`file.auto_save`, paths checked against `settings_252`): that Fluent accepts
  `case_frequency = if-case-is-modified`.
- Push from Settings with the git credentials of the PC.
- The English names of the post output (`post/mesh_quality/histogram.*`, cameras `bottom`,
  `left`, `top`, `rear`, `front`, scene `E5_low_oq`) in a real Fluent run; only the names
  changed, not the Fluent calls.

## Open decisions (model, not code)

- **y+** 15-90 on almost the whole car (~100 on the wheels): wall functions. First height
  1.65 mm, 12 layers.
- **Mesh quality**: minimum OQ 0.021 (5509 cells < 0.2), Fluent suggests "Improve Volume Mesh".
- **RAD** moves with the ground; the team's previous simulations had it at 0.
- Q = 500 (normalized) iso-surface to validate; inlet 1 % / ratio 10 and PERCY curvature
  8/16 mm chosen without a specification.
- E_V1 was computed with `wall_omega_treatment: correlation` and the mesh in double
  precision; the default is now `tabulated` and single precision.
- `bottom` camera: the legend covers the car.

## Proposed improvements (not implemented)

Estimates from E_V1 (~35 s/it, 500 it ≈ 4.5 h; forces stable around iteration 50 with ±2 N
oscillation). Team decision (19 Dec): 1 and 2 stay as they are for now.

1. **Stop on force convergence** instead of 500 fixed iterations (moving average of $C_L$
   and $C_D$, minimum number of iterations). It could save ~2 h per run (unchecked estimate).
2. **`solver.processes` 6 instead of 8** (6 physical cores). Measure 20 iterations with each
   value first.

Done on 19 Dec: `.dat` autosave (`solver.autosave_every`, not verified in Fluent), removed
the JSON API the GUI did not use, Settings with commit and push on save, STEP uploads
deleted when New run closes, the whole project in English with a GUI in five languages and
a light/dark theme.
