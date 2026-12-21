"""MVP: validator, monitor, GUI core and worker in dry-run (no Ansys).

Uses a synthetic STEP (tests/make_step.py) with the team naming convention."""
from pathlib import Path

import pytest

pytest.importorskip("OCP")

from tunnelless.config import Config
from tunnelless.monitor import read_residuals
from tunnelless.run import Run
from tunnelless.validate import analyze
from make_step import write_step


@pytest.fixture(scope="module")
def steps(tmp_path_factory):
    d = tmp_path_factory.mktemp("step")
    return write_step(d / "car.step"), write_step(d / "bad.step", bad_names=True)


def test_validator_ok_and_blocked(steps):
    cfg = Config.load()
    good, bad = steps
    rep, blob = analyze(good, cfg.case, cfg.naming)
    assert not rep["blocked"]
    assert len(rep["parts"]) == 20 and len(rep["mesh"]) == 20 and len(blob) > 0
    by = {(p["component"], p["solid"]): p for p in rep["parts"]}
    assert by[("CH_Pieza1", "Boss-Extrude1")]["status"] == "def"         # default rule -> ch_main
    assert by[("FSW_V1", "S_RAD")]["group"] == "fsw_wheel" and by[("FSW_V1", "S_RAD")]["wall"] == "ground"
    assert rep["derived"]["L_mm"] == pytest.approx(2900.0)
    assert rep["derived"]["wheels"]["fsw"]["R_mm"] == pytest.approx(260.0)

    rep_b, _ = analyze(bad, cfg.case, cfg.naming, with_mesh=False, compute_area=False)
    assert rep_b["blocked"]
    levels = {c["id"]: c["level"] for c in rep_b["checks"]}
    assert levels["assigned"] == "bad" and levels["pairs"] == "bad" and levels["groups"] == "warn"
    chk = rep_b["checks"][0]
    assert chk["tpl"].format(**chk["args"]) == chk["text"]


def test_residuals_parser(tmp_path):
    p = tmp_path / "t.trn"
    p.write_text(
        "garbage\n  iter  continuity  x-velocity  y-velocity  z-velocity           k       omega     time/iter\n"
        "     1  1.0000e+00  3.0215e-03  2.0e-03  1.0e-03  5.0e-02  9.0e-01  0:05:12  499\n"
        "     2  5.0000e-01  2.0215e-03  2.0e-03  1.0e-03  5.0e-02  9.0e-01  0:05:10  498\n"
        "!  2 solution is converged\n", encoding="utf-8")
    r = read_residuals(p)
    assert r["iter"] == [1.0, 2.0] and r["continuity"] == [1.0, 0.5] and "omega" in r


