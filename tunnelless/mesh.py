"""Stage 2: mesh with Fluent Meshing (Watertight Geometry, PyFluent "legacy" API).

For Fluent 2025 R2 PyFluent uses the classic workflow API (TaskObject[...]); the new
API (meshing_workflow) only exists from 26R1. Verified on Fluent 2025 R2 with E_V1
(18 Dec 2026).

Units: mm (LengthUnit = "mm").
"""
from __future__ import annotations

import fnmatch
import logging
from pathlib import Path

from .fluent_utils import write_fresh

log = logging.getLogger("tunnelless.mesh")

# Do not use "only fluid regions with no voids": with that option Fluent fills every closed
# region as fluid, and an isolated car body (E_V1: an RSW bar touching nothing) leaves a
# closed cavity in the fluid -> zone fluid_1 and a two-sided wall rsw_rods:n.
SETUP_TYPE = "The geometry consists of both fluid and solid regions and/or voids"


def launch_meshing(case: dict, workdir: Path):
    import ansys.fluent.core as pyfluent

    from .fluent_utils import apply_ansys_root

    apply_ansys_root(case)
    s = case["solver"]
    return pyfluent.launch_fluent(
        mode=pyfluent.FluentMode.MESHING,
        precision=s.get("precision", "double"),
        processor_count=int(s.get("processes", 8)),
        product_version=case.get("tools", {}).get("fluent_version"),
        ui_mode=pyfluent.UIMode.NO_GUI_OR_GRAPHICS,
        cwd=str(workdir),
    )


def curvature_controls(case: dict, selections: list[str]) -> list[dict]:
    """One curvature local sizing per case.yaml rule; the first matching rule wins."""
    rules = case["mesh"].get("curvature", [])
    assigned: dict[int, list[str]] = {}
    for sel in selections:
        for i, r in enumerate(rules):
            if any(fnmatch.fnmatchcase(sel, p) for p in r["selections"]):
                assigned.setdefault(i, []).append(sel)
                break
    out = []
    for i, sels in sorted(assigned.items()):
        r = rules[i]
        out.append({"name": f"curv_{i}", "labels": sels, "min": r["min"], "max": r["max"]})
    return out


def fix_regions(task) -> None:
    """A single fluid region: the one called 'fluid' (or the first); the rest, dead."""
    try:
        args = dict(task.Arguments())
    except Exception as e:  # noqa: BLE001
        log.warning("Could not read the Update Regions arguments: %s", e)
        return
    names = list(args.get("OldRegionNameList") or args.get("RegionNameList") or [])
    types = list(args.get("OldRegionTypeList") or args.get("RegionTypeList") or [])
    log.info("Regions according to Fluent: %s", list(zip(names, types)))
    fluids = [n for n, t in zip(names, types) if str(t).lower() == "fluid"]
    if len(fluids) <= 1:
        return
    keep = "fluid" if "fluid" in fluids else fluids[0]
    new_types = ["dead" if (str(t).lower() == "fluid" and n != keep) else t for n, t in zip(names, types)]
    log.warning("Several fluid regions %s: keeping '%s' and setting the rest to dead", fluids, keep)
    task.Arguments = {"OldRegionNameList": names, "OldRegionTypeList": types,
                      "RegionNameList": names, "RegionTypeList": new_types}


