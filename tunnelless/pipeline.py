"""The six stages of a run. Each one reads what the previous one left in the run folder,
so a stage can be re-run without repeating the previous ones (e.g. only post)."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from .fluent_utils import close_fluent
from .monitor import TRANSCRIPT
from .run import STAGES, Run
from .yplus import YPLUS_FILE

log = logging.getLogger("tunnelless.pipeline")


def stage_plan(run: Run):
    from .geometry.plan import build_plan, summary, write_plan

    cfg = run.config()
    plan = build_plan(run.step_file, cfg.case, cfg.naming)
    write_plan(plan, run.path("geometry", "geometry_plan.json"))
    text = summary(plan)
    run.path("geometry", "plan_summary.txt").write_text(text, encoding="utf-8")
    log.info("Geometry plan:\n%s", text)
    from .solve import omega_check
    for line in omega_check(cfg.case, plan):
        log.info("Wheel %s", line)
    run.meta["geometry"] = {"L_mm": plan["L"], "A_ref_m2": plan.get("A_ref", 0) * 1e-6,
                            "selections": plan["selections"]}
    run.save()


def stage_geometry(run: Run, headless: bool = True):
    from .spaceclaim.runner import run_spaceclaim

    cfg = run.config()
    out = run_spaceclaim(run.folder / "geometry" / "geometry_plan.json", run.folder / "geometry", cfg.case,
                         headless=headless)
    rep = json.loads((run.folder / "geometry" / "sc_report.json").read_text(encoding="utf-8"))
    log.info("SpaceClaim OK: %s, faces per selection %s", out, rep.get("faces_per_selection"))


def mesh_geometry_file(geo_dir: Path) -> Path:
    """Geometry Fluent Meshing imports: geometry.pmdb (since 20 Dec 2026).

    Importing .scdocx goes through Fluent's CAD reader (it launches Discovery) and failed
    from the Windows service with "Error in CAD Import". Runs made before that only have
    .scdocx: it is still used for them, with a warning."""
    pmdb = geo_dir / "geometry.pmdb"
    if pmdb.exists():
        return pmdb
    scdocx = geo_dir / "geometry.scdocx"
    log.warning("%s does not exist; importing %s (Fluent's CAD reader may fail). "
                "Re-run the geometry stage to get the .pmdb", pmdb, scdocx.name)
    return scdocx


def stage_mesh(run: Run):
    from .mesh import launch_meshing, run_mesh

    cfg = run.config()
    workdir = run.path("mesh", "x").parent
    meshing = launch_meshing(cfg.case, workdir)
    try:
        run_mesh(meshing, mesh_geometry_file(run.folder / "geometry"), run.plan(), cfg.case,
                 workdir / "mesh.msh.h5")
    finally:
        close_fluent(meshing)


def stage_solve(run: Run):
    from .solve import launch_solver, run_solver, zone_map

    cfg = run.config()
    workdir = run.path("solve", "x").parent
    solver = launch_solver(cfg.case, workdir, graphics=False)
    try:
        _start_transcript(solver, workdir / TRANSCRIPT)
        plan = run.plan()
        run_solver(solver, cfg.case, plan, run.folder / "mesh" / "mesh.msh.h5", workdir)
        zmap = zone_map(solver, plan)
        (workdir / "zone_map.json").write_text(json.dumps(zmap, indent=1), encoding="utf-8")
        _yplus_safe(solver, plan, zmap, workdir / YPLUS_FILE)
    finally:
        close_fluent(solver)


def _start_transcript(solver, path) -> None:
    """Fluent transcript to a file: the GUI reads the live residuals from it (monitor.py).
    PyFluent 0.40: Transcript.start(file_name, write_to_stdout) adds a callback that
    writes every received block; if it was already streaming it does not open another stream."""
    try:
        solver.transcript.start(file_name=str(path), write_to_stdout=False)
    except Exception as e:  # noqa: BLE001
        log.warning("No transcript (the GUI will not show residuals): %s", e)


def _yplus_safe(solver, plan, zmap, out) -> bool:
    """y+ per group; a failure here must not ruin a solve of hours (the data is already written)."""
    from .yplus import compute_yplus, write_yplus

    try:
        write_yplus(compute_yplus(solver, plan, zmap), out)
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("y+ per group not computed: %s", e)
        return False


def ensure_yplus(run: Run, cfg) -> dict | None:
    """solve/yplus.json; if missing (older runs) and data exists, computes it in Fluent without graphics."""
    from .solve import launch_solver, zone_map
    from .yplus import read_yplus

    out = run.folder / "solve" / YPLUS_FILE
    if not out.exists() and cfg.case["results"].get("yplus", True):
        cas = run.folder / "solve" / "solution.cas.h5"
        if not (cas.exists() and cas.with_name("solution.dat.h5").exists()):
            log.warning("No %s and no solve data: y+ not computed", out.name)
            return None
        log.info("Computing y+ per group from %s", cas)
        solver = launch_solver(cfg.case, run.folder / "solve", graphics=False)
        try:
            solver.settings.file.read_case_data(file_name=str(cas))
            plan = run.plan()
            _yplus_safe(solver, plan, zone_map(solver, plan), out)
        finally:
            close_fluent(solver)
    return read_yplus(out)


def stage_post(run: Run, scenes: list[str] | None = None, cameras=None):
    from .post import load_cameras, run_post
    from .solve import launch_solver, zone_map

    cfg = run.config()
    cams = load_cameras(cfg.cameras_path(), cameras or cfg.post.get("cameras", "all"))
    workdir = run.path("post", "x").parent
    # "graphics: null" without quotes is YAML's null (None): it means the null driver
    mode = cfg.post.get("graphics", "hidden")
    mode = "null" if mode is None else str(mode).lower()
    if mode not in ("hidden", "null"):
        raise ValueError(f"post.yaml graphics = '{mode}': use hidden or null")
    log.info("Post graphics: %s", mode)
    solver = launch_solver(cfg.case, workdir, graphics=mode)
    try:
        solver.settings.file.read_case_data(file_name=str(run.folder / "solve" / "solution.cas.h5"))
        zmap = zone_map(solver, run.plan())
        imgs = run_post(solver, cfg.post, cams, zmap, workdir, scenes, case=cfg.case)
        log.info("%d images", len(imgs))
    finally:
        close_fluent(solver)


def stage_results(run: Run):
    from .results import add_yplus, compute, plot_monitors, read_report_file, write_results
    from .solve import REPORT_FILE

    cfg = run.config()
    cols = read_report_file(run.folder / "solve" / REPORT_FILE)
    res = add_yplus(compute(cols, cfg.case, run.plan()), ensure_yplus(run, cfg))
    out = run.path("results", "x").parent
    write_results(res, out)
    plot_monitors(cols, out / "monitors.png", res["average_last"])
    run.meta["results"] = res
    run.save()
    s = res["summary"]
    log.info("CL = %s, CD = %s, front balance = %s, mean y+ = %s", s.get("CL"), s.get("CD"),
             s.get("front_balance"), s.get("yplus_avg"))


FUNCS = {
    "plan": stage_plan,
    "geometry": stage_geometry,
    "mesh": stage_mesh,
    "solve": stage_solve,
    "post": stage_post,
    "results": stage_results,
}


def run_stages(run: Run, stages: list[str], dry_run: bool = False, **kw):
    """Executes the requested stages in order. dry_run: the Ansys stages are simulated (dryrun.py)."""
    funcs = dict(FUNCS)
    if dry_run:
        from . import dryrun
        funcs.update(dryrun.FUNCS)
        run.meta["dry_run"] = True
        run.save()
    fh = run.attach_log()
    try:
        for name in STAGES:
            if name not in stages:
                continue
            with run.stage(name):
                if name == "geometry":
                    funcs[name](run, headless=kw.get("headless", True))
                elif name == "post":
                    funcs[name](run, scenes=kw.get("scenes"), cameras=kw.get("cameras"))
                else:
                    funcs[name](run)
    finally:
        logging.getLogger("tunnelless").removeHandler(fh)
        fh.close()
