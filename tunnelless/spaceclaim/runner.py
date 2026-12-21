"""Launches SpaceClaim in batch mode with sc_prep.py and checks the result."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).with_name("sc_prep.py")


class SpaceClaimError(RuntimeError):
    pass


def build_command(exe: str, script: Path, job: Path, script_api: str | None, headless: bool = True) -> list[str]:
    cmd = [
        exe,
        f"/RunScript={script}",
        f"/ScriptArgs={job}",
        f"/Headless={'True' if headless else 'False'}",
        "/Splash=False",
        "/Welcome=False",
        "/ExitAfterScript=True",
    ]
    if script_api:
        cmd.append(f"/ScriptAPI={str(script_api).lstrip('Vv')}")
    return cmd


def run_spaceclaim(plan_path: Path, out_dir: Path, case: dict, timeout_s: int = 3 * 3600,
                   headless: bool = True) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    script = out_dir / "sc_prep.py"
    shutil.copyfile(SCRIPT, script)  # copy in the run folder: reproducible and editable
    job = out_dir / "sc_job.json"
    out = out_dir / "geometry.scdocx"
    report = out_dir / "sc_report.json"
    pmdb = out_dir / "geometry.pmdb"
    job.write_text(json.dumps({
        "plan": str(Path(plan_path).resolve()),
        "out": str(out.resolve()),
        "log": str((out_dir / "sc_log.txt").resolve()),
        "report": str(report.resolve()),
        "pmdb": str(pmdb.resolve()),
        "probe_eps_mm": 0.05,
    }, indent=1), encoding="utf-8")
    for old in (report, pmdb):  # a stale file must not pass the checks below
        if old.exists():
            old.unlink()

    tools = case.get("tools", {})
    exe = tools.get("spaceclaim_exe")
    if not exe or not Path(exe).exists():
        raise SpaceClaimError(f"SpaceClaim not found at '{exe}'. Set tools.spaceclaim_exe in case.yaml")
    cmd = build_command(exe, script.resolve(), job.resolve(), tools.get("spaceclaim_script_api"), headless)
    (out_dir / "sc_command.txt").write_text(subprocess.list2cmdline(cmd), encoding="utf-8")
    subprocess.run(cmd, timeout=timeout_s, check=False)

    if not report.exists():
        raise SpaceClaimError(f"SpaceClaim exited without writing {report}. Command in sc_command.txt; "
                              "try launching it with headless: false to see the error.")
    rep = json.loads(report.read_text(encoding="utf-8"))
    if not rep.get("ok"):
        raise SpaceClaimError(f"SpaceClaim failed: {rep.get('error')}\nLog: {out_dir / 'sc_log.txt'}")
    if not out.exists():
        raise SpaceClaimError(f"SpaceClaim says ok but {out} does not exist")
    if not pmdb.exists():
        raise SpaceClaimError(f"SpaceClaim says ok but {pmdb} does not exist (Fluent Meshing imports it)")
    return out
