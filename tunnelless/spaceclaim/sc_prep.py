# -*- coding: utf-8 -*-
# SpaceClaim script (IronPython 2.7). NOT imported from CPython: SpaceClaim executes it
# in batch mode (see tunnelless/spaceclaim/runner.py).
#
# Input (ScriptArgs): path to sc_job.json with
#   {"plan": ".../geometry_plan.json", "out": ".../geometry.scdocx", "log": ".../sc_log.txt",
#    "report": ".../sc_report.json", "pmdb": ".../geometry.pmdb" (optional)}
#
# What it does (phase 0):
#   1. Opens the STEP and matches every body with a plan solid by position (bounding box
#      center), so it does not depend on how SpaceClaim names the components.
#   2. Creates the domain box (y >= 0, already cut by the symmetry) and the BOIs.
#   3. Fluid = domain - every car body (those at y < 0 do not cut).
#   4. Classifies every fluid face: boundary faces by their plane (inlet, outlet,
#      ground, top, side, symmetry) and car faces by which original body contains a
#      point offset a small distance along the normal.
#   5. Creates one named selection per car selection, per domain face and per BOI.
#   6. Deletes the car bodies and the auxiliary box and saves .scdocx and .pmdb.
#      Fluent Meshing imports the .pmdb (Ansys part manager database): reading .scdocx
#      needs Fluent's CAD reader, which launches Discovery and fails from the Windows
#      service (and often interactively too). The .pmdb is written with
#      Workbench.Fluent.ExportPMDB (the command SpaceClaim records for Save As .pmdb).
#
# STATUS: verified with SpaceClaim 2025 R2 (/ScriptAPI=252): E_V1.STEP on 2026-12-17
# (STEP opening, matching of 43 bodies, subtraction with Body.Subtract, classification of
# 287 faces and named selections with their name) and E_V2 from the Windows service on
# 2026-12-20 (.pmdb export). Calls with alternatives still log which one worked.

import json
import math
import os
import sys
import traceback

LOG = []
_log_path = [None]


def log(msg):
    LOG.append(msg)
    try:
        print(msg)
    except Exception:
        pass
    if _log_path[0]:
        f = open(_log_path[0], "a")
        f.write(msg.encode("utf-8") if isinstance(msg, unicode) else msg)
        f.write("\n")
        f.close()


def attempt(label, *funcs):
    """Tries API alternatives in order; returns the first result without an exception."""
    errs = []
    for i, fn in enumerate(funcs):
        try:
            r = fn()
            if i > 0:
                log("  [api] %s: alternative %d worked (before: %s)" % (label, i + 1, " | ".join(errs)))
            return r
        except Exception as e:
            errs.append("%d: %s" % (i + 1, e))
    raise RuntimeError("%s: no API alternative worked -> %s" % (label, " | ".join(errs)))


# ---------------------------------------------------------------- geometric utilities
M2MM = 1000.0


def bbox_mm(shape):
    b = shape.GetBoundingBox(Matrix.Identity)
    p, q = b.MinCorner, b.MaxCorner
    return [p.X * M2MM, p.Y * M2MM, p.Z * M2MM, q.X * M2MM, q.Y * M2MM, q.Z * M2MM]


def center(bb):
    return [(bb[0] + bb[3]) / 2.0, (bb[1] + bb[4]) / 2.0, (bb[2] + bb[5]) / 2.0]