def run_mesh(meshing, geometry_file: Path, plan: dict, case: dict, out_mesh: Path) -> Path:
    wf = meshing.workflow
    m = case["mesh"]
    wf.InitializeWorkflow(WorkflowType="Watertight Geometry")
    T = wf.TaskObject

    log.info("Importing geometry %s", geometry_file)
    T["Import Geometry"].Arguments = {"FileName": str(geometry_file), "LengthUnit": "mm"}
    T["Import Geometry"].Execute()

    # --- local sizing: BOIs
    loc = T["Add Local Sizing"]
    for name, b in plan["boi"].items():
        label = f"boi_{name}"
        loc.Arguments = {
            "AddChild": "yes",
            "BOIControlName": label,
            "BOIExecution": "Body Of Influence",
            "BOIFaceLabelList": [label],
            "BOISize": float(b["size"]),
            "BOIGrowthRate": float(plan.get("boi_growth_rate", 1.2)),
        }
        loc.AddChildAndUpdate(DeferUpdate=False)
        log.info("BOI %s: %s mm", label, b["size"])

    # --- local sizing: curvature per group of selections
    angle = float(m["surface"]["curvature_normal_angle"])
    for c in curvature_controls(case, plan["selections"]):
        loc.Arguments = {
            "AddChild": "yes",
            "BOIControlName": c["name"],
            "BOIExecution": "Curvature",
            "BOIFaceLabelList": c["labels"],
            "BOIMinSize": float(c["min"]),
            "BOIMaxSize": float(c["max"]),
            "BOICurvatureNormalAngle": angle,
            "BOIGrowthRate": float(m["surface"].get("growth_rate", 1.2)),
        }
        loc.AddChildAndUpdate(DeferUpdate=False)
        log.info("Curvature %s: %s  [%s, %s] mm", c["name"], c["labels"], c["min"], c["max"])

    # --- surface mesh
    T["Generate the Surface Mesh"].Arguments = {
        "CFDSurfaceMeshControls": {
            "MinSize": float(m["surface"]["min"]),
            "MaxSize": float(m["surface"]["max"]),
            "CurvatureNormalAngle": angle,
            "GrowthRate": float(m["surface"].get("growth_rate", 1.2)),
            "CellsPerGap": float(m["surface"].get("cells_per_gap", 1)),
        }
    }
    T["Generate the Surface Mesh"].Execute()

    # --- describe geometry: the fluid is already domain - car; closed cavities
    # (isolated bodies) must remain voids, not fluid
    T["Describe Geometry"].UpdateChildTasks(SetupTypeChanged=False)
    T["Describe Geometry"].Arguments = {"SetupType": SETUP_TYPE, "CappingRequired": "No",
                                        "InvokeShareTopology": "No", "WallToInternal": "No"}
    T["Describe Geometry"].UpdateChildTasks(SetupTypeChanged=True)
    T["Describe Geometry"].Execute()

    # Boundary types are set in the solver (set_zone_type), which is more robust;
    # here the task runs with what Fluent infers from the names.
    T["Update Boundaries"].Execute()
    fix_regions(T["Update Regions"])
    T["Update Regions"].Execute()

    # --- boundary layer only on the car surfaces
    bl = m["boundary_layer"]
    T["Add Boundary Layers"].Arguments = {
        "AddChild": "yes",
        "BLControlName": "car_bl",
        "OffsetMethodType": bl.get("method", "last-ratio"),
        "NumberOfLayers": int(bl["layers"]),
        "FirstHeight": float(bl["first_height"]),
        "TransitionRatio": float(bl["transition_ratio"]),
        "FaceScope": {"GrowOn": "selected-labels"},
        "BlLabelList": list(plan["selections"]),
    }
    T["Add Boundary Layers"].AddChildAndUpdate(DeferUpdate=False)

    # --- volume
    v = m["volume"]
    T["Generate the Volume Mesh"].Arguments = {
        "VolumeFill": v.get("fill", "poly-hexcore"),
        "VolumeFillControls": {"HexMaxCellLength": float(v["max"]), "TetPolyMaxCellLength": float(v["max"])},
    }
    T["Generate the Volume Mesh"].Execute()

    meshing.tui.mesh.check_mesh()
    out_mesh = Path(out_mesh)
    # If the file exists, the TUI asks whether to overwrite and in batch writes nothing
    # (and raises no error): write_fresh deletes it first and checks afterwards.
    write_fresh(meshing.tui.file.write_mesh, out_mesh)
    log.info("Mesh written to %s (%.0f MB)", out_mesh, out_mesh.stat().st_size / 2**20)
    return out_mesh
