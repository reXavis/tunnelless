"""Dry-run mode: simulates the stages that need Ansys, to test the worker and the GUI on
any PC (no SpaceClaim or Fluent).

  plan      real (Python + OpenCascade, same as in a normal run)
  geometry  waits and writes a sample sc_report.json
  mesh      waits
  solve     writes forces.out and transcript.trn iteration by iteration (forces that
            converge to the E_V1 per-group values scaled with U^2; residuals that
            decrease with noise) and a sample yplus.json
  results   real (reads the simulated forces.out)
  post      placeholder images (scene / camera) and a mesh quality histogram

Time per iteration: environment variable TUNNELLESS_DRYRUN_DT (s, default 0.02).
Everything it writes carries "dry-run" in the log and in run.json (meta["dry_run"] = true).
"""
from __future__ import annotations

import json
import logging
import os
import time
import zlib

import numpy as np

from .monitor import TRANSCRIPT
from .run import Run

log = logging.getLogger("tunnelless.dryrun")

# Mean forces of E_V1 (500 it, U = 15 m/s), half car: drag, lift, M_y.
E_V1 = {
    "ch_main": (4.262, 13.475, 11.636), "ch_morro": (5.914, 2.497, -2.069), "ch_percy": (5.814, 3.079, -0.928),
    "ch_rods": (2.177, 0.297, -1.015), "fl": (1.436, -21.710, -20.693), "fsw_rods": (1.233, 0.490, -0.321),
    "fsw_wheel": (11.089, 9.446, -2.962), "fw": (7.346, -36.192, 23.660), "rsw_rods": (1.059, 0.149, -0.094),
    "rsw_wheel": (8.223, 5.044, 5.554), "rw": (12.147, -43.407, -78.910),
}
RESIDUALS = ["continuity", "x-velocity", "y-velocity", "z-velocity", "k", "omega"]


def _dt() -> float:
    return float(os.environ.get("TUNNELLESS_DRYRUN_DT", "0.02"))


def _wait(seconds: float, what: str):
    log.info("dry-run: %s (%.1f s simulated)", what, seconds)
    time.sleep(seconds)


def stage_geometry(run: Run, headless: bool = True):
    plan = run.plan()
    _wait(20 * _dt(), "SpaceClaim")
    rep = {"dry_run": True, "faces_per_selection": {s: 1 for s in plan["selections"]}}
    run.path("geometry", "sc_report.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")


def stage_mesh(run: Run):
    _wait(40 * _dt(), "Fluent Meshing")
    run.path("mesh", "mesh_dryrun.txt").write_text("dry-run: no mesh\n", encoding="utf-8")


def stage_solve(run: Run):
    from .solve import REPORT_FILE

    cfg = run.config()
    plan = run.plan()
    n = int(cfg.case["solver"]["iterations"])
    U = float(cfg.case["flow"]["velocity"])
    scale = (U / 15.0) ** 2
    rng = np.random.default_rng(zlib.crc32(str(run.meta.get("id", "")).encode()))
    groups = list(plan["force_groups"])
    base = {g: np.array(E_V1.get(g, (1.0, 0.0, 0.0))) * scale * (1 + 0.05 * rng.standard_normal()) for g in groups}
    names = [f"{g}-{c}" for g in groups + ["total"] for c in ("drag", "lift", "my")]

    wd = run.path("solve", "x").parent
    fo, tr = wd / REPORT_FILE, wd / TRANSCRIPT
    for p in (fo, tr):
        if p.exists():
            p.unlink()
    log.info("dry-run: Fluent, %d iterations", n)
    with open(fo, "w", encoding="utf-8") as f_out, open(tr, "w", encoding="utf-8") as f_tr:
        f_out.write('"forces"\n(' + " ".join(f'"{h}"' for h in ["Iteration"] + names) + ")\n")
        res0 = rng.uniform(0.5, 1.0, len(RESIDUALS))
        for i in range(1, n + 1):
            if i == 1 or i % 20 == 1:
                f_tr.write("\n  iter  " + "  ".join(f"{r:>10s}" for r in RESIDUALS) + "     time/iter\n")
            decay = np.exp(-i / max(n / 6, 1))
            row, tot = [], np.zeros(3)
            for g in groups:
                v = base[g] * (1 + 0.6 * decay * np.sin(i / 7.0)) + 0.01 * scale * rng.standard_normal(3)
                row.extend(v)
                tot += v
            row.extend(tot)
            f_out.write(f"{i} " + " ".join(f"{x:.8e}" for x in row) + "\n")
            res = res0 * np.exp(-i / (n / 4)) * 1e-0 + 1e-5 * (1 + 0.3 * rng.random(len(RESIDUALS)))
            f_tr.write(f"{i:6d}  " + "  ".join(f"{r:.4e}" for r in res) + f"  0:00:{int(_dt()):02d}  {n - i}\n")
            if i % 5 == 0:
                f_out.flush()
                f_tr.flush()
            time.sleep(_dt())
    groups_y = {g: {"yplus_avg": float(rng.uniform(20, 60)), "yplus_max": float(rng.uniform(90, 200))}
                for g in groups + ["total"]}
    (wd / "yplus.json").write_text(json.dumps({"dry_run": True, "groups": groups_y}, indent=1), encoding="utf-8")


def stage_post(run: Run, scenes=None, cameras=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from .post import load_cameras

    cfg = run.config()
    cams = load_cameras(cfg.cameras_path(), cameras or cfg.post.get("cameras", "all"))
    wanted = scenes or list(cfg.post.get("scenes", {}))
    out = run.path("post", "x").parent
    for sc in wanted:
        (out / sc).mkdir(parents=True, exist_ok=True)
        for c in cams:
            fig = plt.figure(figsize=(4.8, 2.7), dpi=100)
            fig.patch.set_facecolor("white")
            fig.text(0.5, 0.58, sc, ha="center", va="center", fontsize=13)
            fig.text(0.5, 0.40, f"{c['name']} · dry-run", ha="center", va="center", fontsize=10, color="0.4")
            fig.savefig(out / sc / f"{c['name']}.png")
            plt.close(fig)
        time.sleep(_dt())
    q = out / "mesh_quality"
    q.mkdir(exist_ok=True)
    (q / "histogram.json").write_text(json.dumps({"dry_run": True}), encoding="utf-8")
    log.info("dry-run: %d placeholder images", len(wanted) * len(cams))


FUNCS = {"geometry": stage_geometry, "mesh": stage_mesh, "solve": stage_solve, "post": stage_post}