def test_gui_core_and_worker_dry_run(steps, tmp_path, monkeypatch):
    from fastapi import HTTPException
    from fastapi.testclient import TestClient

    from tunnelless.web.app import create_app
    from tunnelless.worker import Worker

    monkeypatch.setenv("TUNNELLESS_DRYRUN_DT", "0")
    runs = tmp_path / "runs"
    api = create_app(runs, auth=False)
    core, c = api.state.core, TestClient(api)
    good, bad = steps
    assert core.analyze_step(bad)["blocked"]
    rep = core.analyze_step(good)
    assert c.get(f"/api/step/{rep['sha256']}/half/0.stl").status_code == 200

    cfg = core.gui_config()
    cams = [x["name"] for x in cfg["cameras"]["cameras"]][:3]
    req = {"sha": rep["sha256"], "name": "test_U20", "project": "T", "note": "dry-run",
           "fields": {"U": 20, "iterations": 120, "autosave": 50}, "scenes": ["E1_cp_oilflow", "E2_yplus"],
           "cameras": cams}
    s = core.create_run(req)
    assert s["status"] == "queued"
    run = Run(runs / s["key"])
    case = run.config().case
    assert case["flow"]["velocity"] == 20.0 and "speed" not in case["walls"]["ground"]
    assert case["solver"]["iterations"] == 120 and case["solver"]["autosave_every"] == 50
    assert list(run.config().post["scenes"]) == ["E1_cp_oilflow", "E2_yplus"]
    assert (run.folder / "input" / "assignment.json").exists()

    # a second queued run that is cancelled before starting
    s2 = core.create_run({**req, "name": "cancelled"})
    key = lambda k: k.split("/", 1)  # noqa: E731
    core.cancel(core.run_by_key(*key(s2["key"])))

    Worker(runs, dry_run=True, poll=0.1).loop(once=True)

    run = Run(runs / s["key"])
    assert run.meta["status"] == "done", run.meta
    assert Run(runs / s2["key"]).meta["status"] == "cancelled"
    d = core.detail(core.run_by_key(*key(s["key"])))
    res = d["results"]["summary"]
    assert res["CL"] < 0 and abs(res["sum_check_lift_N"]) < 1e-6
    assert d["monitor"]["iteration"] == 120 and len(d["monitor"]["residuals"]["iter"]) == 120
    assert sorted(d["images"]) == ["E1_cp_oilflow", "E2_yplus"] and d["images"]["E1_cp_oilflow"] == sorted(cams)
    assert c.get(f"/api/runs/{s['key']}/file/post/E1_cp_oilflow/{cams[0]}.png").status_code == 200
    assert c.get(f"/api/runs/{s['key']}/file/run.json/../../x.png").status_code == 404
    assert (runs / "results.csv").read_text(encoding="utf-8").count(",test_U20,") == 1
    st = core.state(max_age=0)
    assert st["worker"] is not None and {r["status"] for r in st["runs"]} == {"done", "cancelled"}
    clone = core.clone_info(core.run_by_key(*key(s["key"])))
    assert clone["fields"] == req["fields"] and clone["report"]["sha256"] == rep["sha256"]
    with pytest.raises(HTTPException):  # already cancelled: neither queued nor running
        core.cancel(core.run_by_key(*key(s2["key"])))

    # zip download on the fly: results, case or both
    import io
    import zipfile
    big = bytes(range(256)) * (3 * 4096 + 7)                      # > 1 chunk of 1 MB
    (run.folder / "solve").mkdir(exist_ok=True)
    (run.folder / "solve" / "solution.cas.h5").write_bytes(big)
    (run.folder / "solve" / "solution.dat.h5").write_bytes(b"dat")
    rid = run.folder.name

    def names(results, case):
        r = c.get(f"/api/runs/{s['key']}/download?results={results}&case={case}")
        assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
        z = zipfile.ZipFile(io.BytesIO(r.content))
        assert z.testzip() is None
        return z, set(z.namelist())
    _, n = names("true", "false")
    assert f"{rid}/results/results.json" in n and f"{rid}/post/E1_cp_oilflow/{cams[0]}.png" in n
    assert not any(x.endswith(".h5") for x in n)
    z, n = names("false", "true")
    assert n == {f"{rid}/solve/solution.cas.h5", f"{rid}/solve/solution.dat.h5"}
    assert z.read(f"{rid}/solve/solution.cas.h5") == big
    _, n = names("true", "true")
    assert f"{rid}/solve/solution.dat.h5" in n and f"{rid}/run.json" in n
    assert c.get(f"/api/runs/{s2['key']}/download?results=false&case=true").status_code == 404

    # delete from the GUI: only noted in _gui.json, the folder is kept
    r1 = core.run_by_key(*key(s["key"]))
    core.set_reference(r1)
    core.set_hidden(r1, True)
    st = core.state(max_age=0)
    assert {r["key"]: r["hidden"] for r in st["runs"]} == {s["key"]: True, s2["key"]: False}
    assert st["reference"] is None and run.folder.is_dir() and (run.folder / "run.json").exists()
    core.set_hidden(r1, False)
    assert not any(r["hidden"] for r in core.state(max_age=0)["runs"])


