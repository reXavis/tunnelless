# Changelog

Versions follow [Semantic Versioning](https://semver.org).

## 1.0.0

First stable version: a STEP of the car goes in, and forces, balance and images come out.

### Included

- Six-stage pipeline: plan, geometry (SpaceClaim), mesh (Fluent Meshing), solve, results and post
  (Fluent), for Ansys 2025 R2.
- Naming rules that turn SolidWorks names into Fluent zones and force groups, checked before meshing.
- Worker with a file-based queue, cancellation and recovery after a crash.
- Web GUI: 3D viewer, run wizard, live monitor, comparison, image gallery, downloads and settings.
  Five languages, dark and light themes.
- Login, HTTPS and installation as Windows services.
- Dry-run mode, to use everything without Ansys.

### Last fixes before the release

- Fluent is closed and its processes are checked before the next stage starts. A solver that survived
  its exit had left the PC without memory.
- Cancelling a run also kills the orphan Intel MPI processes (`mpiexec`, `hydra_pmi_proxy`) that kept
  its folder locked, whatever the order in which they are found.
- Images are rendered with the null graphics driver by default, which works from a Windows service.
- First boundary layer height: 1.4 mm (before, 1.65 mm).
- `tunnelless --version`.
