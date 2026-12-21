<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="tunnelless/web/assets/logo-white.svg">
    <img src="tunnelless/web/assets/logo-black.svg" alt="Tunnelless" height="96">
  </picture>
</p>

# Tunnelless: automated half-car FSAE CFD

Turns the `.step` of the SolidWorks assembly into forces per group, coefficients, balance
and post-processing images, with no manual steps:

```
STEP ──► plan ──► geometry ──► mesh ──► solver ──► results ──► post
       (Python+OCP) (SpaceClaim  (Fluent    (Fluent)   (Python)    (Fluent,
                     batch)       Meshing)                          images)
```

It is used from the web GUI (it queues runs for a worker on the compute PC) or from the
command line (individual stages). The GUI is available in English, Spanish, French, German
and Portuguese, with a dark and a light theme (selectors in the header).

| Document | Contents |
|---|---|
| [docs/method.md](docs/method.md) | Domain, BOIs, names -> zones -> forces, coefficients, wheels |
| [docs/deployment.md](docs/deployment.md) | Windows services, publishing on the internet (Caddy, router, DDNS), security, updating |
| [docs/status.md](docs/status.md) | What is verified, what is not, open decisions and proposed improvements |
| [docs/phase0_lessons.md](docs/phase0_lessons.md) | First complete execution (E_V1): errors, times, operation |

## Installation (Windows, compute PC)

Requirements: Ansys 2025 R2 (Fluent SP03 or later, SpaceClaim) and Python 3.11 to 3.13.

```bat
git clone https://github.com/reXavis/tunnelless.git
cd tunnelless
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -e .[dev]
```

Check the `tools` paths in `config/case.yaml` (`ansys_root`, `spaceclaim_exe`).

## Web GUI and worker

```
 browser ◄─websocket─► tunnelless gui (NiceGUI) ──writes──► runs/<project>/<run>/run.json (status: queued)
                     tunnelless worker ◄──reads the queue──┘  (one by one, by enqueue date)
                            └─► subprocess: tunnelless stages <run> ──► SpaceClaim / Fluent
```

No database: the queue is the `run.json` files with `status: queued`. The GUI only writes
`run.json` and `cancel.request`; the worker is the only one launching Ansys, so restarting
the GUI does not affect a running simulation.

```bat
tunnelless user add <name>   :: the first time (the GUI does not start without users)
tunnelless worker            :: or scripts\worker.bat
tunnelless gui               :: http://localhost:8080, or scripts\gui.bat
```

On the compute PC they run as Windows services behind Caddy (HTTPS):
[docs/deployment.md](docs/deployment.md).

Screens:

- **New run** (5 steps with a 3D viewer): 1) STEP: the validator applies the same rules as
  the plan stage and **blocks** if there are solids without a zone, split `S_` pairs or zones
  in two groups (names are fixed in SolidWorks). 2) Case: template (`config/case.yaml` or
  `config/templates/*.yaml`) and fields; the run only stores the changes. 3) Scenes.
  4) Default or own cameras (built-in generator). 5) Name, project, comparison.
- **Runs**: table; a click opens the run with **Monitor** (residuals, $C_L$, $C_D$, log) and
  **Results** (KPIs against the reference ★, forces per zone with Σ = total, $\Delta F_z$,
  images as mosaic or gallery, side by side). Clone, requeue, cancel, download (on-the-fly
  zip of results and/or `.cas/.dat`) and delete (only hides it: noted in `runs/_gui.json`,
  the folder is not deleted).
- **Settings** (gear): edits `case.yaml`, `naming.yaml` and `post.yaml` (validates and leaves
  a `.bak`) and commits and pushes the file to the repo, so `git pull` does not clash. It
  affects new runs; every run keeps its copy in `config/`.
- **Language and theme** (header): saved per browser in two cookies (`/prefs`); the login
  page follows them too.

The STEP uploaded in New run (`runs/_uploads/`) is deleted when the page closes; the
launched run keeps its own copy in `input/`.

`run.json` states: `queued`, `running:<stage>`, `done`, `failed:<stage>`, `cancelled`.
Every run keeps `geometry.scdocx` (+ `geometry.pmdb`, which Fluent Meshing imports), `mesh.msh.h5` and `solution.cas.h5/.dat.h5`. During the
solve, Fluent autosaves the `.dat` in `solve/autosave/` every 100 iterations ("Autosave"
field of the Case step; 0 = off). They are deleted when the solve finishes well; if it fails
or is cancelled, they are all kept to resume by hand in Fluent. Results never go to the repo
(`runs/` in `.gitignore`).

Testing without Ansys (any PC): `tunnelless worker --dry-run`. Plan and results are real;
geometry, mesh, solver and post are simulated (E_V1 forces scaled with $U^2$).
`TUNNELLESS_DRYRUN_DT` = seconds per iteration (0.02 by default).

## Command line

```bat
:: check names, domain, BOIs, A_ref and wheels (seconds, no Ansys)
tunnelless check path\E_V1.STEP -v

:: complete run (creates runs\E\<date>_E_V1\ and executes the 6 stages)
tunnelless run path\E_V1.STEP --project E --note "reference"

:: re-run stages of a run (e.g. only the post of two cameras, or from the mesh on)
tunnelless stages runs\E\20261217_180000_E_V1 --only post --scenes E1_cp_oilflow --cameras iso1 bottom
tunnelless stages runs\E\20261217_180000_E_V1 --from mesh

:: table of every run (runs\results.csv; the worker updates it by itself)
tunnelless index
```

## Configuration

| File | Contents |
|---|---|
| `config/case.yaml` | Domain and BOIs (multiples of L), mesh, flow, boundaries, solver, results, Ansys paths |
| `config/naming.yaml` | Families by component prefix, rules by solid name, force groups |
| `config/post.yaml` | Scenes (layers, fields, ranges, colormaps, mirror), mesh quality, cameras |
| `config/cameras/E_V1.json` | Default cameras (m, orthographic) |

The CAD names in `naming.yaml` (prefixes such as `FW_`, `CH_`, and solids such as `MORRO` or
`PERCY_n`) come from SolidWorks and are kept as they are.

## Structure

```
config/            case, naming and post YAML; cameras
tunnelless/
  geometry/        step_reader.py (OCP), plan.py (bbox, domain, BOIs, A_ref, wheels)
  spaceclaim/      sc_prep.py (IronPython, inside SpaceClaim), runner.py
  naming.py        naming rules and force groups
  mesh.py          Fluent Meshing watertight
  solve.py         solver, boundaries, reports
  yplus.py         mean and max y+ per group
  results.py       averages, coefficients, balance
  post.py          scenes, cameras, quality histogram
  pipeline.py      stages;  dryrun.py: simulated stages
  run.py           run folder, run.json, results.csv
  worker.py        queue and run execution;  monitor.py: live residuals and forces
  validate.py      GUI name validator (+ display mesh)
  web/             app.py (core + downloads + preferences), ui.py (NiceGUI pages), i18n.py (languages
                   and themes), auth.py (login), meshes.py (STL), assets/ (logos)
  cli.py           command line
scripts/           worker.bat, gui.bat, install_services.ps1 (NSSM)
deploy/Caddyfile   HTTPS proxy
tests/             pytest (synthetic STEP and simulated Fluent session)
```

## License

Copyright (C) 2026 the Tunnelless authors.

Tunnelless is free software: you can redistribute it and/or modify it under the terms of the
GNU General Public License as published by the Free Software Foundation, either version 3 of
the License, or (at your option) any later version. See [LICENSE](LICENSE).
