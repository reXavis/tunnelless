<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="tunnelless/web/assets/logo-white.svg">
    <img src="tunnelless/web/assets/logo-black.svg" alt="Tunnelless" height="110">
  </picture>
</p>

<h1 align="center">Tunnelless</h1>

<p align="center">
  <b>No wind tunnel? Drop a STEP file, get your car's aero.</b><br>
  Automated Ansys Fluent simulations of a Formula Student car, from CAD to forces and images.
</p>

<p align="center">
  <img alt="Version 1.0.0" src="https://img.shields.io/badge/version-1.0.0-9b1f35">
  <img alt="Ansys 2025 R2" src="https://img.shields.io/badge/Ansys-2025%20R2-f0a03c">
  <img alt="Python 3.11 to 3.13" src="https://img.shields.io/badge/Python-3.11%20to%203.13-3776ab">
  <img alt="License GPL-3.0-or-later" src="https://img.shields.io/badge/license-GPL--3.0--or--later-555">
</p>

![New run: the parts of the STEP coloured by force zone, with the name checks on the left](docs/images/new_run.png)

## What it does

```mermaid
flowchart LR
  S([STEP]) --> P[Plan<br/><i>Python</i>] --> G[Geometry<br/><i>SpaceClaim</i>] --> M[Mesh<br/><i>Fluent Meshing</i>]
  M --> V[Solve<br/><i>Fluent</i>] --> R[Results<br/><i>Python</i>] --> I[Post<br/><i>Fluent</i>] --> O([Forces, balance, images])
```

- **Hands-off.** Domain, refinement boxes, named selections, mesh, solver and post-processing
  are built from the assembly. A 10 M cell run takes about 5 hours, none of them yours.
- **Catches mistakes before the solve.** Part names are checked in a 3D viewer. A solid
  without a zone blocks the run in seconds, not after the night.
- **Forces per part.** $C_L$, $C_D$, front balance and mean $y^+$ for every group, with the sum
  checked against the total.
- **Compare designs.** $\Delta F_z$ against a reference run and images side by side.
- **Use it from anywhere.** Web GUI with login, queue, live residuals, five languages and two themes.
- **Try it without Ansys.** Dry-run mode simulates the Ansys stages on any computer.

| Live monitor | Results |
|---|---|
| ![Residuals, CL and CD while the solver runs](docs/images/monitor.png) | ![Coefficients and forces per zone](docs/images/results.png) |

<sub>Screenshots of a dry run with the synthetic car of the tests: the numbers are not CFD results.</sub>

## Quick start

On the compute PC: Windows, Ansys 2025 R2 (Fluent SP03 or later, and SpaceClaim), Python 3.11 to 3.13.

```bat
git clone https://github.com/reXavis/tunnelless.git
cd tunnelless
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -e .

tunnelless user add <name>
tunnelless worker
```

In a second console, with the environment activated, run `tunnelless gui` and open
<http://localhost:8080>. Check the Ansys paths first, in the `tools` section of `config/case.yaml`.

Without Ansys, start the worker with `tunnelless worker --dry-run`.

To skip the GUI: `tunnelless check car.STEP` validates the names and `tunnelless run car.STEP`
executes everything. See the [user guide](docs/usage.md).

## How it works

```mermaid
flowchart LR
  B[Browser] <-->|HTTPS| C[Caddy] <--> W[GUI<br/><i>NiceGUI</i>]
  W -->|queues| Q[(runs/<br/>run.json)]
  Q -->|one at a time| K[Worker]
  K --> A[SpaceClaim and Fluent]
  A -->|forces, images, log| Q
  Q -->|live monitor| W
```

There is no database: the queue and the state of each run are plain files in its folder. Only
the worker launches Ansys, so restarting the GUI never touches a running simulation.

The model is half a car with moving ground and rotating wheels, k-omega SST, on a poly-hexcore
mesh. Everything is sized with the car length:

![Side view of the domain and the refinement boxes](docs/images/domain.svg)

## Adapt it to your car

Four files in `config/`, most of them editable from the GUI:

| File | What you change there |
|---|---|
| `naming.yaml` | CAD prefixes (`FW_`, `RW_`, `CH_`...), zones and force groups |
| `case.yaml` | Domain, mesh, speed, solver, wheelbase, Ansys paths |
| `post.yaml` | Scenes, fields, ranges and colormaps |
| `cameras/*.json` | Camera positions |

## Documentation

| | |
|---|---|
| [User guide](docs/usage.md) | GUI, command line, run folder |
| [Method](docs/method.md) | Domain, naming, boundary conditions, coefficients, model limits |
| [Deployment](docs/deployment.md) | Windows services, HTTPS, security, updating |
| [Ansys notes](docs/ansys_notes.md) | Fluent and SpaceClaim 2025 R2 pitfalls, times and memory |
| [Development](docs/development.md) | Code structure, tests, releases |
| [Changelog](CHANGELOG.md) | What changed in each version |

## License

[GPL-3.0-or-later](LICENSE). Copyright (C) 2026 the Tunnelless authors. Ansys, Fluent and SpaceClaim
are products of Ansys, Inc.; you need your own license.
