"""Generates a synthetic STEP with the team naming convention (for tests without E_V1).

Car made of boxes and cylinders: FW, RW, FL, CH (MAIN_CH, MORRO, PERCY_1, ROD_1 and a solid
with no recognised name -> default rule), FSW/RSW (W, S_W, RAD, S_RAD, ROD_1, S_ROD_1).
Axes: x nose, y left, z up; ground z = 0 (bottom face of RAD).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path


def _box(x0, y0, z0, x1, y1, z1):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()


def _wheel(x, y, R=260.0, w=200.0):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    y0 = y - w / 2 if y > 0 else y + w / 2
    d = gp_Dir(0, 1, 0) if y > 0 else gp_Dir(0, -1, 0)
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, y0, R), d), R, w).Shape()


def car(bad_names: bool = False) -> dict[str, list[tuple[str, object]]]:
    sw = lambda xc, pre: [  # noqa: E731
        ("W", _wheel(xc, 600)), ("S_W", _wheel(xc, -600)),
        ("RAD", _box(xc - 40, 560, 0, xc + 40, 640, 8)), ("S_RAD", _box(xc - 40, -640, 0, xc + 40, -560, 8)),
        ("ROD_1", _box(xc - 10, 150, 250, xc + 10, 500, 270)),
        ("S_ROD_1" if not (bad_names and pre == "RSW") else "S_ROD1b", _box(xc - 10, -500, 250, xc + 10, -150, 270)),
    ]
    return {
        "FW_V1": [("Boss-Extrude1", _box(600, -700, 40, 1000, 700, 120))],
        "RW_V1": [("Boss-Extrude1", _box(-1900, -500, 800, -1500, 500, 1080))],
        "FL_V1": [("Boss-Extrude1", _box(-1500, -500, 30, 300, 500, 60))],
        "CH_V1": [("MAIN_CH", _box(-1200, -250, 100, 300, 250, 600)), ("MORRO", _box(300, -150, 150, 900, 150, 400)),
                  ("PERCY_1", _box(-700, -150, 600, -300, 150, 900)), ("ROD_1", _box(-300, -10, 600, -280, 10, 800))],
        "CH_Pieza1": [("Boss-Extrude1", _box(-1300, -100, 100, -1200, 100, 300))],
        "FSW_V1": sw(0.0, "FSW"),
        ("RSW_V1" if not bad_names else "Rear_suspension"): sw(-1540.0, "RSW"),
    }


def write_step(path: str | Path, bad_names: bool = False) -> Path:
    from OCP.BRep import BRep_Builder
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_AsIs
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS_Compound
    from OCP.XCAFApp import XCAFApp_Application
    from OCP.XCAFDoc import XCAFDoc_DocumentTool

    app = XCAFApp_Application.GetApplication_s()
    doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    app.InitDocument(doc)
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    root = st.NewShape()
    TDataStd_Name.Set_s(root, TCollection_ExtendedString("Ensamblaje"))
    for comp, solids in car(bad_names).items():
        cmp = TopoDS_Compound()
        b = BRep_Builder()
        b.MakeCompound(cmp)
        for _, s in solids:
            b.Add(cmp, s)
        lab = st.AddShape(cmp, False, False)
        TDataStd_Name.Set_s(lab, TCollection_ExtendedString(comp))
        for name, s in solids:
            sub = st.AddSubShape(lab, s)
            TDataStd_Name.Set_s(sub, TCollection_ExtendedString(name))
        st.AddComponent(root, lab, TopLoc_Location())
    st.UpdateAssemblies()
    Interface_Static.SetCVal_s("write.step.schema", "AP214IS")
    Interface_Static.SetIVal_s("write.stepcaf.subshapes.name", 1)
    w = STEPCAFControl_Writer()
    w.SetNameMode(True)
    w.Transfer(doc, STEPControl_AsIs)
    path = Path(path)
    if w.Write(str(path)) != IFSelect_RetDone:
        raise RuntimeError("could not write the STEP")
    # The OCP writer leaves the MANIFOLD_SOLID_BREP name empty; SolidWorks writes the body
    # name there. They are filled in order (same order as components and solids).
    names = iter(n for sols in car(bad_names).values() for n, _ in sols)
    txt = path.read_text(encoding="latin-1")
    txt = re.sub(r"MANIFOLD_SOLID_BREP\(''", lambda m: f"MANIFOLD_SOLID_BREP('{next(names)}'", txt)
    path.write_text(txt, encoding="latin-1")
    return path


if __name__ == "__main__":
    write_step(sys.argv[1], bad_names=len(sys.argv) > 2)
