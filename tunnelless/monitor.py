"""Live reading of a run for the GUI: residuals (Fluent transcript), forces
(report file) and progress. It only reads files; it never touches Fluent.

  solve/transcript.trn   transcript of the solver session (residuals per iteration)
  solve/forces.out       report file (drag, lift, M_y per group and total)
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

TRANSCRIPT = "transcript.trn"
_HEAD = re.compile(r"^\s*iter\s+continuity\b")
_NUM = re.compile(r"^[-+]?\d+(\.\d*)?([eE][-+]?\d+)?$")
_TIME = re.compile(r"^\d+:\d\d:\d\d$")


def read_residuals(path: str | Path) -> dict[str, list[float]]:
    """Scaled residuals from the transcript: {"iter": [...], "continuity": [...], ...}.

    Fluent format while iterating:
      iter  continuity  x-velocity  y-velocity  z-velocity  k  omega  time/iter
         1  1.0000e+00  3.0215e-03  ...                            0:05:12  499
    A repeated iteration (e.g. after a restart) replaces the previous one."""
    p = Path(path)
    if not p.exists():
        return {}
    names: list[str] | None = None
    rows: dict[int, list[float]] = {}
    with open(p, encoding="utf-8", errors="replace") as f:
        for ln in f:
            if _HEAD.match(ln):
                names = [t for t in ln.split()[1:] if t != "time/iter"]
                continue
            if names is None:
                continue
            tok = ln.split()
            if len(tok) < len(names) + 1 or not tok[0].isdigit():
                continue
            vals = tok[1:1 + len(names)]
            if not all(_NUM.match(v) for v in vals):
                continue
            if len(tok) > len(names) + 1 and not _TIME.match(tok[1 + len(names)]):
                continue
            rows[int(tok[0])] = [float(v) for v in vals]
    if not names or not rows:
        return {}
    its = sorted(rows)
    out: dict[str, list[float]] = {"iter": [float(i) for i in its]}
    for j, n in enumerate(names):
        out[n] = [rows[i][j] if j < len(rows[i]) else float("nan") for i in its]
    return out


def read_forces(path: str | Path) -> dict[str, np.ndarray]:
    """Report file reader tolerant to a half-written last line."""
    from .results import read_report_file

    try:
        return read_report_file(path)
    except (ValueError, FileNotFoundError):
        return {}


def downsample(series: dict, n_max: int = 800) -> dict:
    if not series:
        return series
    n = len(next(iter(series.values())))
    if n <= n_max:
        return {k: list(map(float, v)) for k, v in series.items()}
    idx = np.unique(np.linspace(0, n - 1, n_max).astype(int))
    return {k: [float(v[i]) for i in idx] for k, v in series.items()}


def monitor(run_folder: str | Path, meta: dict, n_max: int = 800) -> dict:
    """Series for the monitor charts: residuals and total C_L, C_D."""
    folder = Path(run_folder)
    out: dict = {"residuals": downsample(read_residuals(folder / "solve" / TRANSCRIPT), n_max)}
    cols = read_forces(folder / "solve" / "forces.out")
    it = cols.get("Iteration")
    coef = {}
    if it is not None and "total-drag" in cols and "total-lift" in cols:
        geo = meta.get("geometry") or {}
        U = float((meta.get("case") or {}).get("velocity") or 15.0)
        rho = float((meta.get("case") or {}).get("density") or 1.225)
        A = float(geo.get("A_ref_m2") or 0.0)
        if A > 0:
            k = 2.0 / (0.5 * rho * U ** 2 * A)  # half car, A_ref of the full car
            coef = {"iter": it, "CL": cols["total-lift"] * k, "CD": cols["total-drag"] * k}
        else:
            coef = {"iter": it, "lift_N": cols["total-lift"], "drag_N": cols["total-drag"]}
    out["coefficients"] = downsample(coef, n_max)
    out["iteration"] = int(it[-1]) if it is not None and len(it) else 0
    return out


def iteration(run_folder: str | Path) -> int:
    """Last iteration written to the report file (cheap: only reads the end)."""
    p = Path(run_folder) / "solve" / "forces.out"
    if not p.exists():
        return 0
    with open(p, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - 4096))
        tail = f.read().decode("utf-8", errors="replace").splitlines()
    for ln in reversed(tail):
        t = ln.split()
        if t and t[0].isdigit():
            return int(t[0])
    return 0


def tail(path: str | Path, n_bytes: int = 20000) -> str:
    p = Path(path)
    if not p.exists():
        return ""
    with open(p, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - n_bytes))
        data = f.read().decode("utf-8", errors="replace")
    if size > n_bytes:
        data = data.split("\n", 1)[-1]
    return data
