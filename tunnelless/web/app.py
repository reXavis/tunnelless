"""Web GUI: core (App), HTTP routes (FastAPI) and NiceGUI pages (ui.py, pure Python).

The GUI never launches Ansys: it reads and writes files in runs/ (run.json, cancel.request)
and the worker (worker.py) does the work. So the GUI can be opened, closed or restarted
without affecting a running simulation.

The pages (ui.py) call App directly. Own HTTP routes: only those the browser requests by
URL (viewer STL, images, zip download, language/theme preferences), all behind the login
except /prefs. Publishing on the internet: docs/deployment.md.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import zipfile
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import quote
from typing import Any

import yaml
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse

from ..config import CONFIG_DIR, Config, deep_update, load_yaml
from ..monitor import iteration, monitor, tail
from ..post import check_camera_names
from ..run import STAGES, Run, is_active, list_runs, load_run, now
from ..validate import analyze, assignment_json, sha256_file, write_cache
from ..worker import CANCEL, heartbeat_alive

log = logging.getLogger("tunnelless.web")
UPLOADS = "_uploads"
ASSETS = Path(__file__).with_name("assets")
# served without login (the login page shows the logo): logo.svg / logo-dark.svg are the GUI
# ones (wine red for the light / dark theme), logo-white/-black the plain versions (README)
ASSET_FILES = ("logo.svg", "logo-dark.svg", "logo.png", "logo-white.svg", "logo-black.svg")


def logo_file(theme: str = "light") -> Path | None:
    """GUI logo for the theme: assets/logo-dark.svg on the dark theme (brighter wine red, keeps
    contrast on the dark background), otherwise logo.svg or logo.png. None if there is none
    (see assets/README.md)."""
    names = (["logo-dark.svg"] if theme == "dark" else []) + ["logo.svg", "logo.png"]
    return next((ASSETS / n for n in names if (ASSETS / n).exists()), None)
GUI_STATE = "_gui.json"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")

# Fields of the "Case" step -> case.yaml paths. (key, label, path, options|None)
# The labels are English and the GUI translates them (i18n.py).
CASE_FIELDS: dict[str, list[tuple[str, str, str, list | None]]] = {
    "solver": [
        ("U", "U inlet and ground (m/s)", "flow.velocity", None),
        ("iterations", "Iterations", "solver.iterations", None),
        ("average_last", "Average of last (it)", "results.average_last", None),
        ("autosave", "Autosave every (it, 0 = off)", "solver.autosave_every", None),
        ("processes", "Processes", "solver.processes", None),
        ("precision", "Precision", "solver.precision", ["single", "double"]),
        ("omega_wall", "Wall ω (SST)", "solver.turbulence.wall_omega_treatment", ["tabulated", "correlation"]),
    ],
    "mesh": [
        ("smin", "Surface min. (mm)", "mesh.surface.min", None),
        ("smax", "Surface max. (mm)", "mesh.surface.max", None),
        ("boi_near", "Near BOI (mm)", "boi.near.size", None),
        ("boi_wake", "Wake BOI (mm)", "boi.wake.size", None),
        ("layers", "Prism layers", "mesh.boundary_layer.layers", None),
        ("h1", "First height (mm)", "mesh.boundary_layer.first_height", None),
        ("tr", "Transition ratio", "mesh.boundary_layer.transition_ratio", None),
        ("fill", "Volume", "mesh.volume.fill", ["poly-hexcore", "poly"]),
    ],
}
FIELD_PATH = {k: p for fs in CASE_FIELDS.values() for k, _, p, _ in fs}


def _get(d: dict, dotted: str, default=...):
    """d["a"]["b"] for "a.b". With a default, a missing key (e.g. a local case.yaml older
    than a new field) returns default instead of KeyError."""
    for part in dotted.split("."):
        if not isinstance(d, dict) or part not in d:
            if default is ...:
                raise KeyError(dotted)
            return default
        d = d[part]
    return d


def _set(d: dict, dotted: str, value) -> None:
    parts = dotted.split(".")
    for part in parts[:-1]:
        d = d.setdefault(part, {})
    d[parts[-1]] = value


def overrides_to_case(fields: dict[str, Any], base_case: dict) -> dict:
    """{GUI field: value} -> partial case.yaml dictionary (only what differs)."""
    out: dict = {}
    for k, v in (fields or {}).items():
        path = FIELD_PATH.get(k)
        if path is None:
            raise HTTPException(400, f"unknown field: {k}")
        cur = _get(base_case, path, None)
        if isinstance(cur, bool):
            v = bool(v)
        elif isinstance(cur, int) and not isinstance(cur, bool):
            v = int(float(v))
        elif isinstance(cur, float):
            v = float(v)
        if v != cur:
            _set(out, path, v)
    return out


class App:
    def __init__(self, runs_dir: str | Path = "runs", config_dir: str | Path | None = None):
        self.runs_dir = Path(runs_dir).resolve()
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.config_dir = Path(config_dir).resolve() if config_dir else CONFIG_DIR
        self._lock = threading.Lock()
        self._holds: dict[str, set[int]] = {}   # sha of the uploaded STEP -> "New run" pages using it

    # ------------------------------------------------------------------ config
    def templates(self) -> dict[str, dict]:
        """Case templates: case.yaml (base) + config/templates/*.yaml (differences over the base)."""
        base = load_yaml(self.config_dir / "case.yaml")
        out = {"base": base}
        for f in sorted((self.config_dir / "templates").glob("*.yaml")):
            out[f.stem] = deep_update(base, load_yaml(f))
        return out

    def config(self) -> Config:
        return Config.load(self.config_dir)

    def settings(self) -> dict[str, str]:
        return {n: (self.config_dir / f"{n}.yaml").read_text(encoding="utf-8") for n in ("case", "naming", "post")}

    def save_settings(self, name: str, text: str, user: str | None = None) -> str:
        """Validates and saves a config YAML (leaves a .bak), and pushes it to the repo (commit +
        push) so the next git pull does not clash. ValueError if invalid. Returns the git status."""
        if name not in ("case", "naming", "post"):
            raise ValueError(f"unknown file: {name}")
        try:
            data = yaml.safe_load(text)
            if not isinstance(data, dict):
                raise ValueError("the root must be a dictionary")
            if name == "case":
                for path in FIELD_PATH.values():
                    _get(data, path)
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"invalid YAML: {e}") from e
        p = self.config_dir / f"{name}.yaml"
        # tools.* are executables the worker launches (SpaceClaim, Ansys root): editable from
        # the web they would let any GUI user run any program on the PC. Only on the PC.
        if name == "case" and data.get("tools") != (load_yaml(p).get("tools")):
            raise ValueError("the tools section can only be changed on the PC (case.yaml), not from the GUI")
        if p.read_text(encoding="utf-8") == text:
            return "no changes"
        shutil.copyfile(p, p.with_suffix(".yaml.bak"))
        p.write_text(text, encoding="utf-8")
        return git_commit_push(p, f"Settings: {p.name} from the GUI" + (f" ({user})" if user else ""))

    def gui_config(self) -> dict:
        """What the GUI needs from the config: templates, fields, scenes, cameras, projects."""
        cfg = self.config()
        tpls = self.templates()
        fields = {sec: [{"key": k, "label": lab, "options": opts,
                         "values": {t: _get(c, path, None) for t, c in tpls.items()}}
                        for k, lab, path, opts in fs] for sec, fs in CASE_FIELDS.items()}
        cams = json.loads(cfg.cameras_path().read_text(encoding="utf-8"))
        projects = sorted(p.name for p in self.runs_dir.iterdir() if p.is_dir() and not p.name.startswith("_"))
        case = cfg.case
        return {"templates": list(tpls), "fields": fields, "scenes": list(cfg.post.get("scenes", {})),
                "cameras_file": cfg.cameras_path().name, "cameras": cams, "projects": projects,
                "groups": list(cfg.naming.get("force_groups", {})),
                "domain": case["domain"], "boi": {k: case["boi"][k] for k in ("near", "wake")},
                "flow": case["flow"], "wheelbase": case["results"]["wheelbase"],
                "y_sym": float(case["geometry"].get("symmetry_plane_y", 0.0))}

    def gui_state(self) -> dict:
        p = self.runs_dir / GUI_STATE
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    def save_gui_state(self, st: dict) -> None:
        (self.runs_dir / GUI_STATE).write_text(json.dumps(st, indent=1), encoding="utf-8")

    def run_by_key(self, project: str, rid: str) -> Run:
        folder = (self.runs_dir / project / rid).resolve()
        if self.runs_dir not in folder.parents or not folder.is_dir():
            raise HTTPException(404, "run not found")
        run = load_run(folder)
        if run is None:
            raise HTTPException(404, "run not found")
        return run

    def key(self, run: Run) -> str:
        return run.folder.relative_to(self.runs_dir).as_posix()

    # ------------------------------------------------------------------ summaries
    def summary(self, run: Run, hidden: set[str] | None = None) -> dict:
        if hidden is None:
            hidden = set(self.gui_state().get("hidden") or [])
        m = run.meta
        s = (m.get("results") or {}).get("summary") or {}
        st = m.get("status") or ""
        it = iteration(run.folder) if st.startswith("running:solve") else None
        return {"key": self.key(run), "project": m.get("project"), "id": m.get("id"),
                "name": m.get("name") or m.get("id"), "step": m.get("step"), "note": m.get("note"),
                "status": st, "created": m.get("created"), "queued": m.get("queued"),
                "iteration": it, "iterations": (m.get("case") or {}).get("iterations"),
                "CL": s.get("CL"), "CD": s.get("CD"), "LD": s.get("efficiency_L_D"),
                "balance": s.get("front_balance"),
                "dry_run": m.get("dry_run", False), "hidden": self.key(run) in hidden}

    def state(self, max_age: float = 1.0) -> dict:
        """Global state (worker + runs summary). Cached max_age s: every open tab asks for it
        every few seconds, so the disk is read once even with several tabs."""
        import time
        c = getattr(self, "_state_cache", None)
        if c and time.monotonic() - c[0] < max_age:
            return c[1]
        st = self._state()
        self._state_cache = (time.monotonic(), st)
        return st

    def invalidate(self) -> None:
        self._state_cache = None

    def _state(self) -> dict:
        runs = list_runs(self.runs_dir)
        hb = heartbeat_alive(self.runs_dir)
        gs = self.gui_state()
        hidden = set(gs.get("hidden") or [])
        return {"worker": hb, "reference": gs.get("reference"),
                "runs": [self.summary(r, hidden) for r in runs], "now": now()}

    # ------------------------------------------------------------------ STEP
    def upload_dir(self, sha: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise HTTPException(400, "invalid hash")
        return self.runs_dir / UPLOADS / sha

    def analyze_step(self, path: Path) -> dict:
        sha = sha256_file(path)
        d = self.upload_dir(sha)
        rep_path = d / "report.json"
        if not rep_path.exists():
            d.mkdir(parents=True, exist_ok=True)
            dest = d / path.name
            if path.resolve() != dest.resolve():
                shutil.copyfile(path, dest)
            cfg = self.config()
            report, blob = analyze(dest, cfg.case, cfg.naming)
            write_cache(d, report, blob)
        return json.loads(rep_path.read_text(encoding="utf-8"))

    # Uploads (runs/_uploads/<sha>) only exist while a "New run" page uses them: they are
    # deleted when it closes (the run, if launched, already has its STEP copy in input/).
    def hold_upload(self, sha: str, owner: int) -> None:
        """owner starts using upload sha and releases the one it had before."""
        self.release_uploads(owner, keep=sha)
        with self._lock:
            self._holds.setdefault(sha, set()).add(owner)

    def release_uploads(self, owner: int, keep: str | None = None) -> None:
        with self._lock:
            free = []
            for sha, owners in list(self._holds.items()):
                if sha != keep and owner in owners:
                    owners.discard(owner)
                    if not owners:
                        del self._holds[sha]
                        free.append(sha)
        for sha in free:
            shutil.rmtree(self.upload_dir(sha), ignore_errors=True)
            log.info("Upload %s deleted", sha[:12])

    def clean_uploads(self) -> None:
        """When the GUI starts there are no open pages: remove every upload."""
        shutil.rmtree(self.runs_dir / UPLOADS, ignore_errors=True)

    def step_file(self, sha: str) -> Path:
        d = self.upload_dir(sha)
        rep = json.loads((d / "report.json").read_text(encoding="utf-8"))
        return d / rep["step"]

    # ------------------------------------------------------------------ create run
    def create_run(self, req: dict) -> dict:
        name = str(req.get("name", "")).strip()
        project = str(req.get("project", "")).strip() or "default"
        if not NAME_RE.match(name) or not NAME_RE.match(project):
            raise HTTPException(400, "invalid name or project (letters, digits, _ . -)")
        sha = req.get("sha", "")
        d = self.upload_dir(sha)
        if not (d / "report.json").exists():
            raise HTTPException(400, "STEP not validated")
        report = json.loads((d / "report.json").read_text(encoding="utf-8"))
        if report["blocked"]:
            raise HTTPException(400, "the geometry has naming errors: fix them in SolidWorks")

        tpls = self.templates()
        tpl = req.get("template") or "base"
        if tpl not in tpls:
            raise HTTPException(400, f"unknown template: {tpl}")
        tpl_over = {} if tpl == "base" else load_yaml(self.config_dir / "templates" / f"{tpl}.yaml")
        over = overrides_to_case(req.get("fields") or {}, tpls[tpl])
        cfg = Config.load(self.config_dir, case_overrides=deep_update(tpl_over, over))

        post = copy.deepcopy(cfg.post)
        scenes = req.get("scenes")
        if scenes is not None:
            unknown = [s for s in scenes if s not in post.get("scenes", {})]
            if unknown or not scenes:
                raise HTTPException(400, f"invalid scenes: {unknown or 'none'}")
            post["scenes"] = {k: v for k, v in post["scenes"].items() if k in scenes}
        cams_custom = req.get("cameras_custom")
        cams_on = req.get("cameras")
        cfg = Config(cfg.case, cfg.naming, post, cfg.config_dir)
        all_cams = cams_custom["cameras"] if cams_custom else json.loads(cfg.cameras_path().read_text("utf-8"))["cameras"]
        try:
            check_camera_names(all_cams)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        names = [c["name"] for c in all_cams]
        if cams_on is not None:
            bad = [c for c in cams_on if c not in names]
            if bad or not cams_on:
                raise HTTPException(400, f"invalid cameras: {bad or 'none'}")
            post["cameras"] = list(cams_on)

        rid = f"{dt.datetime.now():%Y%m%d_%H%M%S}_{name}"
        geo = report["derived"]
        extra = {
            # "pending" until every file of the run is written: an idle worker polls every 3 s
            # and would start a "queued" run before the cameras/post.yaml/assignment exist
            "name": name, "status": "pending", "step_sha256": sha,
            "case": {"velocity": cfg.case["flow"]["velocity"], "density": cfg.case["flow"]["density"],
                     "iterations": cfg.case["solver"]["iterations"]},
            "geometry": {"L_mm": geo["L_mm"], "A_ref_m2": geo.get("A_ref_m2")},
            "gui": {"template": tpl, "fields": req.get("fields") or {}, "overrides": over,
                    "scenes": list(post.get("scenes", {})), "cameras": post.get("cameras", "all"),
                    "cameras_custom": bool(cams_custom), "compare_to": req.get("compare_to"),
                    "stages": STAGES},
        }
        with self._lock:
            run = Run.create(self.runs_dir, project, self.step_file(sha), cfg, run_id=rid,
                             note=str(req.get("note", "")), extra=extra)
        if cams_custom:
            cam_dir = run.folder / "config" / "cameras"
            cam_dir.mkdir(parents=True, exist_ok=True)
            for f in cam_dir.glob("*.json"):
                f.unlink()
            data = {"source": report["step"], "units": "m", **{k: v for k, v in cams_custom.items() if k != "units"}}
            (cam_dir / "run.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
            p = load_yaml(run.folder / "config" / "post.yaml")
            p["cameras_file"] = "cameras/run.json"
            (run.folder / "config" / "post.yaml").write_text(yaml.safe_dump(p, allow_unicode=True, sort_keys=False),
                                                              encoding="utf-8")
        (run.folder / "input" / "assignment.json").write_text(
            json.dumps(assignment_json(report), indent=1, ensure_ascii=False), encoding="utf-8")
        run.meta.update(status="queued", queued=now())
        run.save()
        self.invalidate()
        return self.summary(run)

    # ------------------------------------------------------------------ detail
    def detail(self, run: Run) -> dict:
        m = run.meta
        out = {"summary": self.summary(run), "meta": {k: m.get(k) for k in
               ("stages", "gui", "case", "geometry", "user", "started", "ended", "error", "removed", "synthetic")},
               "results": m.get("results") or None}
        out["monitor"] = monitor(run.folder, m)
        log_txt = tail(run.folder / "log.txt") or tail(run.folder / "worker_stdout.log")
        out["log"] = log_txt
        post = run.folder / "post"
        imgs: dict[str, list[str]] = {}
        if post.is_dir():
            for sc in sorted(p for p in post.iterdir() if p.is_dir()):
                files = sorted(f.stem for f in sc.glob("*.png"))
                if files:
                    imgs[sc.name] = files
        out["images"] = imgs
        out["stages_order"] = STAGES
        return out

    def cancel(self, run: Run) -> None:
        st = run.meta.get("status", "")
        if st == "queued":
            # also the file: if the worker takes the run at this same moment, its run.json
            # write can overwrite "cancelled"; it checks cancel.request before and during the run
            (run.folder / CANCEL).write_text(now(), encoding="utf-8")
            run.meta["status"] = "cancelled"
            run.meta["ended"] = now()
            run.save()
        elif st.startswith("running"):
            (run.folder / CANCEL).write_text(now(), encoding="utf-8")
        else:
            raise HTTPException(400, "the run is neither queued nor running")
        self.invalidate()

    def requeue(self, run: Run) -> None:
        if is_active(run.meta.get("status")) or run.meta.get("synthetic"):
            raise HTTPException(400, "cannot requeue")
        (run.folder / CANCEL).unlink(missing_ok=True)  # a cancel of a previous attempt
        run.meta.update(status="queued", queued=now())
        run.save()
        self.invalidate()

    def set_hidden(self, run: Run, hidden: bool) -> None:
        """Hides (or shows again) a run in the GUI. Only noted in runs/_gui.json: the run
        folder is not touched."""
        if hidden and is_active(run.meta.get("status")):
            raise HTTPException(400, "cannot delete a queued or running run")
        st, k = self.gui_state(), self.key(run)
        hs = [h for h in st.get("hidden") or [] if h != k] + ([k] if hidden else [])
        st["hidden"] = hs
        if hidden and st.get("reference") == k:
            st.pop("reference")
        self.save_gui_state(st)
        self.invalidate()

    def set_reference(self, run: Run) -> str:
        st = self.gui_state()
        st["reference"] = self.key(run)
        self.save_gui_state(st)
        self.invalidate()
        return st["reference"]

    def download_files(self, run: Run, results: bool, case: bool) -> list[Path]:
        """Download files. results: results/, post/, config/, run.json, log.txt.
        case: solve/solution.cas.h5 and .dat.h5 (the mesh is inside the .cas)."""
        files: list[Path] = []
        if results:
            for sub in DL_RESULTS_DIRS:
                d = run.folder / sub
                if d.is_dir():
                    files += sorted(p for p in d.rglob("*") if p.is_file())
            files += [run.folder / n for n in DL_RESULTS_FILES if (run.folder / n).is_file()]
        if case:
            files += [run.folder / n for n in DL_CASE_FILES if (run.folder / n).is_file()]
        return files

    def clone_info(self, run: Run) -> dict:
        m = run.meta
        step = run.folder / "input" / (m.get("step") or "")
        if not m.get("step") or not step.exists():
            raise HTTPException(400, "the run does not keep its STEP")
        report = self.analyze_step(step)
        gui = m.get("gui") or {}
        custom = None
        if gui.get("cameras_custom"):
            p = run.folder / "config" / "cameras" / "run.json"
            custom = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
        return {"report": report, "template": gui.get("template", "base"), "fields": gui.get("fields", {}),
                "scenes": gui.get("scenes"), "cameras": gui.get("cameras"), "cameras_custom": custom,
                "note": m.get("note", ""), "project": m.get("project"), "name": m.get("name") or m.get("id"),
                "compare_to": gui.get("compare_to")}


def _git(root: Path, *args: str, timeout: float = 30) -> subprocess.CompletedProcess:
    # no prompts: if credentials are missing, fail instead of waiting
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=timeout, env=env,
                          check=False)


def git_commit_push(path: Path, message: str) -> str:
    """Commit of a config file on the current branch and push. Never raises: returns the status.
    If there is no git repo or the push fails, the file is saved anyway."""
    try:
        r = _git(path.parent, "rev-parse", "--show-toplevel")
        if r.returncode:
            return "saved (no git repo)"
        root = Path(r.stdout.strip())
        rel = path.resolve().relative_to(root.resolve()).as_posix()
        ident = [] if _git(root, "config", "user.email").stdout.strip() else \
            ["-c", "user.name=Tunnelless", "-c", "user.email=tunnelless@localhost"]
        r = _git(root, *ident, "commit", "-m", message, "--", rel)
        if r.returncode:
            log.warning("git commit of %s failed: %s", rel, (r.stderr or r.stdout).strip())
            return "saved; git commit failed (see logs)"
        r = _git(root, "push", timeout=90)
        if r.returncode:
            log.warning("git push failed: %s", r.stderr.strip())
            return "saved and committed locally; git push failed (see logs)"
        return "saved and pushed to the repo"
    except Exception as e:  # noqa: BLE001
        log.warning("git of %s: %s", path, e)
        return "saved; git not available"


def create_app(runs_dir: str | Path = "runs", config_dir: str | Path | None = None, auth: bool = True,
               https_only: bool = False) -> FastAPI:
    """auth=True: login required (users in <config>/users.json, session key in
    <config>/secret.key, both outside git). auth=False only for tests or local use."""
    core = App(runs_dir, config_dir)
    api = FastAPI(title="Tunnelless", docs_url=None, redoc_url=None)
    api.state.core = core

    @api.get("/assets/{name}")
    def asset(name: str):
        if name not in ASSET_FILES or not (ASSETS / name).exists():  # only the logos
            raise HTTPException(404)
        return FileResponse(ASSETS / name, headers={"Cache-Control": "public, max-age=3600"})

    @api.get("/prefs")
    def set_prefs(next: str = "/runs", lang: str = "", theme: str = ""):
        """Language and theme of the GUI, in cookies of this browser (1 year)."""
        from .auth import _safe_next
        from .i18n import COOKIE_LANG, COOKIE_THEME, LANGS, THEMES

        resp = RedirectResponse(_safe_next(next), status_code=303)
        for name, val, valid in ((COOKIE_LANG, lang, LANGS), (COOKIE_THEME, theme, THEMES)):
            if val in valid:
                resp.set_cookie(name, val, max_age=365 * 86400, samesite="lax", httponly=True)
        return resp

    if auth:
        from .auth import Users, install, load_secret

        install(api, Users(core.config_dir / "users.json"), load_secret(core.config_dir / "secret.key"), https_only)

    @api.get("/api/step/{sha}/{kind}/{index}.stl")
    def part_stl(sha: str, kind: str, index: int):
        """Binary STL of a solid (kind = parts | half). Cached on disk and in the browser."""
        from .meshes import part_stl as make

        d = core.upload_dir(sha)
        if kind not in ("parts", "half") or not (d / "mesh.bin").exists():
            raise HTTPException(404)
        y_sym = float(core.config().case["geometry"].get("symmetry_plane_y", 0.0))
        return FileResponse(make(d, index, kind == "half", y_sym), media_type="model/stl",
                            headers={"Cache-Control": "public, max-age=31536000, immutable"})

    @api.get("/api/runs/{project}/{rid}/file/{path:path}")
    def run_file(project: str, rid: str, path: str):
        run = core.run_by_key(project, rid)
        p = (run.folder / path).resolve()
        if run.folder not in p.parents or not p.is_file() or p.suffix.lower() not in (".png", ".csv", ".json", ".txt"):
            raise HTTPException(404)
        return FileResponse(p)

    @api.get("/api/runs/{project}/{rid}/download")
    def run_download(project: str, rid: str, results: bool = True, case: bool = False):
        run = core.run_by_key(project, rid)
        files = core.download_files(run, results, case)
        if not files:
            raise HTTPException(404, "no files to download")
        tag = "_".join(t for t, on in (("results", results), ("case", case)) if on)
        name = f"{run.folder.name}_{tag}"
        return StreamingResponse(stream_zip(run.folder, files, run.folder.name), media_type="application/zip",
                                 headers={"Content-Disposition": "attachment; filename=\"%s.zip\"; filename*=UTF-8''%s.zip"
                                          % (re.sub(r"[^\w.-]", "_", name, flags=re.ASCII), quote(name))})

    return api


DL_RESULTS_DIRS = ("results", "post", "config")
DL_RESULTS_FILES = ("run.json", "log.txt")
DL_CASE_FILES = ("solve/solution.cas.h5", "solve/solution.dat.h5")


class _Sink:
    """Non-seekable sink for zipfile: accumulates what is written and is emptied in chunks."""

    def __init__(self):
        self.buf = bytearray()
        self.pos = 0

    def write(self, b) -> int:
        self.buf += b
        self.pos += len(b)
        return len(b)

    def tell(self) -> int:
        return self.pos

    def flush(self):
        pass

    def take(self) -> bytes:
        out = bytes(self.buf)
        self.buf.clear()
        return out


def stream_zip(root: Path, files: list[Path], prefix: str, chunk: int = 1 << 20) -> Iterator[bytes]:
    """Uncompressed zip (the .h5 and PNG files are already compressed) generated on the fly:
    nothing is written to disk and the first byte leaves at once even if the .dat weighs GB."""
    sink = _Sink()
    with zipfile.ZipFile(sink, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
        for p in files:
            info = zipfile.ZipInfo.from_file(p, f"{prefix}/{p.relative_to(root).as_posix()}")
            info.compress_type = zipfile.ZIP_STORED
            with open(p, "rb") as src, zf.open(info, "w", force_zip64=True) as dst:
                while b := src.read(chunk):
                    dst.write(b)
                    yield sink.take()
            yield sink.take()
    yield sink.take()


LOOPBACK = ("127.0.0.1", "localhost", "::1")


def serve(runs_dir: str | Path = "runs", config_dir: str | Path | None = None, host: str = "127.0.0.1",
          port: int = 8080, auth: bool = True, https_only: bool = True) -> None:
    """To publish it on the internet: host 127.0.0.1 and Caddy in front (HTTPS). https_only =
    Secure cookie (browsers also accept it on http://localhost)."""
    import uvicorn

    from .auth import Users
    from .ui import mount

    if not auth and host not in LOOPBACK:
        raise SystemExit("--no-auth is only allowed with --host 127.0.0.1")
    api = create_app(runs_dir, config_dir, auth=auth, https_only=https_only)
    if auth and not Users(api.state.core.config_dir / "users.json").names():
        raise SystemExit("There are no users. Create one with:  tunnelless user add <name>")
    api.state.core.clean_uploads()
    mount(api)
    shown = "localhost" if host in LOOPBACK or host == "0.0.0.0" else host
    print(f"GUI at http://{shown}:{port}  (listening on {host}; login {'yes' if auth else 'no'}; "
          f"runs: {Path(runs_dir).resolve()})")
    # X-Forwarded-For is only accepted from the local proxy (Caddy): so the IP lock sees the real
    # IP and nobody can fake it by connecting directly.
    uvicorn.run(api, host=host, port=port, log_level="warning", proxy_headers=True,
                forwarded_allow_ips="127.0.0.1", server_header=False)
