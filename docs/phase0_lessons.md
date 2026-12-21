# Phase 0: lessons from the first complete execution (Ansys 2025 R2, E_V1)

Reference run: `runs/E/20261217_221733_E_V1` (on the compute PC; results are not versioned).
Dates: 2026-12-17/18. PC: 6 physical cores / 12 threads, 32 GB RAM, Windows 10,
Fluent 2025 R2, PyFluent (ansys-fluent-core) 0.40.2, Python 3.12.

This run was made before the project moved to English: its post-processing folders use the
Spanish names (`post/calidad_malla/histograma.*`, camera `abajo`, scene `E5_oq_mala`, ...).
The names below are the current ones.

## 1. Run result

Half car, k-omega SST, pseudo-transient Coupled, single precision, 15 m/s, moving ground,
rotating wheels (omega = U/R = 57.6 rad/s), RAD in translation with the ground.
Poly-hexcore mesh 10.38 M cells, 12 layers. 500 iterations, mean of the last 100
(full car, A_ref = 1.015 m²):

| | Value |
|---|---|
| CL | -0.955 (CLA -0.970 m², 66.8 N of downforce) |
| CD | 0.868 (CDA 0.881 m², 60.7 N) |
| L/D | 1.10 |
| Front balance | 35.7 % |
| Sum of groups - total | ~1e-6 N |

Forces settle around iteration 50; the total lift oscillates ±2 N.
Per group: `results/forces_by_group.csv` of that run.

Compared with the team's previous simulations: everything matches except the floor (fl) and
the wheels. Known difference: there the RAD (contact patch) had zero velocity; here it moves
with the ground. Not quantified.

## 2. Errors found and how they were fixed (all in main)

| Stage | Symptom | Cause | Fix |
|---|---|---|---|
| cli | `-v` after the subcommand: "unrecognized arguments" | argparse only on the root parser | common parent parser |
| SpaceClaim | `'TrimmedSpace' object has no attribute 'Copy'`; empty `sc_report.json`; unassigned symmetry face | V252 API different from assumed; IronPython json fails with non-ASCII; GetBoundingBox adds ~2.5e-3 mm | see sc_prep.py: `world_copy`, `_ascii`, tolerance 1e-2 mm |
| SpaceClaim | Combine.Intersect fails with an isolated bar (RSW rod) and subtracts 0.34 L too much | Combine not robust | subtraction with the modeler `Body.Subtract`, checked against OCP (625.011 m³) |
| SpaceClaim | `'DesignBody' object has no attribute 'TransformToMaster'` | non-instanced bodies | `world_copy` covers both cases |
| mesh | Fluent Meshing does not find the .scdocx | relative path and cwd = mesh/ | absolute run path |
| mesh | "Discovery.exe path doesn't exist" | two v252 installations; AWP_ROOT252 points to the one without Discovery | `tools.ansys_root` in case.yaml |
| mesh | 2 cell zones (fluid + fluid_1, 84 717 cells) and a double `-shadow` wall | the isolated bar leaves a cavity; with "only fluid, no voids" it is filled with fluid | SetupType "fluid and solid regions and/or voids"; solve requires 1 fluid zone |
| mesh/solve | the solver read the old mesh | `write_mesh` does not overwrite in batch and raises no error | `write_fresh`: delete first and check mtime |
| solve | `'rsw_rods:171'` does not belong to any selection | a selection can yield several zones with a `:n` suffix | `match_zones` accepts suffixes |
| solve | out of memory in the 1st iteration ("Failed to allocate ... amg.c") | double precision + Coupled + 10.4 M cells > 32 GB | single precision in mesh and solver |
| solve | results would read the forces of a previous attempt | if `forces.out` exists, Fluent writes `forces_1_1.out` | delete previous report files |
| post | colormap `cool-warm` does not exist; `on_location` and `scene.graphics_objects.create` inactive; `colors.background` inactive; `total-pressure-coefficient` does not exist | 25R2 names/paths | colormaps `diverging-cool-to-warm`/`sequential-inferno`, `onzone`, `go[name] = {}`, `invert_background`, Cpt as a custom field function |
| post | stage aborted at E3/zoom7: `wta(1st) to string->symbol` | intermittent PyFluent failure after `save_picture` (the image is written) | tolerated if the image exists |

Harmless warnings: `report_output_type = 'Force' ... the object is not active` (forces.out is
already in N). In SpaceClaim, "WARNING possible internal face" is diagnostics only
(ContainsPoint gives false positives on thin edges).

## 3. Operation on this PC

- **Check that Fluent is free** (`fl_mpi*`, `cx*` processes) before launching mesh, solve or
  post. Orphan `mpiexec` processes may remain after interruptions: they can be closed.
- **Memory**: with the solve running Fluent uses ~25-28 GB and <2 GB are left free. A
  stage started as a background task of another program can be killed when memory runs low
  (one attempt was lost at iteration 89). Outside the worker, launch the heavy stages detached:
  `Start-Process .venv\Scripts\tunnelless.exe -ArgumentList 'stages','<run>','--only','solve' -RedirectStandardOutput ... -WindowStyle Hidden`.
- **Times** (10.4 M cells, 8 processes, single): meshing ~12 min (volume 6.8 min); solver
  setup ~8 min; ~34-40 s/iteration (500 it ≈ 4.5 h); results <1 min; post
  (4 scenes × 20 cameras) ~5 min.
- There was no autosave during the iterations then: an interruption lost all the solve
  progress (since 19 Dec: `solver.autosave_every`).

## 4. Mesh quality and wall treatment (added after phase 0)

- `post.yaml: mesh_quality` -> `post/mesh_quality/histogram.png|json`: histogram of the field
  (orthogonal-quality, 0-0.2 in 20 bins) in the fluid zone, with the total cell count and the
  cells below. Computed in the post stage with `results.plot.histogram.get_values()` (inactive
  without data loaded). In E_V1: 5509 of 10 380 919 cells with OQ < 0.2 (0.053 %), 143 < 0.05.
- Scene `E5_low_oq`: car in grey + cells with OQ < 0.2 in red (`cells_below` layer: cell
  register field-value/less-than + `create_volume_surface`, surface `<register>_vol`). They
  are at the junctions of bars with wheels/chassis, floor edges and wing endplates.
- `case.yaml: solver.turbulence.wall_omega_treatment` (`tabulated` | `correlation`), default
  `tabulated`. The E_V1 reference run was computed with `correlation` (the Fluent 25R2
  default, not set back then).

## 5. Pending

The open decisions and what remains to be verified are in [status.md](status.md).
