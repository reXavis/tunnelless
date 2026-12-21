"""STEP reading with OpenCascade (cadquery-ocp package): solids, names and bboxes.

Used in CPython, before SpaceClaim, so that all the logic (naming rules, global
bounding box, domain, BOIs, frontal area, wheel axes) can be tested without Ansys.
SpaceClaim only executes the resulting plan.

Notes verified with E_V1.STEP (SolidWorks 2026, AP214):
  - XCAF gives the product (component) name but not the solid name. Solid names are
    taken from the STEP text (MANIFOLD_SOLID_BREP) per product representation; their
    order matches TopExp over the part solid.
  - OCP 8: FindAttribute(TDataStd_Name) segfaults if the attribute does not exist, so it
    is checked first with IsAttribute.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


@dataclass
class Solid:
    index: int
    component: str
    solid: str
    bbox: tuple[float, float, float, float, float, float]  # xmin, ymin, zmin, xmax, ymax, zmax
    shape: object = field(repr=False, default=None)

    @property
    def center(self) -> tuple[float, float, float]:
        b = self.bbox
        return ((b[0] + b[3]) / 2, (b[1] + b[4]) / 2, (b[2] + b[5]) / 2)


# ---------------------------------------------------------------------- names (text)
_ENT = re.compile(r"#(\d+)\s*=\s*([A-Z_0-9]+)\s*\((.*?)\)\s*;\s*(?=#|ENDSEC)", re.S)


def _decode_step_string(s: str) -> str:
    def x2(m):
        h = m.group(1)
        return "".join(chr(int(h[i:i + 4], 16)) for i in range(0, len(h), 4))
    s = re.sub(r"\\X2\\([0-9A-Fa-f]+)\\X0\\", x2, s)
    s = re.sub(r"\\X\\([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), s)
    return s.replace("''", "'")


def solid_names_by_product(step_text: str) -> dict[str, list[str]]:
    """Product -> ordered list of MANIFOLD_SOLID_BREP names."""
    ents: dict[int, tuple[str, str]] = {}
    for m in _ENT.finditer(step_text):
        ents[int(m.group(1))] = (m.group(2), m.group(3))

    def refs(s):
        return [int(x) for x in re.findall(r"#(\d+)", s)]

    def name_of(i):
        m = re.match(r"\s*'((?:[^']|'')*)'", ents[i][1])
        return _decode_step_string(m.group(1)) if m else ""

    pd2prod = {}
    for i, (t, a) in ents.items():
        if t == "PRODUCT_DEFINITION":
            form = refs(a)[0]
            prod = refs(ents[form][1])[0]
            pd2prod[i] = name_of(prod)
    pds2pd = {i: refs(a)[0] for i, (t, a) in ents.items() if t == "PRODUCT_DEFINITION_SHAPE"}
    rep2prod: dict[int, str] = {}
    for i, (t, a) in ents.items():
        if t == "SHAPE_DEFINITION_REPRESENTATION":
            pds, rep = refs(a)[:2]
            if pds2pd.get(pds) in pd2prod:
                rep2prod[rep] = pd2prod[pds2pd[pds]]
    for _ in range(5):
        for i, (t, a) in ents.items():
            if t == "SHAPE_REPRESENTATION_RELATIONSHIP":
                r1, r2 = refs(a)[:2]
                if r1 in rep2prod:
                    rep2prod.setdefault(r2, rep2prod[r1])
                if r2 in rep2prod:
                    rep2prod.setdefault(r1, rep2prod[r2])
    out: dict[str, list[str]] = {}
    for rep, prod in rep2prod.items():
        if rep not in ents:
            continue
        names = [name_of(r) for r in refs(ents[rep][1]) if ents.get(r, ("",))[0] == "MANIFOLD_SOLID_BREP"]
        if names:
            out.setdefault(prod, []).extend(names)
    return out


# ---------------------------------------------------------------------- geometry (OCP)
def read_step(path: str | Path) -> list[Solid]:
    """Returns every STEP solid in global coordinates (STEP units)."""
    from OCP.BRepBndLib import BRepBndLib
    from OCP.Bnd import Bnd_Box
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDF import TDF_Label
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.XCAFApp import XCAFApp_Application
    from OCP.XCAFDoc import XCAFDoc_DocumentTool
    from OCP.collections import Sequence_TDF_Label

    path = Path(path)
    names = solid_names_by_product(path.read_text(encoding="latin-1"))

    app = XCAFApp_Application.GetApplication_s()
    doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    app.InitDocument(doc)
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    if reader.ReadFile(str(path)) != IFSelect_RetDone:
        raise RuntimeError(f"could not read the STEP {path}")
    reader.Transfer(doc)
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())

    def label_name(lab) -> str:
        if lab.IsNull() or not lab.IsAttribute(TDataStd_Name.GetID_s()):
            return ""
        a = TDataStd_Name()
        if lab.FindAttribute(TDataStd_Name.GetID_s(), a):
            return a.Get().ToExtString()
        return ""

    solids: list[Solid] = []

    def walk(lab, loc, comp):
        if st.IsReference_s(lab):
            ref = TDF_Label()
            st.GetReferredShape_s(lab, ref)
            walk(ref, loc.Multiplied(st.GetLocation_s(lab)), label_name(ref))
            return
        if st.IsAssembly_s(lab):
            seq = Sequence_TDF_Label()
            st.GetComponents_s(lab, seq)
            for i in range(1, seq.Length() + 1):
                walk(seq.Value(i), loc, comp)
            return
        comp = comp or label_name(lab)
        shape = st.GetShape_s(lab)
        lst = names.get(comp, [])
        ex = TopExp_Explorer(shape, TopAbs_SOLID)
        k = 0
        while ex.More():
            s = ex.Current().Moved(loc)
            box = Bnd_Box()
            BRepBndLib.AddOptimal_s(s, box, False, False)
            pmin, pmax = box.CornerMin(), box.CornerMax()
            xmin, ymin, zmin = pmin.X(), pmin.Y(), pmin.Z()
            xmax, ymax, zmax = pmax.X(), pmax.Y(), pmax.Z()
            sname = lst[k] if k < len(lst) else f"solid{k + 1}"
            solids.append(Solid(len(solids), comp, sname, (xmin, ymin, zmin, xmax, ymax, zmax), s))
            k += 1
            ex.Next()

    free = Sequence_TDF_Label()
    st.GetFreeShapes(free)
    for i in range(1, free.Length() + 1):
        walk(free.Value(i), TopLoc_Location(), "")
    if not solids:
        raise RuntimeError(f"the STEP {path} contains no solids")
    return solids


def triangles(shape, deflection: float = 0.5) -> np.ndarray:
    """Triangulation of a solid: array (n, 3, 3) in global coordinates."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS

    BRepMesh_IncrementalMesh(shape, deflection, False, 0.3, True)
    out = []
    fx = TopExp_Explorer(shape, TopAbs_FACE)
    while fx.More():
        f = TopoDS.Face(fx.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(f, loc)
        if tri is not None:
            tr = loc.Transformation()
            pts = np.array([[p.X(), p.Y(), p.Z()] for p in
                            (tri.Node(i).Transformed(tr) for i in range(1, tri.NbNodes() + 1))])
            idx = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles() + 1)]) - 1
            out.append(pts[idx])
        fx.Next()
    return np.concatenate(out) if out else np.zeros((0, 3, 3))