def dist(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def pt(x, y, z):
    return Point.Create(MM(x), MM(y), MM(z))


def all_bodies():
    root = GetRootPart()

    def recursive(part, acc):
        for b in part.Bodies:
            acc.append(b)
        for c in part.Components:
            recursive(c.Content, acc)
        return acc

    return list(attempt("list bodies", lambda: root.GetAllBodies(), lambda: recursive(root, [])))


def body_name(b):
    return attempt("body name", lambda: b.GetName(), lambda: b.Name)


def rename(obj, name):
    attempt("rename", lambda: obj.SetName(name),
            lambda: RenameObject.Execute(Selection.Create(obj), name))


def make_box(bx, name):
    p1 = pt(bx["xmin"], bx["ymin"], bx["zmin"])
    p2 = pt(bx["xmax"], bx["ymax"], bx["zmax"])
    res = attempt("create box " + name,
                  lambda: BlockBody.Create(p1, p2, ExtrudeType.ForceIndependent),
                  lambda: BlockBody.Create(p1, p2))
    body = res.CreatedBody
    rename(body, name)
    return body


# ---------------------------------------------------------------- steps
def match_bodies(plan):
    """SpaceClaim body -> plan entry, by bbox center (and name if it matches)."""
    bodies = all_bodies()
    log("Bodies in SpaceClaim: %d, solids in the plan: %d" % (len(bodies), len(plan["solids"])))
    if len(bodies) != len(plan["solids"]):
        log("WARNING: the number of bodies does not match the plan")
    pairs = []
    for b in bodies:
        bb = bbox_mm(b.Shape)
        c = center(bb)
        nm = body_name(b)
        for s in plan["solids"]:
            d = dist(c, s["center"])
            # slight penalty if the name does not match (two solids with the same center)
            pen = 0.0 if nm == s["solid"] else 0.5
            pairs.append((d + pen, b, bb, nm, s))
    pairs.sort(key=lambda t: t[0])
    used_b, used_s, out = set(), set(), []
    for d, b, bb, nm, s in pairs:
        if id(b) in used_b or s["index"] in used_s:
            continue
        diag = dist(s["bbox"][:3], s["bbox"][3:])
        tol = max(2.0, 0.01 * diag)
        if d > tol + 0.5:
            continue
        used_b.add(id(b))
        used_s.add(s["index"])
        out.append((b, s))
    missing = [s for s in plan["solids"] if s["index"] not in used_s]
    if missing:
        raise RuntimeError("Plan solids without a body in SpaceClaim: " +
                           ", ".join("%s|%s" % (s["component"], s["solid"]) for s in missing))
    extra = len(bodies) - len(out)
    if extra:
        raise RuntimeError("%d SpaceClaim bodies do not match the plan" % extra)
    log("Matched %d bodies" % len(out))
    return out


def world_copy(body):
    """Copy of the modeler body (Body) in global coordinates.

    body can be a scripting IDesignBody (STEP bodies, inside components with a
    transformation) or a master DesignBody (boxes created with BlockBody, already global)."""
    if not hasattr(body, "TransformToMaster"):
        return body.Shape.Copy()
    t = body.GetMaster().Shape.Copy()
    t.Transform(body.TransformToMaster.Inverse)
    return t


def subtract(domain_body, car_bodies):
    """Fluid = domain - car.

    First with the modeler API (Body.Subtract on copies in global coordinates):
    in E_V1, Combine.Intersect(SubtractFromTarget) gives "Error al intersecar los cuerpos"
    (error intersecting the bodies) with an isolated RSW bar and, with all the tools at
    once, leaves its inside as an internal fluid region (Fluent: zone fluid_1 + two-sided
    wall rsw_rods:165). Combine remains as the alternative. The car bodies are not modified."""
    from System import Array
    dbb = bbox_mm(domain_body.Shape)
    tools = []
    for b in car_bodies:  # only those touching the domain (those at y < 0 do not cut)
        bb = bbox_mm(b.Shape)
        if all(bb[i] <= dbb[i + 3] and bb[i + 3] >= dbb[i] for i in range(3)):
            tools.append(b)
    log("Subtracting %d car bodies from the domain" % len(tools))

    def with_modeler():
        target = world_copy(domain_body)
        failed = []
        for b in tools:
            try:
                target.Subtract(Array[Body]([world_copy(b)]))
            except Exception as e:
                failed.append("%s (%s)" % (body_name(b), e))
        if failed:
            raise RuntimeError("Body.Subtract failed with: %s" % "; ".join(failed))
        if target.PieceCount > 1:
            pieces = sorted(list(target.SeparatePieces()), key=lambda p: -p.Volume)
            log("WARNING: the subtraction left %d pieces; keeping the largest and discarding the rest "
                "(voids closed by the car, volumes m3: %s)"
                % (len(pieces), [round(p.Volume, 9) for p in pieces]))
            target = pieces[0]
        log("Fluid (modeler): vol %.6f m3, closed %s, manifold %s"
            % (target.Volume, target.IsClosed, target.IsManifold))
        if not (target.IsClosed and target.IsManifold):
            raise RuntimeError("the fluid is not a closed, manifold solid")
        root = GetRootPart()
        attempt("create fluid body",
                lambda: DesignBody.Create(root.GetMaster(), "fluid", target),
                lambda: DesignBody.Create(root, "fluid", target))
        Delete.Execute(Selection.Create(domain_body))
        return [b for b in all_bodies() if body_name(b) == "fluid"][0]

    def with_combine():
        opts = MakeSolidsOptions()
        opts.SubtractFromTarget = True
        opts.KeepCutter = True
        Combine.Intersect(BodySelection.Create(domain_body), BodySelection.Create(tools), opts)
        parts = domain_parts()
        if len(parts) > 1:
            log("WARNING: the subtraction left %d regions; keeping the largest (volumes m3: %s)"
                % (len(parts), [round(b.Shape.Volume, 9) for b in parts]))
            Delete.Execute(Selection.Create(parts[1:]))
        fluid = domain_parts()[0]
        rename(fluid, "fluid")
        return fluid

    return attempt("subtract car from domain", with_modeler, with_combine)


def domain_parts():
    """'domain_box' bodies (the fluid under construction), from largest to smallest volume."""
    cands = [b for b in all_bodies() if body_name(b) == "domain_box"]
    if not cands:
        raise RuntimeError("No 'domain_box' body left")
    cands.sort(key=lambda b: -b.Shape.Volume)
    return cands


def internal_faces(fluid, eps_mm):
    """Faces with fluid on both sides (internal regions that Fluent would split into another
    cell zone with a two-sided wall). Returns the centers in mm."""
    fs = fluid.Shape
    out = []
    for f in fluid.Faces:
        p, probes = face_probe_points(f.Shape, eps_mm)
        if len(probes) == 2 and all(fs.ContainsPoint(q) for q in probes):
            out.append([p.X * M2MM, p.Y * M2MM, p.Z * M2MM])
    return out


def face_probe_points(face, eps):
    """Point on the face and two points at +-eps along the normal (in meters)."""
    bb = face.GetBoundingBox(Matrix.Identity)
    c = Point.Create((bb.MinCorner.X + bb.MaxCorner.X) / 2, (bb.MinCorner.Y + bb.MaxCorner.Y) / 2,
                     (bb.MinCorner.Z + bb.MaxCorner.Z) / 2)
    ev = face.ProjectPoint(c)
    p = ev.Point
    try:
        n = ev.Normal
        dirs = [(n.X, n.Y, n.Z), (-n.X, -n.Y, -n.Z)]
    except Exception:
        dirs = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]
    e = eps / M2MM
    return p, [Point.Create(p.X + e * d[0], p.Y + e * d[1], p.Z + e * d[2]) for d in dirs]


