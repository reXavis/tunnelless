"""Command line: individual stages (check, run, stages, index), worker, GUI and users.

Examples (from the repo root, on Windows with the environment activated):

  # 1) Only check names, domain, BOIs and A_ref (no Ansys, seconds):
  python -m tunnelless check E_V1.STEP

  # 2) Create a run and execute it entirely:
  python -m tunnelless run E_V1.STEP --project E --note "reference case"

  # 3) Re-run stages of an existing run:
  python -m tunnelless stages runs/E/20261217_180000_E_V1 --only post --scenes E1_cp_oilflow --cameras iso1 bottom

  # 4) Gather every run.json into runs/results.csv:
  python -m tunnelless index
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import __version__
from .config import Config
from .run import STAGES, Run, build_index


def _setup_logging(verbose: bool):
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def _stage_list(args) -> list[str]:
    if args.only:
        return args.only
    start = STAGES.index(args.from_stage) if args.from_stage else 0
    end = STAGES.index(args.to_stage) + 1 if args.to_stage else len(STAGES)
    return STAGES[start:end]


def cmd_check(args):
    from .geometry.plan import PlanError, build_plan, summary, write_plan
    from .solve import omega_check

    cfg = Config.load(args.config)
    try:
        plan = build_plan(args.step, cfg.case, cfg.naming, compute_area=not args.no_area)
    except PlanError as e:
        print(f"ERROR\n{e}")
        return 1
    print(summary(plan))
    for line in omega_check(cfg.case, plan):
        print("Wheel", line)
    if args.verbose:
        for s in plan["solids"]:
            print(f"  {s['component']:40s} {s['solid']:30s} -> {s['selection']:10s} "
                  f"{s['wall']:10s} {'(y>=0)' if s['kept'] else '(y<0, removed)'}")
    if args.out:
        write_plan(plan, args.out)
        print(f"Plan written to {args.out}")
    return 0


def cmd_run(args):
    from .pipeline import run_stages

    cfg = Config.load(args.config)
    run = Run.create(args.runs, args.project, args.step, cfg, run_id=args.id, note=args.note or "")
    print(f"Run created in {run.folder}")
    run_stages(run, _stage_list(args), headless=not args.show_spaceclaim, dry_run=args.dry_run)
    print(f"Estado: {run.meta['status']}")
    return 0 if not run.meta["status"].startswith("failed") else 1


def cmd_stages(args):
    from .pipeline import run_stages

    run = Run(args.run)
    if not run.meta:
        print(f"{args.run} does not contain run.json")
        return 1
    run_stages(run, _stage_list(args), headless=not args.show_spaceclaim,
               scenes=args.scenes, cameras=args.cameras, dry_run=args.dry_run)
    print(f"Estado: {run.meta['status']}")
    return 0 if not run.meta["status"].startswith("failed") else 1


def cmd_index(args):
    out = build_index(args.runs, args.out)
    print(f"Written {out}")
    return 0


def cmd_worker(args):
    from .worker import Worker

    try:
        Worker(args.runs, dry_run=args.dry_run, poll=args.poll).loop(once=args.once)
    except KeyboardInterrupt:  # Ctrl+C or service stop
        logging.getLogger("tunnelless.worker").info("Worker stopped")
    return 0


def cmd_gui(args):
    from .web.app import serve

    serve(runs_dir=args.runs, config_dir=args.config, host=args.host, port=args.port,
          auth=not args.no_auth, https_only=not args.insecure_cookie)
    return 0


def cmd_user(args):
    """GUI users in <config>/users.json (password hashed with PBKDF2, never in clear text)."""
    import getpass
    import os

    from .config import CONFIG_DIR
    from .web.auth import Users

    users = Users(Path(args.config or CONFIG_DIR) / "users.json")
    if args.action == "list":
        print("\n".join(users.names()) or "(no users)")
        return 0
    if not args.name:
        print("missing user name", file=sys.stderr)
        return 2
    if args.action == "del":
        ok = users.delete(args.name)
        print("deleted" if ok else "does not exist")
        return 0 if ok else 1
    pw = os.environ.get("TUNNELLESS_PASSWORD")
    if pw is None:
        pw = getpass.getpass(f"Password for {args.name}: ")
        if pw != getpass.getpass("Repeat the password: "):
            print("passwords do not match", file=sys.stderr)
            return 1
    try:
        users.set(args.name, pw)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    print(f"user {args.name} saved in {users.path} (their open sessions are closed)")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="tunnelless", description="FSAE CFD automation")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--version", action="version", version=f"tunnelless {__version__}")
    # -v also after the subcommand (tunnelless check X.STEP -v, as in the README).
    # SUPPRESS: if not given in the subcommand, it does not override the global value.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS)
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", parents=[common], help="read the STEP and show names, domain, BOIs and A_ref (no Ansys)")
    c.add_argument("step")
    c.add_argument("--config", default=None, help="config folder (default ./config)")
    c.add_argument("--out", default=None, help="write geometry_plan.json")
    c.add_argument("--no-area", action="store_true", help="do not compute A_ref (faster)")
    c.set_defaults(func=cmd_check)

    def stage_args(sp):
        sp.add_argument("--only", nargs="+", choices=STAGES)
        sp.add_argument("--from", dest="from_stage", choices=STAGES)
        sp.add_argument("--to", dest="to_stage", choices=STAGES)
        sp.add_argument("--show-spaceclaim", action="store_true", help="SpaceClaim with its UI (debugging)")
        sp.add_argument("--dry-run", action="store_true", help="simulate the Ansys stages (testing without Ansys)")

    r = sub.add_parser("run", parents=[common], help="create a run and execute its stages")
    r.add_argument("step")
    r.add_argument("--project", default="default")
    r.add_argument("--runs", default="runs")
    r.add_argument("--config", default=None)
    r.add_argument("--id", default=None)
    r.add_argument("--note", default="")
    stage_args(r)
    r.set_defaults(func=cmd_run)

    s = sub.add_parser("stages", parents=[common], help="execute stages of an existing run")
    s.add_argument("run")
    s.add_argument("--scenes", nargs="+", default=None)
    s.add_argument("--cameras", nargs="+", default=None)
    stage_args(s)
    s.set_defaults(func=cmd_stages)

    i = sub.add_parser("index", parents=[common], help="gather every run.json into results.csv")
    i.add_argument("--runs", default="runs")
    i.add_argument("--out", default=None)
    i.set_defaults(func=cmd_index)

    w = sub.add_parser("worker", parents=[common], help="permanent worker: executes the queued runs one by one")
    w.add_argument("--runs", default="runs")
    w.add_argument("--dry-run", action="store_true", help="simulate the Ansys stages (testing without Ansys)")
    w.add_argument("--poll", type=float, default=3.0, help="seconds between queue checks")
    w.add_argument("--once", action="store_true", help="empty the queue and exit")
    w.set_defaults(func=cmd_worker)

    g = sub.add_parser("gui", parents=[common], help="web GUI (open http://localhost:8080)")
    g.add_argument("--runs", default="runs")
    g.add_argument("--config", default=None, help="config folder (default ./config)")
    g.add_argument("--host", default="127.0.0.1",
                   help="127.0.0.1 with Caddy in front to publish it (see docs/deployment.md); 0.0.0.0 only on a trusted network")
    g.add_argument("--port", type=int, default=8080)
    g.add_argument("--no-auth", action="store_true", help="no login (only with --host 127.0.0.1)")
    g.add_argument("--insecure-cookie", action="store_true",
                   help="session cookie without Secure (only to log in over http:// from another LAN IP)")
    g.set_defaults(func=cmd_gui)

    us = sub.add_parser("user", parents=[common], help="GUI users: add|del|list")
    us.add_argument("action", choices=["add", "del", "list"])
    us.add_argument("name", nargs="?")
    us.add_argument("--config", default=None, help="config folder (default ./config)")
    us.set_defaults(func=cmd_user)

    args = p.parse_args(argv)
    _setup_logging(args.verbose)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
