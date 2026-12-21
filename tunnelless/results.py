r"""Stage 5: Fluent monitors -> final values, coefficients and balance.

Final value of each report = mean of the last N iterations (results.average_last).

Coefficients (Fluent integrates HALF the car; A_ref is that of the full car):

    q = \tfrac12 \rho U^2,\qquad C_D = \frac{2 D}{q A_{ref}},\qquad C_L = \frac{2 L}{q A_{ref}}

with D = force in -x (flow direction) and L = force in +z (C_L < 0 = downforce).

Front balance with M_y about the origin (front axle at ground level), wheelbase wb:

    \%_{front} = 1 - \frac{M_y}{w_b F_z}

The factor 2 cancels out (M_y and F_z are of the half car). M_y includes the drag term
(z F_x), as agreed.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import numpy as np

MM = 1e-3


def read_report_file(path: str | Path) -> dict[str, np.ndarray]:
    """Reads a Fluent report file (.out): columns by name."""
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    header = None
    data = []
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if s.startswith("(") and '"' in s:
            header = re.findall(r'"([^"]*)"', s)
            continue
        if s.startswith('"'):
            q = re.findall(r'"([^"]*)"', s)
            if header is None and len(q) > 1:
                header = q
            continue
        try:
            data.append([float(x) for x in s.split()])
        except ValueError:
            continue
    if header is None or not data:
        raise ValueError(f"{path}: report file header or data not found")
    ncol = len(header)
    rows = [r for r in data if len(r) == ncol]
    arr = np.array(rows)
    return {h: arr[:, i] for i, h in enumerate(header)}


def final_values(cols: dict[str, np.ndarray], n_avg: int) -> dict[str, float]:
    out = {}
    for k, v in cols.items():
        if k.lower() in ("iteration", "time step", "flow-time"):
            continue
        tail = v[-n_avg:] if n_avg > 0 else v[-1:]
        out[k] = float(np.mean(tail))
    return out


def compute(cols: dict[str, np.ndarray], case: dict, plan: dict) -> dict:
    n_avg = int(case["results"].get("average_last", 100))
    vals = final_values(cols, n_avg)
    rho = float(case["flow"]["density"])
    U = float(case["flow"]["velocity"])
    q = 0.5 * rho * U ** 2
    A = plan.get("A_ref", 0.0) * MM * MM
    wb = float(case["results"]["wheelbase"]) * MM

    groups = sorted({k.rsplit("-", 1)[0] for k in vals if k.rsplit("-", 1)[-1] in ("drag", "lift", "my")})
    table = {}
    for g in groups:
        D, L, My = vals.get(f"{g}-drag"), vals.get(f"{g}-lift"), vals.get(f"{g}-my")
        row = {"drag_N": D, "lift_N": L, "my_Nm": My}
        if A > 0 and D is not None and L is not None:
            row["CD"] = 2 * D / (q * A)
            row["CL"] = 2 * L / (q * A)
            row["CDA_m2"] = row["CD"] * A
            row["CLA_m2"] = row["CL"] * A
        table[g] = row

    tot = table.get("total", {})
    summary = {}
    if tot:
        summary.update({k: tot.get(k) for k in ("drag_N", "lift_N", "my_Nm", "CD", "CL", "CDA_m2", "CLA_m2")})
        if tot.get("lift_N"):
            summary["front_balance"] = 1.0 - tot["my_Nm"] / (wb * tot["lift_N"])
        if tot.get("drag_N"):
            summary["efficiency_L_D"] = -tot["lift_N"] / tot["drag_N"]
        # check: sum of groups = total
        parts = [g for g in table if g != "total" and g in plan.get("force_groups", {})]
        for comp in ("drag_N", "lift_N", "my_Nm"):
            s = sum(table[g][comp] or 0.0 for g in parts)
            ref = tot.get(comp) or 0.0
            summary[f"sum_check_{comp}"] = s - ref
    iters = cols.get("Iteration")
    return {
        "average_last": n_avg,
        "iterations": int(iters[-1]) if iters is not None and len(iters) else None,
        "q_Pa": q,
        "A_ref_m2": A,
        "half_car_factor": 2,
        "summary": summary,
        "groups": table,
    }


def add_yplus(res: dict, yplus: dict | None) -> dict:
    """Adds to every group (and the total) the area-weighted mean y+ and the maximum."""
    if not yplus:
        return res
    yg = yplus.get("groups", {})
    for g, row in res["groups"].items():
        if g in yg:
            row["yplus_avg"] = yg[g].get("yplus_avg")
            row["yplus_max"] = yg[g].get("yplus_max")
    if "total" in yg:
        res["summary"]["yplus_avg"] = yg["total"].get("yplus_avg")
        res["summary"]["yplus_max"] = yg["total"].get("yplus_max")
    return res


CSV_COLS = ["group", "drag_N", "lift_N", "my_Nm", "CD", "CL", "CDA_m2", "CLA_m2", "yplus_avg", "yplus_max"]


def write_results(res: dict, out_dir: str | Path) -> None:
    out_dir = Path(out_dir)
    (out_dir / "results.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    with open(out_dir / "forces_by_group.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        cols = CSV_COLS
        w.writerow(cols)
        for g, r in res["groups"].items():
            w.writerow([g] + [r.get(c) for c in cols[1:]])


def plot_monitors(cols: dict[str, np.ndarray], out_png: str | Path, n_avg: int) -> bool:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    it = cols.get("Iteration")
    if it is None:
        return False
    fig, axes = plt.subplots(3, 1, figsize=(10, 9), sharex=True)
    for ax, comp, label in zip(axes, ("drag", "lift", "my"), ("Drag [N]", "Lift [N]", "M_y [N m]")):
        for k, v in cols.items():
            if k.endswith("-" + comp):
                ax.plot(it, v, lw=1.6 if k.startswith("total") else 0.8, label=k.rsplit("-", 1)[0])
        if len(it) > n_avg:
            ax.axvspan(it[-n_avg], it[-1], color="0.9", zorder=0)
        ax.set_ylabel(label)
        ax.grid(alpha=0.3)
    axes[0].legend(ncol=4, fontsize=7)
    axes[-1].set_xlabel("Iteration (shaded area = final average)")
    fig.tight_layout()
    fig.savefig(out_png, dpi=120)
    plt.close(fig)
    return True