def classify_faces(fluid, matched, plan, eps_mm):
    dom = plan["domain"]
    # GetBoundingBox is not tight: in 25R2 it adds ~2.5e-3 mm (plane y = 0 -> y in [-0.0025, 0.0025])
    tol = 1e-2  # mm
    planes = {
        "inlet": (0, dom["xmax"]), "outlet": (0, dom["xmin"]),
        "symmetry": (1, dom["ymin"]), "side": (1, dom["ymax"]),
        "ground": (2, dom["zmin"]), "top": (2, dom["zmax"]),
    }
    groups = {}
    unassigned = []
    car = [(b.Shape, bbox_mm(b.Shape), s) for b, s in matched if s["kept"]]
    for f in fluid.Faces:
        shp = f.Shape
        fb = bbox_mm(shp)
        sel = None
        for name, (ax, val) in planes.items():
            if abs(fb[ax] - val) < tol and abs(fb[ax + 3] - val) < tol:
                sel = name
                break
        if sel is None:
            p, probes = face_probe_points(shp, eps_mm)
            pm = [p.X * M2MM, p.Y * M2MM, p.Z * M2MM]
            hits = []
            for cshape, cbb, s in car:
                if not all(cbb[i] - 1.0 <= pm[i] <= cbb[i + 3] + 1.0 for i in range(3)):
                    continue
                if any(cshape.ContainsPoint(q) for q in probes):
                    vol = (cbb[3] - cbb[0]) * (cbb[4] - cbb[1]) * (cbb[5] - cbb[2])
                    hits.append((vol, s["selection"]))
            if hits:
                hits.sort()
                sel = hits[0][1]
            else:
                unassigned.append(pm + fb)  # projected point + face bbox
                continue
        groups.setdefault(sel, []).append(f)
    return groups, unassigned


def named_selection(name, objs):
    sel = Selection.Create(objs)
    res = attempt("named selection " + name,
                  lambda: NamedSelection.Create(sel, Selection.Empty(), name),
                  lambda: NamedSelection.Create(sel, Selection.Empty()))
    try:
        old = res.CreatedNamedSelection.GetName()
    except Exception:
        old = name
    if old != name:
        attempt("rename named selection", lambda: NamedSelection.Rename(old, name))


