# User guide

## Web GUI

**New run** has five steps, with a 3D viewer:

1. **Geometry and names**: upload the STEP. The validator applies the same rules as the plan stage
   and blocks the run if a solid has no zone, an `S_` pair is split or a zone belongs to two groups.
   Names are fixed in SolidWorks, not here.
2. **Case**: template (`config/case.yaml` or `config/templates/*.yaml`) and fields. The run stores
   only the changes.
3. **Post-processing**: scenes to render.
4. **Cameras**: the default ones or your own, with the built-in generator.
5. **Review and enqueue**: name, project, note.

**Runs** lists every run. A click opens:

- **Monitor**: residuals, $C_L$, $C_D$ and log, live.
- **Results**: coefficients against the reference (★), forces per zone, $\Delta F_z$ and images as
  mosaic or gallery, side by side with another run.
- **Clone**, **requeue**, **cancel**, **download** (a zip with the results, the `.cas/.dat` or both)
  and **delete**, which only hides the run: its folder stays on disk.

**Settings** (gear) edits `case.yaml`, `naming.yaml` and `post.yaml`. It validates the file, leaves
a `.bak`, commits and pushes. It affects new runs only: each run keeps its own copy in `config/`.
The `tools` section (Ansys paths) can only be changed on the compute PC.

Language and theme are saved per browser.

## Command line

```bat
:: names, domain, refinement boxes, A_ref and wheels (seconds, no Ansys)
tunnelless check path\E_V1.STEP -v

:: complete run: creates runs\E\<date>_E_V1\ and executes the 6 stages
tunnelless run path\E_V1.STEP --project E --note "reference"

:: repeat stages of a run
tunnelless stages runs\E\<run> --only post --scenes E1_cp_oilflow --cameras iso1 bottom
tunnelless stages runs\E\<run> --from mesh

:: table of every run (runs\results.csv; the worker keeps it updated)
tunnelless index
```

`tunnelless <command> --help` lists the options.

## Run folder

```
runs/<project>/<date>_<name>/
  run.json      status, stages and case summary
  input/        STEP
  config/       copy of the configuration used
  geometry/     geometry.scdocx, geometry.pmdb (the one Fluent Meshing imports)
  mesh/         mesh.msh.h5
  solve/        solution.cas.h5, solution.dat.h5, forces.out, transcript.trn
  results/      results.json, forces_by_group.csv, monitors.png
  post/         <scene>/<camera>.png, mesh_quality/
```

Status: `queued`, `running:<stage>`, `done`, `failed:<stage>`, `cancelled`.

Fluent saves the `.dat` in `solve/autosave/` every 100 iterations (`solver.autosave_every`, 0 = off).
These files are deleted when the solve finishes well and kept if it fails or is cancelled, to resume
by hand in Fluent.

`runs/` is in `.gitignore`: results and cases never go to the repository.