def test_create_run_rejects_blocked_and_bad_names(steps, tmp_path):
    from fastapi import HTTPException

    from tunnelless.web.app import App

    core = App(tmp_path / "runs")
    _, bad = steps
    rep = core.analyze_step(bad)
    for name in ("x", "with space"):
        with pytest.raises(HTTPException) as e:
            core.create_run({"sha": rep["sha256"], "name": name, "project": "T"})
        assert e.value.status_code == 400


def test_clip_half_car_and_stl():
    import numpy as np

    from tunnelless.web.meshes import clip_y, stl_bytes

    tri = np.array([[[0, -1, 0], [1, 1, 0], [0, 1, 0]],      # crosses the plane: 1 outside, 2 inside
                    [[0, -1, 0], [1, -1, 0], [0, 1, 0]],     # 2 outside, 1 inside
                    [[0, 1, 0], [1, 1, 0], [0, 2, 0]],       # inside
                    [[0, -1, 0], [1, -1, 0], [0, -2, 0]]], float)
    out = clip_y(tri, 0.0)
    assert out[:, :, 1].min() >= -1e-12
    area = lambda t: 0.5 * np.abs(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])[:, 2]).sum()  # noqa: E731
    assert area(out) == pytest.approx(0.75 + 0.25 + 0.5)
    # the winding (normal +z) is kept
    assert (np.cross(out[:, 1] - out[:, 0], out[:, 2] - out[:, 0])[:, 2] > 0).all()
    assert len(stl_bytes(out)) == 84 + 50 * len(out)


def test_ui_module_imports():
    pytest.importorskip("nicegui")
    from tunnelless.web import ui  # noqa: F401


PROTECTED = "/api/runs/T/x/file/a.png"   # 401 without session, 404 with session


