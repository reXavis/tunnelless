"""Permanent worker of the compute PC: executes the queued runs, one by one.

No database or queue server: the queue is the folders runs/<project>/<run>/ whose
run.json has status "queued", ordered by "queued" (enqueue date). The GUI only writes
run.json (enqueue) and a cancel.request file (cancel); the worker is the only one that
launches Ansys.

Each run is executed in a subprocess (python -m tunnelless stages <run> ...) so that:
  - a Fluent/PyFluent failure does not bring the worker down;
  - cancelling is killing the process tree (Fluent included) without leaving the worker
    in a strange state. After killing, the cleanup-fluent-* scripts left by PyFluent run.

Heartbeat: runs/_worker.json (pid, time, current run, iteration). The GUI uses it to show
whether the worker is alive.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import platform
import socket
import subprocess
import sys
import time
from pathlib import Path

from .monitor import iteration
from .run import STAGES, Run, build_index, list_runs, now, replace_retry

log = logging.getLogger("tunnelless.worker")
HEARTBEAT = "_worker.json"
CANCEL = "cancel.request"


def queued_runs(runs_dir: Path) -> list[Run]:
    q = [r for r in list_runs(runs_dir) if r.meta.get("status") == "queued"]
    return sorted(q, key=lambda r: r.meta.get("queued") or r.meta.get("created") or "")


def heartbeat_alive(runs_dir: Path, max_age_s: float = 20.0) -> dict | None:
    p = Path(runs_dir) / HEARTBEAT
    if not p.exists():
        return None
    try:
        hb = json.loads(p.read_text(encoding="utf-8"))
        age = (dt.datetime.now() - dt.datetime.fromisoformat(hb["updated"])).total_seconds()
    except (ValueError, KeyError, OSError):
        return None
    hb["age_s"] = age
    hb["alive"] = age < max_age_s
    return hb


def kill_tree(pid: int) -> None:
    import psutil

    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    procs = parent.children(recursive=True) + [parent]
    for p in procs:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(procs, timeout=15)


def run_fluent_cleanup(folder: Path) -> None:
    """PyFluent leaves cleanup-fluent-<host>-<pid>.bat/.sh in the cwd of every Fluent session;
    running it kills any orphaned Fluent processes."""
    for f in folder.rglob("cleanup-fluent-*"):
        try:
            if f.suffix.lower() == ".bat":
                subprocess.run(["cmd", "/c", str(f)], cwd=f.parent, timeout=60, check=False)
            else:
                subprocess.run(["sh", str(f)], cwd=f.parent, timeout=60, check=False)
            log.info("Executed %s", f)
            # deleted once used: an old script left behind would kill, in a later cleanup,
            # whatever process has reused those pids by then
            f.unlink(missing_ok=True)
        except Exception as e:  # noqa: BLE001
            log.warning("Could not execute %s: %s", f, e)
    kill_orphan_mpiexec()


def kill_orphan_mpiexec() -> None:
    """The cleanup-fluent script kills the fl_mpi nodes, the host and cortex but not the
    Intel MPI launcher: mpiexec and its hydra_pmi_proxy stay alive with no parent (seen when
    cancelling runs in mesh on 23 Dec 2026; the proxy keeps the run's .trn open, so the run
    folder cannot be deleted). Only Fluent's MPI processes whose parent no longer exists are
    killed: in a live session mpiexec has its Fluent host as parent, and the proxy its mpiexec.

    Killing an orphan mpiexec orphans its proxy, so the search repeats until nothing is left."""
    import psutil

    for _ in range(5):
        killed = []
        for p in psutil.process_iter(["pid", "name", "cmdline", "exe"]):
            try:
                name = (p.info["name"] or "").lower()
                text = " ".join([p.info["exe"] or ""] + (p.info["cmdline"] or [])).lower()
                if name not in ("mpiexec.exe", "hydra_pmi_proxy.exe") or "fluent" not in text:
                    continue
                if p.parent() is None:  # psutil checks creation time: a reused ppid is not a parent
                    p.kill()
                    killed.append(p)
                    log.info("Killed orphan Fluent %s %d", name, p.pid)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        if not killed:
            return
        psutil.wait_procs(killed, timeout=5)


def stages_processes(folder: Path | None = None) -> list:
    """Live "tunnelless stages <run>" subprocesses (of any worker), optionally of one run."""
    import psutil

    out = []
    for p in psutil.process_iter(["pid", "cmdline"]):
        cmd = p.info.get("cmdline") or []
        if "tunnelless" in cmd and "stages" in cmd and p.pid != os.getpid():
            if folder is None or any(Path(c) == Path(folder) for c in cmd if os.sep in c or "/" in c):
                out.append(p)
    return out


def other_worker_alive(runs_dir: Path) -> int | None:
    """pid of another live worker on this runs/ (from the heartbeat), or None."""
    import psutil

    hb = heartbeat_alive(runs_dir, max_age_s=60.0)
    if not hb or not hb.get("alive") or hb.get("pid") == os.getpid():
        return None
    try:
        p = psutil.Process(int(hb["pid"]))
        return p.pid if "worker" in (p.cmdline() or []) else None
    except (psutil.Error, ValueError, KeyError):
        return None


class Worker:
    def __init__(self, runs_dir: str | Path = "runs", dry_run: bool = False, poll: float = 3.0):
        self.runs_dir = Path(runs_dir).resolve()
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.dry_run = dry_run
        self.poll = poll
        self.current: Run | None = None
        self.started = now()

    # ------------------------------------------------------------------ heartbeat
    def beat(self, extra: dict | None = None):
        hb = {"pid": os.getpid(), "host": socket.gethostname(), "started": self.started, "updated": now(),
              "dry_run": self.dry_run, "current": None, "queue": len(queued_runs(self.runs_dir))}
        if self.current is not None:
            hb["current"] = {"path": self.current.folder.relative_to(self.runs_dir).as_posix(),
                             "name": self.current.meta.get("name") or self.current.meta.get("id"),
                             "status": self.current.meta.get("status")}
        hb.update(extra or {})
        tmp = self.runs_dir / (HEARTBEAT + ".tmp")
        tmp.write_text(json.dumps(hb, indent=1), encoding="utf-8")
        replace_retry(tmp, self.runs_dir / HEARTBEAT)

    # ------------------------------------------------------------------ recovery
    def recover(self):
        """Runs left in running:* by a previous worker that died are marked as failed.

        Its stages subprocess (and Fluent) may have survived the worker: it is killed first,
        otherwise it keeps computing while the next run starts (20 Dec 2026: a solve went on
        while the mesh of the next run started)."""
        for r in list_runs(self.runs_dir):
            st = r.meta.get("status", "")
            if st.startswith("running"):
                for p in stages_processes(r.folder):
                    log.warning("Killing orphan subprocess %s of %s", p.pid, r.folder.name)
                    kill_tree(p.pid)
                run_fluent_cleanup(r.folder)
                stage = st.split(":", 1)[-1]
                r.meta["status"] = f"failed:{stage}"
                r.meta.setdefault("stages", {}).setdefault(stage, {}).update(
                    status="failed", error="the worker stopped during the stage", ended=now())
                r.save()
                log.warning("Run %s marked as failed (worker interrupted in %s)", r.folder.name, stage)

    # ------------------------------------------------------------------ loop
    def loop(self, once: bool = False):
        log.info("Worker in %s%s", self.runs_dir, " (dry-run)" if self.dry_run else "")
        other = other_worker_alive(self.runs_dir)
        if other:  # e.g. the service plus a worker started by hand: one run at a time
            raise SystemExit(f"Another worker (pid {other}) is already running on {self.runs_dir}")
        self.recover()
        while True:
            try:
                self.beat()
                q = queued_runs(self.runs_dir)
            except Exception as e:  # noqa: BLE001 - e.g. a run.json being written by the GUI
                log.warning("Reading the queue: %s", e)
                time.sleep(self.poll)
                continue
            if q:
                self.execute(q[0])
                continue
            if once:
                break
            time.sleep(self.poll)

    def command(self, run: Run) -> list[str]:
        stages = (run.meta.get("gui") or {}).get("stages") or STAGES
        cmd = [sys.executable, "-m", "tunnelless", "stages", str(run.folder), "--only", *stages]
        if self.dry_run:
            cmd.append("--dry-run")
        return cmd

    def execute(self, run: Run):
        run = Run(run.folder)
        if run.meta.get("status") != "queued":  # cancelled from the GUI just now
            return
        if (run.folder / CANCEL).exists():  # cancelled from the GUI while being taken
            run.meta.update(status="cancelled", ended=now())
            run.save()
            (run.folder / CANCEL).unlink(missing_ok=True)
            log.info("%s cancelled before starting", run.folder.name)
            return
        self.current = run
        log.info("Executing %s", run.folder)
        run.meta.update(status="running:start", started=now(), worker={"host": socket.gethostname()})
        run.save()
        kw = {}
        if platform.system() == "Windows":
            kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        with open(run.folder / "worker_stdout.log", "a", encoding="utf-8", errors="replace") as out:
            out.write(f"\n===== {now()} {' '.join(self.command(run))}\n")
            out.flush()
            env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
            try:
                proc = subprocess.Popen(self.command(run), stdout=out, stderr=subprocess.STDOUT, env=env, **kw)
            except OSError as e:  # e.g. python.exe not found: the run fails, the worker goes on
                log.exception("Could not start the subprocess of %s", run.folder.name)
                run.meta.update(status="failed:start", error=f"could not start the subprocess: {e}", ended=now())
                run.save()
                self.current = None
                return
            cancelled = False
            try:
                while proc.poll() is None:
                    if (run.folder / CANCEL).exists():
                        log.info("Cancelling %s", run.folder.name)
                        kill_tree(proc.pid)
                        run_fluent_cleanup(run.folder)
                        cancelled = True
                        break
                    try:  # a read/write clash must not bring the worker down mid-run
                        run.meta = Run(run.folder).meta or run.meta
                        self.beat({"iteration": iteration(run.folder)})
                    except Exception as e:  # noqa: BLE001
                        log.warning("Monitoring %s: %s", run.folder.name, e)
                    time.sleep(2.0)
            except BaseException:  # Ctrl+C, service stop (NSSM sends Ctrl+C) or a worker bug
                log.exception("Worker stopped: aborting %s", run.folder.name)
                kill_tree(proc.pid)
                run_fluent_cleanup(run.folder)
                run.meta = Run(run.folder).meta
                st = run.meta.get("status", "")
                run.meta.update(status=f"failed:{st.split(':', 1)[-1] if ':' in st else 'start'}",
                                error="worker stopped during the run", ended=now())
                run.save()
                self.current = None
                raise
            proc.wait()
        run.meta = Run(run.folder).meta
        st = run.meta.get("status", "")
        if cancelled:
            stage = st.split(":", 1)[-1] if ":" in st else "start"
            if stage in run.meta.get("stages", {}):
                run.meta["stages"][stage].update(status="cancelled", ended=now())
            run.meta["status"] = "cancelled"
            (run.folder / CANCEL).unlink(missing_ok=True)
        else:
            if proc.returncode != 0:
                # A Python exception closes Fluent in pipeline.py (finally: exit()). If the
                # subprocess died without one (killed, segfault, out of memory) Fluent is left
                # running and the next run would start next to it: its cleanup scripts kill it.
                run_fluent_cleanup(run.folder)
            if proc.returncode != 0 and not st.startswith("failed"):
                run.meta["status"] = f"failed:{st.split(':', 1)[-1] if ':' in st else 'start'}"
                run.meta["error"] = f"the subprocess exited with code {proc.returncode} (see worker_stdout.log)"
        run.meta["ended"] = now()
        run.save()
        log.info("%s -> %s", run.folder.name, run.meta["status"])
        try:
            build_index(self.runs_dir)
        except Exception as e:  # noqa: BLE001
            log.warning("Could not update results.csv: %s", e)
        self.current = None
