"""Run folder, run.json (state) and stage execution.

No database: every run is a folder runs/<project>/<run_id>/ with
  input/      input STEP (copy) and assignment.json (GUI)
  config/     copy of the YAML files used (reproducible)
  geometry/   geometry_plan.json, geometry.scdocx + geometry.pmdb (meshed), SpaceClaim logs
  mesh/       mesh.msh.h5
  solve/      solution.cas.h5/.dat.h5, forces.out, transcript.trn, yplus.json
  results/    results.json, forces_by_group.csv, monitors.png
  post/       <scene>/<camera>.png, mesh_quality/
  log.txt     log of every stage (worker_stdout.log: subprocess output)
  run.json    state, dates, input and results summary

States (run.json "status"): queued (picked up by the worker), pending (created by
the CLI), running:<stage>, done:<stage>, done, failed:<stage>, cancelled.
"""
from __future__ import annotations

import datetime as dt
import getpass
import json
import logging
import os
import shutil
import time
import traceback
from pathlib import Path

from .config import Config

STAGES = ["plan", "geometry", "mesh", "solve", "results", "post"]
log = logging.getLogger("tunnelless.run")


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


# On Windows, os.replace fails (PermissionError) while another process has the target
# open, and a reader can hit that same instant. The GUI, the worker and the stages
# subprocess read and write run.json / _worker.json every few seconds, so both
# operations are retried for a few seconds instead of crashing the process.
def replace_retry(src: Path, dst: Path, timeout_s: float = 5.0) -> None:
    t0 = time.monotonic()
    while True:
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if time.monotonic() - t0 > timeout_s:
                raise
            time.sleep(0.05)


def read_json_retry(path: Path, timeout_s: float = 5.0) -> dict:
    t0 = time.monotonic()
    while True:
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except (PermissionError, json.JSONDecodeError):
            if time.monotonic() - t0 > timeout_s:
                raise
            time.sleep(0.05)


class Run:
    def __init__(self, folder: str | Path):
        # absolute: Fluent is launched with cwd in mesh/ or solve/ and does not resolve relative paths
        self.folder = Path(folder).resolve()
        self.meta_path = self.folder / "run.json"
        self.meta = read_json_retry(self.meta_path) if self.meta_path.exists() else {}

    # ------------------------------------------------------------------ creation
    @classmethod
    def create(cls, runs_dir: str | Path, project: str, step: str | Path, config: Config,
               run_id: str | None = None, note: str = "", extra: dict | None = None) -> "Run":
        step = Path(step)
        rid = run_id or f"{dt.datetime.now():%Y%m%d_%H%M%S}_{step.stem}"
        folder = Path(runs_dir) / project / rid
        if folder.exists():
            raise FileExistsError(f"run already exists: {folder}")
        (folder / "input").mkdir(parents=True)
        shutil.copyfile(step, folder / "input" / step.name)
        config.dump(folder / "config")
        run = cls(folder)
        run.meta = {
            "id": rid,
            "project": project,
            "created": now(),
            "user": getpass.getuser(),
            "note": note,
            "step": step.name,
            "status": "pending",
            "stages": {s: {"status": "pending"} for s in STAGES},
            "results": {},
            # used by the GUI monitor (coefficients) and the run list (iterations)
            "case": {"velocity": config.case["flow"]["velocity"], "density": config.case["flow"]["density"],
                     "iterations": config.case["solver"]["iterations"]},
        }
        run.meta.update(extra or {})
        run.save()
        return run

    # ------------------------------------------------------------------ state
    def save(self):
        tmp = self.meta_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.meta, indent=1, ensure_ascii=False), encoding="utf-8")
        replace_retry(tmp, self.meta_path)

    def config(self) -> Config:
        return Config.load(self.folder / "config")

    def path(self, *parts) -> Path:
        p = self.folder.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def step_file(self) -> Path:
        return self.folder / "input" / self.meta["step"]

    def plan(self) -> dict:
        return json.loads((self.folder / "geometry" / "geometry_plan.json").read_text(encoding="utf-8"))

    def attach_log(self):
        fh = logging.FileHandler(self.folder / "log.txt", encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logging.getLogger("tunnelless").addHandler(fh)
        return fh

    def stage(self, name: str):
        """Context manager that marks the stage as running/done/failed in run.json."""
        run = self

        class _Ctx:
            def __enter__(self):
                st = run.meta["stages"].setdefault(name, {})
                st.update(status="running", started=now())
                st.pop("error", None)
                run.meta["status"] = f"running:{name}"
                run.save()
                log.info("=== stage %s ===", name)

            def __exit__(self, et, ev, tb):
                st = run.meta["stages"][name]
                st["ended"] = now()
                if et is None:
                    st["status"] = "done"
                    run.meta["status"] = "done" if name == STAGES[-1] else f"done:{name}"
                else:
                    st["status"] = "failed"
                    st["error"] = str(ev)
                    run.meta["status"] = f"failed:{name}"
                    log.error("stage %s failed: %s\n%s", name, ev, "".join(traceback.format_tb(tb)))
                run.save()
                return False

        return _Ctx()


def is_active(status: str | None) -> bool:
    return bool(status) and (status == "queued" or status.startswith("running"))


def load_run(folder: str | Path) -> Run | None:
    """Run of a folder, or None if it is not one. A folder with results/ but no run.json
    (e.g. results copied from another PC) is loaded as finished ("synthetic")."""
    folder = Path(folder)
    run = Run(folder)
    if run.meta:
        return run
    res = folder / "results" / "results.json"
    if not res.exists():
        return None
    created = None
    try:  # id with format YYYYMMDD_HHMMSS_<name>
        created = dt.datetime.strptime(folder.name[:15], "%Y%m%d_%H%M%S").isoformat()
    except ValueError:
        pass
    run.meta = {"id": folder.name, "project": folder.parent.name, "status": "done",
                "created": created, "note": "", "step": None, "stages": {},
                "results": json.loads(res.read_text(encoding="utf-8")), "synthetic": True}
    return run


def list_runs(runs_dir: str | Path) -> list[Run]:
    """Every run (runs/<project>/<run>/)."""
    runs = (load_run(p) for p in sorted(Path(runs_dir).glob("*/*")) if p.is_dir())
    return [r for r in runs if r is not None]


def build_index(runs_dir: str | Path, out_csv: str | Path | None = None) -> Path:
    """Gathers every run.json into a results.csv (one row per run)."""
    import csv

    runs_dir = Path(runs_dir)
    rows = []
    group_cols: set[str] = set()
    for meta_path in sorted(runs_dir.glob("*/*/run.json")):
        m = json.loads(meta_path.read_text(encoding="utf-8"))
        row = {k: m.get(k) for k in ("project", "id", "name", "created", "user", "step", "status", "note")}
        res = m.get("results", {})
        for k, v in (res.get("summary") or {}).items():
            row[k] = v
        for g, r in (res.get("groups") or {}).items():
            for k in ("CL", "CD", "yplus_avg"):
                if r.get(k) is not None:
                    col = f"{g}_{k}"
                    row[col] = r[k]
                    group_cols.add(col)
        rows.append(row)
    out = Path(out_csv) if out_csv else runs_dir / "results.csv"
    base = ["project", "id", "name", "created", "user", "step", "status", "note", "CL", "CD", "front_balance",
            "efficiency_L_D", "lift_N", "drag_N", "my_Nm", "CLA_m2", "CDA_m2", "yplus_avg", "yplus_max"]
    cols = base + sorted(group_cols)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return out
