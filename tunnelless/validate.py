"""Name validator for the GUI: reads the STEP, assigns zones and returns what the
"Geometry and names" screen shows (parts, checks, derived quantities) plus a display
mesh per solid.

Read-only: names are always fixed in SolidWorks (user decision, 17 Dec). It uses the
same rules (naming.py) and the same geometry (geometry/plan.py) as the plan stage, so
what the GUI shows is what will be simulated.

Every check carries "text" (English) plus "tpl" and "args", so the GUI can translate it:
t(tpl).format(**args).

Mesh format (same as the camera viewer, tess.py): a binary blob with, per solid,
nv*3 float32 (mm) followed by nt*3 uint32; meta[i] = {comp, solid, nv, nt, voff, ioff}
with the offsets in bytes.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from .naming import NamingRules, strip_accents

MM = 1e-3


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def mesh_solid(shape, deflection: float = 0.4) -> tuple[np.ndarray, np.ndarray]:
    """Indexed triangulation (P float32 (nv,3), T uint32 (nt,3)) with outward normals."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS

    BRepMesh_IncrementalMesh(shape, deflection, False, 0.25, True)
    P, T, off = [], [], 0
    fx = TopExp_Explorer(shape, TopAbs_FACE)
    while fx.More():
        f = TopoDS.Face(fx.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(f, loc)
        if tri is not None:
            tr = loc.Transformation()
            pts = [tri.Node(i).Transformed(tr) for i in range(1, tri.NbNodes() + 1)]
            P.extend((p.X(), p.Y(), p.Z()) for p in pts)
            idx = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles() + 1)]) - 1 + off
            if f.Orientation() == TopAbs_REVERSED:
                idx = idx[:, [0, 2, 1]]
            T.append(idx)
            off += tri.NbNodes()
        fx.Next()
    Pa = np.asarray(P, np.float32).reshape(-1, 3)
    Ta = (np.concatenate(T) if T else np.zeros((0, 3))).astype(np.uint32)
    return Pa, Ta


def pack_meshes(meshes: list[tuple[str, str, np.ndarray, np.ndarray]]) -> tuple[list[dict], bytes]:
    meta, blob = [], bytearray()
    for comp, solid, P, T in meshes:
        m = {"comp": comp, "solid": solid, "nv": int(len(P)), "nt": int(len(T)), "voff": len(blob)}
        blob += P.tobytes()
        m["ioff"] = len(blob)
        blob += T.tobytes()
        meta.append(m)
    return meta, bytes(blob)


def _base_solid(name: str) -> str:
    s = strip_accents(name).strip().upper()
    return s[2:] if s.startswith("S_") else s


