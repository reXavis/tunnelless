# Development

```bat
pip install -e .[dev]
pytest
```

The tests need no Ansys: they use a synthetic STEP (`tests/make_step.py`) and a simulated Fluent
session (`tests/fluent_mock.py`) that checks every settings path against Fluent 2025 R2. Set
`TUNNELLESS_TEST_STEP` to a real STEP to test the plan stage with it as well.

## Dry run

`tunnelless worker --dry-run` runs the whole flow on any computer. Plan and results are real;
geometry, mesh, solve and post are simulated, with sample forces scaled with $U^2$.
`TUNNELLESS_DRYRUN_DT` sets the seconds per iteration (0.02 by default).

## Structure

```
config/              case, naming and post YAML; cameras
tunnelless/
  cli.py             command line
  pipeline.py        the six stages; dryrun.py simulates the Ansys ones
  geometry/          STEP reading (OpenCascade) and plan: domain, boxes, A_ref, wheels
  spaceclaim/        sc_prep.py runs inside SpaceClaim (IronPython); runner.py launches it
  naming.py          naming rules and force groups
  mesh.py            Fluent Meshing, watertight workflow
  solve.py           solver setup, boundaries, reports; yplus.py
  results.py         averages, coefficients, balance
  post.py            scenes, cameras, quality histogram
  fluent_utils.py    helpers to configure and close Fluent
  run.py             run folder, run.json, results.csv
  worker.py          queue and execution; monitor.py reads live residuals and forces
  validate.py        name validator of the GUI and display mesh
  web/               app.py (core and API), ui.py (pages), i18n.py (languages, themes),
                     auth.py (login), meshes.py (STL), assets/ (logos)
scripts/  deploy/    Windows services and HTTPS proxy
tests/
```

## Conventions

- Everything in English. GUI texts go through `t()`, with their translations in `web/i18n.py`.
- CAD names (`MORRO`, `PERCY`...) come from SolidWorks and are not translated.

## Releases

Versions follow [Semantic Versioning](https://semver.org): major for changes that break existing runs
or configuration files, minor for features, patch for fixes.

1. Update `__version__` in `tunnelless/__init__.py` (the only place in the code), the README badge and
   `CHANGELOG.md`.
2. Run `pytest`.
3. Tag the commit on `main`: `git tag -a vX.Y.Z -m "Tunnelless X.Y.Z"`, and push the tag.

The compute PC runs `main`. New work goes in a branch until it is ready to be deployed.
