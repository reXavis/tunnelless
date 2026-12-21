"""Geometry plan: everything SpaceClaim and Fluent need to know about the car.

Input: STEP + case.yaml + naming.yaml. Output: geometry_plan.json with
  - every STEP solid with its selection, wall type and bbox (to match it in SpaceClaim
    by position, without depending on how SpaceClaim names the components);
  - global bounding box, L, domain and BOIs (boxes in mm);
  - reference frontal area A_ref (full car, plane normal to x);
  - wheel axes and radii measured from the STEP.

Conventions (agreed): x nose, y left, z up; flow towards -x; y >= 0 is kept.
Everything is measured on the global bounding box of all the parts.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from ..naming import NamingRules
from .step_reader import Solid, read_step, triangles

DOMAIN_FACES = ("inlet", "outlet", "ground", "top", "side", "symmetry")


@dataclass
class Box:
    xmin: float
    ymin: float
    zmin: float
    xmax: float
    ymax: float
    zmax: float

    def as_list(self):
        return [self.xmin, self.ymin, self.zmin, self.xmax, self.ymax, self.zmax]


class PlanError(RuntimeError):
    pass


def global_bbox(solids: list[Solid]) -> Box:
    b = np.array([s.bbox for s in solids])
    return Box(b[:, 0].min(), b[:, 1].min(), b[:, 2].min(), b[:, 3].max(), b[:, 4].max(), b[:, 5].max())


def domain_box(g: Box, L: float, dom: dict, y_sym: float = 0.0) -> Box:
    """Flow towards -x: upstream = +x (ahead of the nose), downstream = -x."""
    return Box(
        xmin=g.xmin - dom["downstream"] * L,
        ymin=y_sym,
        zmin=g.zmin,
        xmax=g.xmax + dom["upstream"] * L,
        ymax=g.ymax + dom["lateral"] * L,
        zmax=g.zmax + dom["top"] * L,
    )


def boi_box(g: Box, L: float, spec: dict, overshoot: float, y_sym: float = 0.0) -> Box:
    """BOI measured from the global bbox. It reaches the ground and the symmetry plane and
    extends 'overshoot' beyond them so as not to share faces with the domain."""
    return Box(
        xmin=g.xmin - spec["rear"] * L,
        ymin=y_sym - overshoot,
        zmin=g.zmin - overshoot,
        xmax=g.xmax + spec["front"] * L,
        ymax=g.ymax + spec["lateral"] * L,
        zmax=g.zmax + spec["top"] * L,
    )


def frontal_area(solids: list[Solid], deflection: float = 0.5) -> float:
    """Area projected on the y-z plane (normal to x) of all the parts (full car)."""
    from shapely import union_all
    from shapely.geometry import Polygon

    polys = []
    for s in solids:
        tri = triangles(s.shape, deflection)
        if len(tri) == 0:
            continue
        yz = tri[:, :, 1:3]
        a = 0.5 * np.abs((yz[:, 1, 0] - yz[:, 0, 0]) * (yz[:, 2, 1] - yz[:, 0, 1])
                         - (yz[:, 2, 0] - yz[:, 0, 0]) * (yz[:, 1, 1] - yz[:, 0, 1]))
        for t in yz[a > 1e-9]:
            polys.append(Polygon(t))
    if not polys:
        return 0.0
    return float(union_all(polys).area)


def wheel_axes(solids: list[Solid], assignments: list, y_sym: float = 0.0) -> dict[str, dict]:
    """Axis of every wheel (family with selection *_w) on the kept side (y > y_sym).

    R = half the x extent of W; axis at x = center, z = z_max - R (the wheel may be
    cut at the bottom for the RAD patch)."""
    out = {}
    for s, a in zip(solids, assignments):
        if a.selection is None or not a.selection.endswith("_w") or s.center[1] <= y_sym:
            continue
        b = s.bbox
        R = (b[3] - b[0]) / 2.0
        out[a.family] = {"selection": a.selection, "radius": R,
                         "axis_origin": [s.center[0], 0.0, b[5] - R]}
    return out


def build_plan(step_path: str | Path, case: dict, naming: dict, compute_area: bool = True) -> dict:
    rules = NamingRules.from_config(naming)
    solids = read_step(step_path)
    assignments = [rules.assign(s.component, s.solid) for s in solids]
    errors = [a.error for a in assignments if a.error]
    if errors:
        raise PlanError("Unassigned solids:\n  - " + "\n  - ".join(errors))

    y_sym = float(case["geometry"].get("symmetry_plane_y", 0.0))
    g = global_bbox(solids)
    L = g.xmax - g.xmin
    dom = domain_box(g, L, case["domain"], y_sym)
    ov = float(case["boi"].get("overshoot", 5.0))
    bois = {name: boi_box(g, L, case["boi"][name], ov, y_sym) for name in ("near", "wake")}

    # Only the selections with some solid on the kept side count for Fluent.
    kept = sorted({a.selection for s, a in zip(solids, assignments) if s.bbox[4] > y_sym + 1e-6})
    part_errors = rules.check_partition(kept)
    if part_errors:
        raise PlanError("Incomplete force groups:\n  - " + "\n  - ".join(part_errors))

    walls = {}
    for a in assignments:
        walls.setdefault(a.selection, a.wall)

    plan = {
        "step": str(Path(step_path).resolve()),
        "units": case["geometry"].get("step_units", "mm"),
        "symmetry_plane_y": y_sym,
        "bbox": asdict(g),
        "L": L,
        "domain": asdict(dom),
        "boi": {k: {**asdict(v), "size": case["boi"][k]["size"]} for k, v in bois.items()},
        "boi_growth_rate": case["boi"].get("growth_rate", 1.2),
        "solids": [
            {"index": s.index, "component": s.component, "solid": s.solid,
             "family": a.family, "selection": a.selection, "wall": a.wall,
             "bbox": list(s.bbox), "center": list(s.center),
             "kept": s.bbox[4] > y_sym + 1e-6}
            for s, a in zip(solids, assignments)
        ],
        "selections": kept,
        "walls": {k: v for k, v in walls.items() if k in kept},
        # groups forming a partition (sum = total) and extra reports per selection
        "force_groups": {g: m for g, m in rules.group_selections(kept).items() if m},
        "extra_reports": {g: m for g, m in rules.report_groups(kept).items()
                          if g not in rules.force_groups},
        "wheels": wheel_axes(solids, assignments, y_sym),
        "domain_faces": list(DOMAIN_FACES),
    }
    if compute_area:
        plan["A_ref"] = frontal_area(solids)
    return plan


def write_plan(plan: dict, path: str | Path) -> None:
    Path(path).write_text(json.dumps(plan, indent=1, ensure_ascii=False), encoding="utf-8")


def summary(plan: dict) -> str:
    """Readable summary for the log and for a visual check before meshing."""
    b, d = plan["bbox"], plan["domain"]
    lines = [
        f"Solids: {len(plan['solids'])} ({sum(s['kept'] for s in plan['solids'])} with some part at y >= 0)",
        f"Global BBox [mm]: x [{b['xmin']:.2f}, {b['xmax']:.2f}]  y [{b['ymin']:.2f}, {b['ymax']:.2f}]  "
        f"z [{b['zmin']:.2f}, {b['zmax']:.2f}]",
        f"L = {plan['L']:.2f} mm",
        f"Domain [mm]: x [{d['xmin']:.1f}, {d['xmax']:.1f}]  y [{d['ymin']:.1f}, {d['ymax']:.1f}]  "
        f"z [{d['zmin']:.1f}, {d['zmax']:.1f}]",
    ]
    for k, v in plan["boi"].items():
        lines.append(f"BOI {k} [mm]: x [{v['xmin']:.1f}, {v['xmax']:.1f}]  y [{v['ymin']:.1f}, {v['ymax']:.1f}]  "
                     f"z [{v['zmin']:.1f}, {v['zmax']:.1f}]  size {v['size']}")
    if "A_ref" in plan:
        lines.append(f"A_ref (full car) = {plan['A_ref']:.0f} mm2 = {plan['A_ref'] * 1e-6:.4f} m2")
    for fam, w in plan["wheels"].items():
        o = w["axis_origin"]
        lines.append(f"Wheel {fam}: R = {w['radius']:.2f} mm, axis at x = {o[0]:.2f}, z = {o[2]:.2f}")
    lines.append("Selections: " + ", ".join(plan["selections"]))
    for g, m in plan["force_groups"].items():
        lines.append(f"  force {g}: {' + '.join(m)}")
    return "\n".join(lines)