def analyze(step_path: str | Path, case: dict, naming: dict, compute_area: bool = True,
            with_mesh: bool = True, deflection: float = 0.4) -> tuple[dict, bytes | None]:
    """Returns (report, mesh blob). The report is JSON serializable."""
    from .geometry.plan import boi_box, domain_box, frontal_area, global_bbox, wheel_axes
    from .geometry.step_reader import read_step

    rules = NamingRules.from_config(naming)
    solids = read_step(step_path)
    asg = [rules.assign(s.component, s.solid) for s in solids]
    y_sym = float(case["geometry"].get("symmetry_plane_y", 0.0))

    sel_group = {}
    all_sel = sorted({a.selection for a in asg if a.selection})
    for g, members in rules.group_selections(all_sel).items():
        for m in members:
            sel_group.setdefault(m, g)

    parts = []
    for s, a in zip(solids, asg):
        status = "bad" if a.error else ("def" if a.default else "ok")
        parts.append({
            "index": s.index, "component": s.component, "solid": s.solid, "family": a.family,
            "selection": a.selection, "group": sel_group.get(a.selection), "wall": a.wall,
            "rule": a.error or a.rule, "status": status, "bbox": [round(v, 3) for v in s.bbox],
            "kept": s.bbox[4] > y_sym + 1e-6,
        })

    # ------------------------------------------------------------ checks
    checks = []

    def check(cid, level, blocking, tpl, detail, **args):
        checks.append({"id": cid, "level": level, "blocking": blocking, "text": tpl.format(**args),
                       "tpl": tpl, "args": args, "detail": detail})

    bad = [p for p in parts if p["status"] == "bad"]
    check("assigned", "bad" if bad else "ok", True, "{n} of {total} solids with a zone",
          [f"{p['component']} / {p['solid']}: {p['rule']}" for p in bad], n=len(parts) - len(bad), total=len(parts))

    kept_sel = sorted({p["selection"] for p in parts if p["selection"] and p["kept"]})
    part_err = rules.check_partition(kept_sel)
    check("partition", "bad" if part_err else "ok", True, "Every zone in a single force group (Σ groups = total)",
          part_err)

    groups_present = {p["group"] for p in parts if p["group"] and p["kept"]}
    expected = list(rules.force_groups)
    missing = [g for g in expected if g not in groups_present]
    check("groups", "warn" if missing else "ok", False, "{n} of {total} force groups with parts",
          [f"empty: {g}" for g in missing], n=len(expected) - len(missing), total=len(expected))

    pair_err = []
    for p in parts:
        if not strip_accents(p["solid"]).strip().upper().startswith("S_"):
            continue
        twins = [o for o in parts if o["component"] == p["component"] and o is not p
                 and strip_accents(o["solid"]).strip().upper() == _base_solid(p["solid"])]
        if not twins:
            pair_err.append(f"{p['component']} / {p['solid']}: no twin {_base_solid(p['solid'])}")
        elif any(t["selection"] != p["selection"] for t in twins):
            pair_err.append(f"{p['component']} / {p['solid']}: in a different zone from its twin")
    check("pairs", "bad" if pair_err else "ok", True, "Symmetric S_ pairs in the same zone", pair_err)

    n_wheels = sum(1 for p in parts if p["wall"] == "rotating")
    check("wheels", "ok" if n_wheels == 4 else "warn", False, "{n} wheel solids (rotating wall)", [], n=n_wheels)

    defs = [p for p in parts if p["status"] == "def"]
    check("default", "warn" if defs else "ok", False, "{n} by default rule",
          [f"{p['component']} / {p['solid']} -> {p['selection']}" for p in defs], n=len(defs))

    # ------------------------------------------------------------ quantities
    g = global_bbox(solids)
    L = g.xmax - g.xmin
    U = float(case["flow"]["velocity"])
    derived = {"bbox": [g.xmin, g.ymin, g.zmin, g.xmax, g.ymax, g.zmax], "L_mm": L, "ground_z_mm": g.zmin,
               "domain": list(domain_box(g, L, case["domain"], y_sym).as_list()),
               "boi": {k: boi_box(g, L, case["boi"][k], float(case["boi"].get("overshoot", 5.0)), y_sym).as_list()
                       for k in ("near", "wake")},
               "wheels": {}}
    for fam, w in wheel_axes(solids, asg, y_sym).items():
        derived["wheels"][fam] = {"R_mm": w["radius"], "x_mm": w["axis_origin"][0], "z_mm": w["axis_origin"][2],
                                  "omega": U / (w["radius"] * MM)}
    if compute_area:
        derived["A_ref_m2"] = frontal_area(solids) * MM * MM

    blocked = any(c["blocking"] and c["level"] == "bad" for c in checks)
    report = {"step": Path(step_path).name, "sha256": sha256_file(step_path), "parts": parts,
              "checks": checks, "derived": derived, "blocked": blocked,
              "groups": list(rules.force_groups)}

    blob = None
    if with_mesh:
        meshes = []
        for s in solids:
            P, T = mesh_solid(s.shape, deflection)
            meshes.append((s.component, s.solid, P, T))
        meta, blob = pack_meshes(meshes)
        report["mesh"] = meta
    return report, blob


def assignment_json(report: dict) -> dict:
    """What is saved in the run (assignment.json): assignment with the STEP hash."""
    return {"step": report["step"], "sha256": report["sha256"],
            "parts": [{k: p[k] for k in ("component", "solid", "selection", "group", "wall", "rule", "status")}
                      for p in report["parts"]]}


def write_cache(folder: str | Path, report: dict, blob: bytes | None) -> None:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    if blob is not None:
        (folder / "mesh.bin").write_bytes(blob)