def _ascii(o):
    """IronPython json fails with non-ASCII text (accents in names): it is sanitised."""
    if isinstance(o, dict):
        return dict((_ascii(k), _ascii(v)) for k, v in o.items())
    if isinstance(o, (list, tuple)):
        return [_ascii(v) for v in o]
    if isinstance(o, basestring):
        return u"".join(c if ord(c) < 128 else u"?" for c in o)
    return o


def write_report(path, report):
    """sc_report.json always readable: if serialization fails the minimum is written."""
    try:
        txt = json.dumps(_ascii(report), indent=1, ensure_ascii=True)
    except Exception as e:
        txt = json.dumps({"ok": False, "error": "could not serialize the report: %r | original error: %r"
                          % (e, report.get("error"))}, ensure_ascii=True)
    if isinstance(txt, unicode):
        txt = txt.encode("ascii", "replace")
    f = open(path, "wb")
    f.write(txt)
    f.close()


def main(job_path):
    job = json.load(open(job_path))
    _log_path[0] = job.get("log")
    if _log_path[0] and os.path.exists(_log_path[0]):
        os.remove(_log_path[0])
    plan = json.load(open(job["plan"]))
    report = {"ok": False}
    try:
        log("Opening STEP " + plan["step"])
        attempt("open STEP", lambda: DocumentOpen.Execute(plan["step"]),
                lambda: DocumentOpen.Execute(plan["step"], ImportOptions.Create()))
        matched = match_bodies(plan)

        domain = make_box(plan["domain"], "domain_box")
        bois = {k: make_box(v, "boi_" + k) for k, v in plan["boi"].items()}

        fluid = subtract(domain, [b for b, s in matched])
        # Diagnostics only: ContainsPoint gives false positives on very thin edges (floor
        # trailing edge in E_V1). The reliable check is a single cell zone in the mesh.
        inner = internal_faces(fluid, job.get("probe_eps_mm", 0.05))
        report["internal_faces"] = inner
        for pm in inner:
            log("  WARNING possible internal face (fluid on both sides), point [mm]: %.2f %.2f %.2f"
                % tuple(pm))
        groups, unassigned = classify_faces(fluid, matched, plan, job.get("probe_eps_mm", 0.05))
        report["faces_per_selection"] = dict((k, len(v)) for k, v in groups.items())
        report["unassigned_faces"] = unassigned
        log("Faces per selection: %s" % report["faces_per_selection"])
        for pm in unassigned:
            log("  unassigned face, point [mm]: %.3f %.3f %.3f  bbox: %s"
                % (pm[0], pm[1], pm[2], ["%.4f" % v for v in pm[3:]]))
        if unassigned:
            raise RuntimeError("%d unassigned fluid faces (centers in mm in sc_report.json)"
                               % len(unassigned))
        missing = [s for s in plan["selections"] + plan["domain_faces"] if s not in groups]
        if missing:
            raise RuntimeError("Selections without any face: %s" % missing)

        for name in sorted(groups):
            named_selection(name, groups[name])
        for k, b in bois.items():
            named_selection("boi_" + k, list(b.Faces))

        # domain_box no longer exists (or it is the fluid, with Combine): only the car is deleted
        Delete.Execute(Selection.Create([b for b, s in matched]))
        attempt("save", lambda: DocumentSave.Execute(job["out"]),
                lambda: DocumentSave.Execute(job["out"], ExportOptions.Create()))
        log("Saved " + job["out"])
        pmdb = job.get("pmdb")
        if pmdb:
            # Command recorded by SpaceClaim 252 for Save As .pmdb. DocumentSave with
            # a .pmdb extension raises nothing but writes nothing (tried 20 Dec 2026).
            Workbench.Fluent.ExportPMDB(pmdb)
            if not os.path.exists(pmdb):
                raise RuntimeError("Workbench.Fluent.ExportPMDB did not write " + pmdb)
            log("Saved " + pmdb)
        report["ok"] = True
    except Exception as e:
        report["error"] = unicode(e)
        report["traceback"] = traceback.format_exc()
        log("ERROR: " + str(e))
        log(report["traceback"])
    finally:
        report["log"] = LOG
        write_report(job["report"], report)


# SpaceClaim exposes the /ScriptArgs arguments in the global variable "args".
try:
    _job = args[0]
except NameError:
    _job = os.environ.get("TUNNELLESS_SC_JOB")
main(_job)
