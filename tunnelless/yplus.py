r"""y+ per force group and car total (Fluent surface integrals).

For every wall zone i Fluent is asked for the area A_i, the area-weighted average
\bar{y}^+_i and the facet maximum. The average of a group G is area-weighted here:

    \bar{y}^+_G = \frac{\sum_{i \in G} A_i\,\bar{y}^+_i}{\sum_{i \in G} A_i}

It queries zone by zone (one surface per call) so as not to depend on the format in which
PyFluent returns several surfaces. The areas are of the half car (what is in the mesh).

Needs case and data loaded. It is computed at the end of the solve (solve/yplus.json); for
older runs, the results stage computes it reading solution.cas.h5/.dat.h5 if missing.
"""
from __future__ import annotations

import json
import logging
import numbers
from pathlib import Path

log = logging.getLogger("tunnelless.yplus")

YPLUS_FILE = "yplus.json"
FIELD = "y-plus"


def _number(value, zone: str) -> float:
    """Extracts the numeric value from the response of a single-surface query.

    Accepts a number, or a (possibly nested) dict with the zone as key or with a single
    numeric value."""
    if isinstance(value, numbers.Number):
        return float(value)
    if isinstance(value, dict):
        if zone in value:
            return _number(value[zone], zone)
        leaves = []

        def walk(v):
            if isinstance(v, numbers.Number):
                leaves.append(float(v))
            elif isinstance(v, dict):
                for x in v.values():
                    walk(x)
            elif isinstance(v, (list, tuple)):
                for x in v:
                    walk(x)

        walk(value)
        if len(leaves) == 1:
            return leaves[0]
    if isinstance(value, (list, tuple)) and len(value) == 1:
        return _number(value[0], zone)
    raise ValueError(f"unrecognised Fluent response for zone {zone}: {value!r}")


def zone_stats(solver, zones: list[str]) -> dict[str, dict]:
    si = solver.settings.results.report.surface_integrals
    out = {}
    for z in zones:
        area = _number(si.get_area(surface_names=[z]), z)
        avg = _number(si.get_area_weighted_avg(surface_names=[z], report_of=FIELD), z)
        mx = _number(si.get_facet_max(surface_names=[z], report_of=FIELD), z)
        out[z] = {"area_m2": area, "yplus_avg": avg, "yplus_max": mx}
    return out


def aggregate(groups: dict[str, list[str]], stats: dict[str, dict]) -> dict[str, dict]:
    """Area-weighted average and maximum of every group from its zones."""
    res = {}
    for g, zones in groups.items():
        rows = [stats[z] for z in zones if z in stats]
        A = sum(r["area_m2"] for r in rows)
        res[g] = {
            "area_m2": A,
            "yplus_avg": sum(r["area_m2"] * r["yplus_avg"] for r in rows) / A if A > 0 else None,
            "yplus_max": max((r["yplus_max"] for r in rows), default=None),
        }
    return res


def compute_yplus(solver, plan: dict, zmap: dict[str, list[str]]) -> dict:
    from .solve import report_groups

    groups = report_groups(plan, zmap)
    zones = sorted({z for zs in groups.values() for z in zs})
    stats = zone_stats(solver, zones)
    res = {"field": FIELD, "area": "half car", "groups": aggregate(groups, stats), "zones": stats}
    for g, r in res["groups"].items():
        log.info("y+ %-10s mean %.1f  max %.1f", g, r["yplus_avg"] or 0.0, r["yplus_max"] or 0.0)
    return res


def write_yplus(res: dict, path: str | Path) -> None:
    Path(path).write_text(json.dumps(res, indent=1), encoding="utf-8")


def read_yplus(path: str | Path) -> dict | None:
    p = Path(path)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
