"""Checks, without Fluent, that every settings path, command and argument the code uses
exists in Fluent 2025 R2 (settings_252 / datamodel_252 of ansys-fluent-core)."""
import json

import pytest

pytest.importorskip("ansys.fluent.core")

from fluent_mock import FakeMeshing, FakeSolver  # noqa: E402

from tunnelless import mesh, post, solve  # noqa: E402
from tunnelless.config import Config  # noqa: E402

CFG = Config.load()
PLAN = {
    "L": 2975.32, "A_ref": 1.015e6,
    "selections": ["ch_main", "fsw_rad", "fsw_w", "fw", "rsw_w"],
    "walls": {"ch_main": "stationary", "fsw_rad": "ground", "fsw_w": "rotating", "fw": "stationary",
              "rsw_w": "rotating"},
    "force_groups": {"fw": ["fw"], "ch_main": ["ch_main"], "fsw_wheel": ["fsw_rad", "fsw_w"], "rsw_wheel": ["rsw_w"]},
    "extra_reports": {},
    "wheels": {"fsw": {"radius": 260.35, "axis_origin": [0, 0, 260.35]},
               "rsw": {"radius": 260.35, "axis_origin": [-1540, 0, 260.35]}},
    "boi": {"near": {"size": 16}, "wake": {"size": 32}},
}
WALLS = ["ch_main", "fsw_rad", "fsw_w", "fw:1", "fw:2", "rsw_w", "ground", "top", "side"]


def fake_solver():
    return FakeSolver({
        "setup.boundary_conditions.wall": WALLS,
        "setup.boundary_conditions.velocity_inlet": ["inlet"],
        "setup.boundary_conditions.pressure_outlet": ["outlet"],
        "setup.boundary_conditions.symmetry": ["symmetry"],
    })


def test_solver_setup_paths(tmp_path):
    s = fake_solver()
    solve.run_solver(s, CFG.case, PLAN, tmp_path / "m.msh.h5", tmp_path)
    sets = {p for op, p, *_ in s.log if op == "set"}
    assert ".setup.models.viscous.k_omega_model" in sets
    assert any(p.endswith("rotation_axis_direction") for p in sets)
    assert ".setup.boundary_conditions.wall[fsw_rad].momentum.speed.value" in sets
    assert not any("wall[fsw_rad].momentum.rotation_speed" in p for p in sets)
    # reports: 3 per group + total
    creates = [x for x in s.log if x[0] == "create" and "report_definitions" in x[1]]
    assert len(creates) == 3 * (len(PLAN["force_groups"]) + 1)
    # autosave every 100 it in solve/autosave, deleted when the solve finishes well
    # by default all are kept (no max_files)
    assert ".file.auto_save.data_frequency" in sets and ".file.auto_save.retain_most_recent_files" in sets
    assert ".file.auto_save.max_files" not in sets
    assert not (tmp_path / solve.AUTOSAVE_DIR).exists()


def test_autosave_disabled(tmp_path):
    s = fake_solver()
    case = {**CFG.case, "solver": {**CFG.case["solver"], "autosave_every": 0}}
    (tmp_path / solve.AUTOSAVE_DIR).mkdir()            # leftover of a previous attempt
    assert solve.setup_autosave(s, case, tmp_path) is None
    assert not (tmp_path / solve.AUTOSAVE_DIR).exists()
    assert not any("auto_save" in p for op, p, *_ in s.log)


def test_zone_map_suffixes():
    zmap = solve.zone_map(fake_solver(), PLAN)
    assert zmap["fw"] == ["fw:1", "fw:2"]


def test_wheel_omega_auto():
    om = solve.wheel_omega(CFG.case, PLAN["wheels"]["fsw"])
    assert om == pytest.approx(15 / 0.26035)


def test_post_paths(tmp_path):
    s = fake_solver()
    cams = post.load_cameras(CFG.cameras_path())
    assert len(cams) == 20
    zmap = solve.zone_map(s, PLAN)
    imgs = post.run_post(s, CFG.post, cams[:2], zmap, tmp_path)
    assert len(imgs) == 2 * len(CFG.post["scenes"])


def test_mesh_workflow_arguments(tmp_path):
    m = FakeMeshing()
    plan = dict(PLAN, boi_growth_rate=1.2)
    mesh.run_mesh(m, tmp_path / "g.scdocx", plan, CFG.case, tmp_path / "mesh.msh.h5")
    adds = [x for x in m.workflow.log if x[0] == "add_child"]
    names = [x[2].get("BOIControlName") or x[2].get("BLControlName") for x in adds]
    assert "boi_near" in names and "boi_wake" in names and "car_bl" in names
    curv = [x[2] for x in adds if x[2].get("BOIExecution") == "Curvature"]
    labels = sorted(l for c in curv for l in c["BOIFaceLabelList"])
    assert labels == sorted(PLAN["selections"])  # every selection in exactly one curvature


def test_cameras_json_matches_fluent_inputs():
    data = json.loads(CFG.cameras_path().read_text(encoding="utf-8"))
    for c in data["cameras"]:
        assert set(c) >= {"name", "projection", "position", "target", "up_vector", "field", "resolution"}


def test_yplus_by_group_paths():
    from tunnelless import yplus

    s = fake_solver()
    zmap = solve.zone_map(s, PLAN)
    # area 1 m2 per zone except fsw_w (3 m2); mean y+ = 10 * (zone no.) to see the weighting
    zones = sorted({z for zs in zmap.values() for z in zs})
    area = {z: (3.0 if z == "fsw_w" else 1.0) for z in zones}
    avg = {z: 10.0 * (i + 1) for i, z in enumerate(zones)}
    s.query_values = {
        "get_area": lambda kw: {kw["surface_names"][0]: area[kw["surface_names"][0]]},
        "get_area_weighted_avg": lambda kw: avg[kw["surface_names"][0]],
        "get_facet_max": lambda kw: {"y-plus": {kw["surface_names"][0]: 2 * avg[kw["surface_names"][0]]}},
    }
    res = yplus.compute_yplus(s, PLAN, zmap)
    g = res["groups"]
    assert g["fw"]["area_m2"] == 2.0                       # fw:1 + fw:2
    assert g["fw"]["yplus_avg"] == (avg["fw:1"] + avg["fw:2"]) / 2
    w = g["fsw_wheel"]
    assert w["yplus_avg"] == (avg["fsw_rad"] * 1 + avg["fsw_w"] * 3) / 4
    assert w["yplus_max"] == 2 * max(avg["fsw_rad"], avg["fsw_w"])
    assert g["total"]["area_m2"] == sum(area.values())
    assert set(g) == {"fw", "ch_main", "fsw_wheel", "rsw_wheel", "total"}
