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
