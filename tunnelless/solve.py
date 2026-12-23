"""Stage 3: Fluent solver via PyFluent (settings API).

Units: the settings API works in SI (m, m/s, rad/s), regardless of the display units.
The plan is in mm and is converted here.

Verified on Fluent 2025 R2 with E_V1 (18 Dec 2026). Text values (e.g. "k-omega",
"Coupled") are validated by the server: safe_set() shows the allowed ones if any does
not fit. Fixed pressure-velocity coupling: pseudo-transient Coupled.
"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from .fluent_utils import (FluentSetupError, first_working, object_names, resolve_selections, safe_set,
                           write_fresh)

log = logging.getLogger("tunnelless.solve")
MM = 1e-3

REPORT_FILE = "forces.out"
AUTOSAVE_DIR = "autosave"


def launch_solver(case: dict, workdir: Path, graphics: bool | str = False):
    """graphics: False (solve, no graphics), True/"hidden" (hidden window) or "null".

    "null" = no window and Fluent's null graphics driver (-gu -driver null). Added on 20 Dec
    2026 because with "hidden" Fluent exits ("Abnormal Exit") when launched from the
    Windows service (no desktop); from a terminal "hidden" works. "null" saves the pictures
    from both (verified from the worker service with E_V2 and E_V3, 21 Dec 2026)."""
    import ansys.fluent.core as pyfluent

    from .fluent_utils import apply_ansys_root

    apply_ansys_root(case)
    s = case["solver"]
    if graphics == "null":
        ui = {"ui_mode": pyfluent.UIMode.NO_GUI, "graphics_driver": pyfluent.FluentWindowsGraphicsDriver.NULL}
    elif graphics:
        ui = {"ui_mode": pyfluent.UIMode.HIDDEN_GUI}
    else:
        ui = {"ui_mode": pyfluent.UIMode.NO_GUI_OR_GRAPHICS}
    return pyfluent.launch_fluent(
        mode=pyfluent.FluentMode.SOLVER,
        precision=s.get("precision", "double"),
        processor_count=int(s.get("processes", 8)),
        product_version=case.get("tools", {}).get("fluent_version"),
        cwd=str(workdir),
        **ui,
    )


def wheel_omega(case: dict, wheel: dict) -> float:
    w = case["walls"]["wheels"].get("omega", "auto")
    if w in (None, "auto"):
        return case["flow"]["velocity"] / (wheel["radius"] * MM)
    return float(w)


def zone_map(solver, plan: dict) -> dict[str, list[str]]:
    # A single cell zone: if there are more, the geometry left an internal region (e.g. the
    # inside of a bar not subtracted) separated by a two-sided wall ("x:n-shadow").
    cells = object_names(solver.settings.setup.cell_zone_conditions.fluid)
    if len(cells) > 1:
        walls = object_names(solver.settings.setup.boundary_conditions.wall)
        shadows = [z for z in walls if z.endswith("-shadow")]
        raise FluentSetupError(f"The mesh has {len(cells)} fluid zones {cells}; there should be one. "
                               f"Two-sided walls: {shadows}. Check geometry/sc_log.txt (subtraction "
                               "domain - car) and redo geometry and mesh.")
    walls = object_names(solver.settings.setup.boundary_conditions.wall)
    zmap, errors = resolve_selections(plan["selections"], walls)
    if errors:
        raise FluentSetupError("Mesh zones do not match the plan:\n  - " + "\n  - ".join(errors)
                               + f"\nWall zones in Fluent: {walls}")
    return zmap


def set_boundary_types(solver):
    bc = solver.settings.setup.boundary_conditions
    all_zones = []
    for kind in ("wall", "velocity_inlet", "pressure_outlet", "symmetry"):
        try:
            all_zones += object_names(getattr(bc, kind))
        except Exception:  # noqa: BLE001
            pass
    wanted = {"inlet": "velocity-inlet", "outlet": "pressure-outlet", "symmetry": "symmetry"}
    for name, typ in wanted.items():
        zs = [z for z in all_zones if z.lower() == name or z.lower().startswith(name + ":")]
        if not zs:
            raise FluentSetupError(f"zone '{name}' not found in the mesh. Zones: {all_zones}")
        bc.set_zone_type(zone_list=zs, new_type=typ)
        log.info("Zone %s -> %s", zs, typ)


def setup_physics(solver, case: dict):
    s = case["solver"]
    vis = solver.settings.setup.models.viscous
    safe_set(vis.model, "k-omega", "viscous.model")
    safe_set(vis.k_omega_model, "sst", "viscous.k_omega_model")
    t = s.get("turbulence", {})
    safe_set(vis.options.corner_flow_correction.enabled, bool(t.get("corner_flow_correction", True)),
             "corner_flow_correction")
    safe_set(vis.options.production_limiter.enabled, bool(t.get("production_limiter", True)),
             "production_limiter")
    safe_set(vis.near_wall_treatment.wall_omega_treatment, str(t.get("wall_omega_treatment", "tabulated")),
             "near_wall_treatment.wall_omega_treatment")

    # Fluent default air (constant density and viscosity). It is checked.
    try:
        air = solver.settings.setup.materials.fluid["air"]
        rho = air.density.value()
        if abs(rho - case["flow"]["density"]) > 1e-3:
            log.warning("air density in Fluent %.4f != %.4f in case.yaml", rho, case["flow"]["density"])
    except Exception as e:  # noqa: BLE001
        log.warning("could not read the air density: %s", e)


def setup_boundaries(solver, case: dict, plan: dict, zmap: dict[str, list[str]]):
    bc = solver.settings.setup.boundary_conditions
    U = float(case["flow"]["velocity"])

    inlet = bc.velocity_inlet["inlet"]
    safe_set(inlet.momentum.velocity_magnitude.value, U, "inlet.velocity_magnitude")
    safe_set(inlet.turbulence.turbulence_specification, "Intensity and Viscosity Ratio",
             "inlet.turbulence_specification", required=False)
    safe_set(inlet.turbulence.turbulent_intensity, float(case["flow"]["turbulent_intensity"]),
             "inlet.turbulent_intensity", required=False)
    safe_set(inlet.turbulence.turbulent_viscosity_ratio, float(case["flow"]["turbulent_viscosity_ratio"]),
             "inlet.turbulent_viscosity_ratio", required=False)

    outlet = bc.pressure_outlet["outlet"]
    safe_set(outlet.momentum.gauge_pressure.value, 0.0, "outlet.gauge_pressure")

    walls = object_names(bc.wall)

    def wall_zones(prefix):
        return [z for z in walls if z.lower() == prefix or z.lower().startswith(prefix + ":")]

    # Moving ground: velocity U towards -x (same as the air far from the car). The
    # selections with wall: ground (RAD, contact patch) get the same translation.
    g = case["walls"]["ground"]
    ground_like = wall_zones("ground") + [z for sel, kind in plan["walls"].items()
                                          if kind == "ground" for z in zmap[sel]]
    for z in ground_like:
        m = bc.wall[z].momentum
        if g.get("moving", True):
            safe_set(m.wall_motion, "Moving Wall", f"{z}.wall_motion")
            safe_set(m.relative, False, f"{z}.relative", required=False)
            safe_set(m.rotating, False, f"{z}.rotating", required=False)
            safe_set(m.speed.value, float(g.get("speed", U)), f"{z}.speed")
            safe_set(m.direction, [-1.0, 0.0, 0.0], f"{z}.direction")
        log.info("Wall %s: moving in translation %s m/s in -x", z, g.get("speed", U))

    # Top and side: frictionless wall (specified shear stress = 0).
    for name in case["walls"].get("slip", []):
        for z in wall_zones(name):
            m = bc.wall[z].momentum
            safe_set(m.shear_condition, "Specified Shear", f"{z}.shear_condition")
            log.info("Wall %s: slip (zero shear)", z)

    # Wheels: rotating wall, axis +y through each wheel's axle. With axis +y and omega > 0,
    # the contact velocity is omega x r = omega*j x (-R k) = -omega R i  (towards -x).
    axis = case["walls"]["wheels"].get("axis_direction", [0.0, 1.0, 0.0])
    for sel, kind in plan["walls"].items():
        if kind != "rotating":
            continue
        fam = sel.split("_")[0]
        wheel = plan["wheels"].get(fam)
        if wheel is None:
            raise FluentSetupError(f"rotating selection '{sel}' has no measured wheel (W) in family '{fam}'")
        omega = wheel_omega(case, wheel)
        origin = [c * MM for c in wheel["axis_origin"]]
        for z in zmap[sel]:
            m = bc.wall[z].momentum
            safe_set(m.wall_motion, "Moving Wall", f"{z}.wall_motion")
            safe_set(m.relative, False, f"{z}.relative", required=False)
            safe_set(m.rotating, True, f"{z}.rotating")
            safe_set(m.rotation_speed.value, omega, f"{z}.rotation_speed")
            safe_set(m.rotation_axis_origin, origin, f"{z}.rotation_axis_origin")
            safe_set(m.rotation_axis_direction, list(axis), f"{z}.rotation_axis_direction")
        log.info("Wheel %s: omega = %.3f rad/s (R = %.2f mm), axis at %s m", sel, omega, wheel["radius"], origin)


def setup_reference(solver, case: dict, plan: dict):
    ref = solver.settings.setup.reference_values
    safe_set(ref.velocity, float(case["flow"]["velocity"]), "reference.velocity")
    safe_set(ref.density, float(case["flow"]["density"]), "reference.density")
    safe_set(ref.length, plan["L"] * MM, "reference.length")
    if "A_ref" in plan:
        # Area of the FULL car. Fluent integrates half the car: the coefficients Fluent
        # computes would come out halved; ours (results.py) carry the factor 2.
        safe_set(ref.area, plan["A_ref"] * MM * MM, "reference.area")
    safe_set(ref.pressure, 0.0, "reference.pressure", required=False)


def report_groups(plan: dict, zmap: dict[str, list[str]]) -> dict[str, list[str]]:
    """Group -> Fluent wall zones: force groups, extra reports and total."""
    groups = dict(plan["force_groups"])
    groups.update(plan.get("extra_reports", {}))
    groups["total"] = list(plan["selections"])
    return {g: sorted({z for s in sels for z in zmap[s]}) for g, sels in groups.items()}


def setup_reports(solver, case: dict, plan: dict, zmap: dict[str, list[str]], workdir: Path) -> list[str]:
    """Per group: drag (force in -x), lift (force in +z) and M_y about the moment center.

    Plus the total (all selections). Everything in a single report file."""
    rd = solver.settings.solution.report_definitions
    center = [c * MM for c in case["results"].get("moment_center", [0, 0, 0])]
    names = []
    for g, zones in report_groups(plan, zmap).items():
        for comp, vec in (("drag", [-1.0, 0.0, 0.0]), ("lift", [0.0, 0.0, 1.0])):
            n = f"{g}-{comp}"
            rd.force.create(n)
            r = rd.force[n]
            safe_set(r.zones, zones, f"{n}.zones")
            safe_set(r.force_vector, vec, f"{n}.force_vector")
            safe_set(r.report_output_type, "Force", f"{n}.report_output_type", required=False)
            names.append(n)
        n = f"{g}-my"
        rd.moment.create(n)
        r = rd.moment[n]
        safe_set(r.zones, zones, f"{n}.zones")
        safe_set(r.mom_center, center, f"{n}.mom_center")
        safe_set(r.mom_axis, [0.0, 1.0, 0.0], f"{n}.mom_axis")
        safe_set(r.report_output_type, "Moment", f"{n}.report_output_type", required=False)
        names.append(n)

    rf = solver.settings.solution.monitor.report_files
    rf.create("forces")
    f = rf["forces"]
    safe_set(f.report_defs, names, "report_file.report_defs")
    out = (Path(workdir) / REPORT_FILE).resolve()
    # Fluent does not overwrite an existing report file: it writes forces_1_1.out
    # and results would read the forces of a previous attempt.
    for old in out.parent.glob(out.stem + "*" + out.suffix):
        old.unlink()
    safe_set(f.file_name, str(out), "report_file.file_name")
    safe_set(f.frequency, int(case["solver"].get("report_every", 1)), "report_file.frequency", required=False)
    log.info("%d report definitions in %s", len(names), REPORT_FILE)
    return names


def setup_numerics(solver, case: dict):
    s = case["solver"]
    meth = solver.settings.solution.methods
    safe_set(meth.p_v_coupling.flow_scheme, "Coupled", "flow_scheme")
    if s.get("pseudo_transient", True):
        first_working(meth.pseudo_time_method.formulation.coupled_solver,
                      ["global-time-step", "Global Time Step"], "pseudo_time_method")
    first_working(meth.spatial_discretization.gradient_scheme,
                  ["least-square-cell-based", "Least Squares Cell Based"], "gradient_scheme")
    if s.get("order", "second") == "second":
        disc = meth.spatial_discretization.discretization_scheme
        for eq, val in (("pressure", "second-order"), ("mom", "second-order-upwind"),
                        ("k", "second-order-upwind"), ("omega", "second-order-upwind")):
            safe_set(disc[eq], val, f"discretization.{eq}", required=(eq in ("pressure", "mom")))


def disable_residual_stop(solver) -> None:
    """Runs exactly solver.iterations: no stop on the residual criteria.

    By default Fluent stops when every scaled residual is below 1e-3. E_V2 (20 Dec 2026)
    stopped at iteration 52 ("solution is converged") with continuity 3e-4 and k 9.7e-4;
    the team decided (19 Dec) to keep a fixed number of iterations."""
    res = solver.settings.solution.monitor.residual
    try:
        first_working(res.options.criterion_type, ["none", "None"], "residual criterion_type")
        log.info("Residual convergence check: off (criterion_type none)")
        return
    except Exception as e:  # noqa: BLE001
        log.warning("criterion_type none not accepted (%s); disabling the check per equation", e)
    eqs = object_names(res.equations)
    for eq in eqs:
        safe_set(res.equations[eq].check_convergence, False, f"residual {eq}.check_convergence")
    log.info("Residual convergence check: off for %s", eqs)


def setup_autosave(solver, case: dict, workdir: Path) -> Path | None:
    """Fluent autosave every solver.autosave_every iterations in solve/autosave/
    (solution-<iteration>.dat.h5, and the .cas the first time). By default it keeps them all
    (autosave_keep = 0); N > 0 keeps only the N most recent. Returns the folder, or None if
    disabled."""
    s = case["solver"]
    every = int(s.get("autosave_every", 0) or 0)
    folder = Path(workdir) / AUTOSAVE_DIR
    # leftovers of a previous attempt: Fluent does not overwrite in batch and does not warn
    shutil.rmtree(folder, ignore_errors=True)
    if every <= 0:
        return None
    folder.mkdir(parents=True)
    a = solver.settings.file.auto_save
    safe_set(a.data_frequency, every, "auto_save.data_frequency")
    safe_set(a.case_frequency, "if-case-is-modified", "auto_save.case_frequency", required=False)
    safe_set(a.root_name, str((folder / "solution").resolve()), "auto_save.root_name")
    keep = int(s.get("autosave_keep", 0) or 0)
    safe_set(a.retain_most_recent_files, keep > 0, "auto_save.retain_most_recent_files", required=False)
    if keep > 0:
        safe_set(a.max_files, keep, "auto_save.max_files", required=False)
    log.info("Autosave every %d iterations in %s (keeps %s)", every, folder, keep or "all")
    return folder


def run_solver(solver, case: dict, plan: dict, mesh_file: Path, workdir: Path, out_name: str = "solution") -> Path:
    workdir = Path(workdir)
    solver.settings.file.read_mesh(file_name=str(mesh_file))
    solver.settings.mesh.check()
    set_boundary_types(solver)
    zmap = zone_map(solver, plan)
    setup_physics(solver, case)
    setup_boundaries(solver, case, plan, zmap)
    setup_reference(solver, case, plan)
    setup_numerics(solver, case)
    setup_reports(solver, case, plan, zmap, workdir)
    disable_residual_stop(solver)
    autosave = setup_autosave(solver, case, workdir)

    s = case["solver"]
    if s.get("initialization", "hybrid") == "hybrid":
        solver.settings.solution.initialization.hybrid_initialize()
    else:
        solver.settings.solution.initialization.standard_initialize()
    cas = workdir / f"{out_name}.cas.h5"
    dat = workdir / f"{out_name}.dat.h5"
    write_fresh(lambda f: solver.settings.file.write_case(file_name=f), cas, dat)
    n = int(s["iterations"])
    log.info("Running %d iterations", n)
    solver.settings.solution.run_calculation.iterate(iter_count=n)
    write_fresh(lambda f: solver.settings.file.write_case_data(file_name=f), cas, dat)
    log.info("Case and data written to %s", cas)
    # iterate() returns without an exception when Fluent stops early (divergence: "Divergence
    # detected in AMG solver", floating point exception...). E_V2 (20 Dec 2026) stopped at
    # ~50 of 500 and results/post ran on that state. The case/data above is kept to look at it.
    done = iterations_done(workdir)
    if done is not None and done < n:
        raise FluentSetupError(
            f"The solve stopped at iteration {done} of {n} (divergence? see the Fluent transcript). "
            f"Case/data of that state in {cas}; autosaves kept.")
    if autosave is not None:  # solve complete: the autosaves are no longer needed
        shutil.rmtree(autosave, ignore_errors=True)
        log.info("Autosaves deleted (%s)", autosave)
    return cas


def iterations_done(workdir: Path) -> int | None:
    """Iterations written in forces.out (one row per iteration), None if it cannot be read."""
    from .results import read_report_file

    try:
        cols = read_report_file(Path(workdir) / REPORT_FILE)
    except (OSError, ValueError) as e:
        log.warning("Could not count the iterations in %s: %s", REPORT_FILE, e)
        return None
    it = next((v for k, v in cols.items() if k.lower() == "iteration"), None)
    if it is None:
        return len(next(iter(cols.values())))
    return int(it[-1]) if len(it) else 0


def omega_check(case: dict, plan: dict) -> list[str]:
    """Informative text for the log: omega used versus U/R."""
    out = []
    for fam, w in plan["wheels"].items():
        om = wheel_omega(case, w)
        out.append(f"{fam}: omega = {om:.3f} rad/s, U/R = {case['flow']['velocity'] / (w['radius'] * MM):.3f} rad/s, "
                   f"contact v = {om * w['radius'] * MM:.3f} m/s")
    return out