def test_auth_login_protects_everything(tmp_path):
    from fastapi.testclient import TestClient

    from tunnelless.web.app import create_app
    from tunnelless.web.auth import Users, hash_password, verify_password

    h = hash_password("secret1234", 1000)
    assert verify_password("secret1234", h) and not verify_password("other", h)

    import shutil
    cfg = tmp_path / "config"
    shutil.copytree(Path(__file__).resolve().parent.parent / "config", cfg,
                    ignore=shutil.ignore_patterns("users.json", "secret.key"))
    users = Users(cfg / "users.json")
    users.set("ale", "secret1234")
    with pytest.raises(ValueError):
        users.set("x y", "secret1234")
    with pytest.raises(ValueError):
        users.set("xavi", "short")

    c = TestClient(create_app(tmp_path / "runs", cfg))
    assert (cfg / "secret.key").exists()
    # no session: API 401, pages redirect to the login keeping the destination
    assert c.get(PROTECTED).status_code == 401
    assert c.get("/api/step/abc/parts/0.stl").status_code == 401
    r = c.get("/new?clone=E/x", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login?next=%2Fnew%3Fclone%3DE%2Fx"
    assert c.get("/login").status_code == 200
    # language and theme: public cookies, login page translated, no open redirect
    r = c.get("/prefs?lang=fr&theme=light&next=//evil.com", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/runs"
    assert c.cookies.get("tunnelless_lang") == "fr" and c.cookies.get("tunnelless_theme") == "light"
    assert "Mot de passe" in c.get("/login").text
    c.get("/prefs?lang=xx&theme=blue", follow_redirects=False)
    assert c.cookies.get("tunnelless_lang") == "fr"
    c.cookies.delete("tunnelless_lang")
    c.cookies.delete("tunnelless_theme")
    # wrong password and open redirect not allowed
    assert c.post("/login", data={"username": "ale", "password": "bad"}).status_code == 401
    r = c.post("/login", data={"username": "ale", "password": "secret1234", "next": "//evil.com"},
               follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/runs"
    assert c.get(PROTECTED).status_code == 404
    # changing the password invalidates the session
    users.set("ale", "newpass1234")
    assert c.get(PROTECTED).status_code == 401
    c.post("/login", data={"username": "ale", "password": "newpass1234"})
    assert c.get(PROTECTED).status_code == 404
    c.get("/logout")
    assert c.get(PROTECTED).status_code == 401
    # lock after too many failures
    for _ in range(8):
        c.post("/login", data={"username": "ale", "password": "bad"})
    assert c.post("/login", data={"username": "ale", "password": "newpass1234"}).status_code == 429


def test_auth_ip_lockout_and_origin(tmp_path):
    import shutil

    from fastapi.testclient import TestClient
    from starlette.requests import HTTPConnection

    from tunnelless.web.app import create_app
    from tunnelless.web.auth import Users, _same_origin

    cfg = tmp_path / "config"
    shutil.copytree(Path(__file__).resolve().parent.parent / "config", cfg,
                    ignore=shutil.ignore_patterns("users.json", "secret.key"))
    Users(cfg / "users.json").set("ale", "secret1234")
    c = TestClient(create_app(tmp_path / "runs", cfg))
    for i in range(20):  # different users: no per-user lock, but the IP lock
        assert c.post("/login", data={"username": f"u{i}", "password": "x"}).status_code == 401
    assert c.post("/login", data={"username": "ale", "password": "secret1234"}).status_code == 429

    def conn(origin, host):
        h = [(b"host", host.encode())] + ([(b"origin", origin.encode())] if origin else [])
        return HTTPConnection({"type": "websocket", "headers": h, "path": "/"})
    assert _same_origin(conn("https://cfd.duckdns.org", "cfd.duckdns.org"))
    assert _same_origin(conn(None, "cfd.duckdns.org"))
    assert not _same_origin(conn("https://evil.com", "cfd.duckdns.org"))


def test_uploads_deleted_when_page_closes(steps, tmp_path):
    from tunnelless.web.app import App

    core = App(tmp_path / "runs")
    good, bad = steps
    a, b = core.analyze_step(good)["sha256"], core.analyze_step(bad)["sha256"]
    core.hold_upload(a, 1)
    core.hold_upload(a, 2)                 # same geometry in two tabs
    core.hold_upload(b, 1)                 # tab 1 changes STEP: releases a (tab 2 still uses it)
    assert core.upload_dir(a).exists() and core.upload_dir(b).exists()
    core.release_uploads(2)
    assert not core.upload_dir(a).exists()
    core.release_uploads(1)
    assert not core.upload_dir(b).exists()
    core.analyze_step(good)
    core.clean_uploads()
    assert not (core.runs_dir / "_uploads").exists()


def test_settings_commit_and_push(tmp_path):
    import shutil
    import subprocess

    from tunnelless.web.app import App

    def git(cwd, *a):
        return subprocess.run(["git", "-C", str(cwd), *a], check=True, capture_output=True, text=True).stdout

    remote, repo = tmp_path / "remote.git", tmp_path / "repo"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    git(tmp_path, "clone", "-q", str(remote), str(repo))
    shutil.copytree(Path(__file__).resolve().parent.parent / "config", repo / "config",
                    ignore=shutil.ignore_patterns("users.json", "secret.key", "*.bak"))
    shutil.copyfile(Path(__file__).resolve().parent.parent / ".gitignore", repo / ".gitignore")
    ident = ["-c", "user.name=t", "-c", "user.email=t@t"]
    git(repo, "add", ".")
    git(repo, *ident, "commit", "-q", "-m", "init")
    git(repo, "push", "-q", "-u", "origin", "HEAD:main")

    core = App(tmp_path / "runs", repo / "config")
    text = core.settings()["case"].replace("iterations: 500", "iterations: 400")
    assert core.save_settings("case", text, "ale") == "saved and pushed to the repo"
    assert core.save_settings("case", text) == "no changes"
    assert git(repo, "status", "--porcelain").strip() == ""            # nothing pending: the pull does not clash
    assert "Settings: case.yaml from the GUI (ale)" in git(remote, "log", "-1", "--format=%s")
    assert "iterations: 400" in git(remote, "show", "main:config/case.yaml")

    # no git repo: saved anyway
    plain = tmp_path / "plain"
    shutil.copytree(repo / "config", plain)
    assert App(tmp_path / "runs2", plain).save_settings("post", core.settings()["post"] + "\n# x\n") == "saved (no git repo)"


def test_logo_slot(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from tunnelless.web import app as appmod

    monkeypatch.setattr(appmod, "ASSETS", tmp_path)
    c = TestClient(appmod.create_app(tmp_path / "runs", auth=False))
    assert c.get("/assets/logo.svg").status_code == 404          # no logo: text
    (tmp_path / "logo.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    (tmp_path / "README.md").write_text("x")
    assert c.get("/assets/logo.svg").status_code == 200
    assert c.get("/assets/README.md").status_code == 404


def test_camera_names_validated(steps, tmp_path):
    from fastapi import HTTPException

    from tunnelless.post import check_camera_names
    from tunnelless.web.app import App

    check_camera_names([{"name": "iso_1"}, {"name": "bottom.v2"}])
    for bad in ("a:b", "a/b", "", " x", "x?"):
        with pytest.raises(ValueError):
            check_camera_names([{"name": bad}])
    core = App(tmp_path / "runs")
    rep = core.analyze_step(steps[0])
    cam = dict(core.gui_config()["cameras"]["cameras"][0], name="iso:1")
    with pytest.raises(HTTPException) as e:
        core.create_run({"sha": rep["sha256"], "name": "camtest", "project": "T",
                         "cameras_custom": {"cameras": [cam]}, "cameras": ["iso:1"]})
    assert e.value.status_code == 400 and "camera" in e.value.detail


def test_settings_tools_locked(tmp_path):
    import shutil

    from tunnelless.web.app import App

    cfg = tmp_path / "config"
    shutil.copytree(Path(__file__).resolve().parent.parent / "config", cfg,
                    ignore=shutil.ignore_patterns("users.json", "secret.key", "*.bak"))
    core = App(tmp_path / "runs", cfg)
    text = core.settings()["case"]
    with pytest.raises(ValueError, match="tools"):
        core.save_settings("case", text.replace("SpaceClaim.exe", "evil.exe"))
    assert "SpaceClaim.exe" in (cfg / "case.yaml").read_text(encoding="utf-8")
    assert core.save_settings("case", text.replace("iterations: 500", "iterations: 400")).startswith("saved")


def test_worker_cleans_fluent_after_abnormal_exit(steps, tmp_path, monkeypatch):
    import sys

    from tunnelless import worker as W

    cfg = Config.load()
    run = Run.create(tmp_path / "runs", "T", steps[0], cfg, run_id="crash")
    assert run.meta["case"]["velocity"] == cfg.case["flow"]["velocity"]   # CLI runs carry it too
    run.meta.update(status="queued", queued="2026-01-01T00:00:00")
    run.save()
    (run.folder / "solve").mkdir()
    (run.folder / "solve" / "cleanup-fluent-host-1.sh").write_text("touch cleaned\n")
    w = W.Worker(tmp_path / "runs", poll=0.1)
    monkeypatch.setattr(w, "command", lambda r: [sys.executable, "-c", "import os; os._exit(3)"])
    w.loop(once=True)
    r = Run(run.folder)
    assert r.meta["status"] == "failed:start" and "code 3" in r.meta["error"]
    assert (run.folder / "solve" / "cleaned").exists()
    assert not (run.folder / "solve" / "cleanup-fluent-host-1.sh").exists()

    # the subprocess cannot even start: the run fails, the worker goes on
    r.meta.update(status="queued")
    r.save()
    monkeypatch.setattr(w, "command", lambda r: [str(tmp_path / "missing.exe")])
    w.loop(once=True)
    assert Run(run.folder).meta["status"] == "failed:start"
