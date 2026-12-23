# Ansys 2025 R2 notes

What we learned running Tunnelless on a real PC: problems already solved in the code, and what to
expect in time and memory. Useful before changing anything that talks to Ansys.

## Problems and fixes

| Stage | Symptom | Cause | Fix |
|---|---|---|---|
| cli | `-v` after the subcommand: "unrecognized arguments" | argparse only on the root parser | common parent parser |
| SpaceClaim | `'TrimmedSpace' object has no attribute 'Copy'`; empty `sc_report.json`; unassigned symmetry face | V252 API different from assumed; IronPython json fails with non-ASCII; GetBoundingBox adds ~2.5e-3 mm | see sc_prep.py: `world_copy`, `_ascii`, tolerance 1e-2 mm |
| SpaceClaim | Combine.Intersect fails with an isolated bar (RSW rod) and subtracts 0.34 L too much | Combine not robust | subtraction with the modeler `Body.Subtract`, checked against OCP (625.011 m³) |
| SpaceClaim | `'DesignBody' object has no attribute 'TransformToMaster'` | non-instanced bodies | `world_copy` covers both cases |
| mesh | Fluent Meshing does not find the .scdocx | relative path and cwd = mesh/ | absolute run path |
| mesh | "Error in CAD Import" with the .scdocx from the Windows service | CAD reader of Fluent Meshing | export `.pmdb` with `Workbench.Fluent.ExportPMDB` and import that |
| mesh | "Discovery.exe path doesn't exist" | two v252 installations; AWP_ROOT252 points to the one without Discovery | `tools.ansys_root` in case.yaml |
| mesh | 2 cell zones (fluid + fluid_1, 84 717 cells) and a double `-shadow` wall | the isolated bar leaves a cavity; with "only fluid, no voids" it is filled with fluid | SetupType "fluid and solid regions and/or voids"; solve requires 1 fluid zone |
| mesh/solve | the solver read the old mesh | `write_mesh` does not overwrite in batch and raises no error | `write_fresh`: delete first and check mtime |
| solve | `'rsw_rods:171'` does not belong to any selection | a selection can yield several zones with a `:n` suffix | `match_zones` accepts suffixes |
| solve | out of memory in the 1st iteration ("Failed to allocate ... amg.c") | double precision + Coupled + 10.4 M cells > 32 GB | single precision in mesh and solver |
| solve | stops early (E_V2, iteration 52) | default residual stop at 1e-3 | the residual stop is always disabled and the iterations done are counted |
| solve | results would read the forces of a previous attempt | if `forces.out` exists, Fluent writes `forces_1_1.out` | delete previous report files |
| post | colormap `cool-warm` does not exist; `on_location` and `scene.graphics_objects.create` inactive; `colors.background` inactive; `total-pressure-coefficient` does not exist | 25R2 names/paths | colormaps `diverging-cool-to-warm`/`sequential-inferno`, `onzone`, `go[name] = {}`, `invert_background`, Cpt as a custom field function |
| post | stage aborted at E3/zoom7: `wta(1st) to string->symbol` | intermittent PyFluent failure after `save_picture` (the image is written) | tolerated if the image exists |
| post | Fluent exits when launched from the Windows service | the hidden window needs a desktop | `graphics: null` in post.yaml (null driver) |
| all | out of memory when the next stage starts | `session.exit()` returns without checking that Fluent has closed | `close_fluent` waits for the processes and forces the exit |
| cancel | the run folder cannot be deleted | the cleanup script leaves `mpiexec` and `hydra_pmi_proxy` alive | the worker kills them once they have no parent |

Harmless warnings: `report_output_type = 'Force' ... the object is not active` (forces.out is
already in N). In SpaceClaim, "WARNING possible internal face" is diagnostics only
(ContainsPoint gives false positives on thin edges).

## Times and memory

Measured with E_V1: 10.4 M cells, 8 processes, single precision, on a PC with 6 cores / 12 threads,
32 GB of RAM and Windows 10.

| Stage | Time |
|---|---|
| Mesh | ~12 min |
| Solver setup | ~8 min |
| Solve, 500 iterations | ~4.5 h (34-40 s per iteration) |
| Results | <1 min |
| Post, 4 scenes and 20 cameras | ~5 min |

- The solve uses 25-28 GB. Close other programs, and keep single precision: in double, 10 M cells do
  not fit in 32 GB.
- Do not open another Fluent while the worker is running.
- To launch a heavy stage outside the worker, detach it from the console:
  `Start-Process .venv\Scripts\tunnelless.exe -ArgumentList 'stages','<run>','--only','solve' -WindowStyle Hidden`.

## Mesh quality

The post stage writes `post/mesh_quality/histogram.png` and `.json` with the cells of orthogonal quality
below 0.2, and the scene `E5_low_oq` shows them in red. In E_V1 they were 5509 of 10 380 919 cells
(0.053 %), at the junctions of the bars with wheels and chassis, the floor edges and the wing endplates.
