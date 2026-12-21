import os
from pathlib import Path

import pytest

from tunnelless.config import Config
from tunnelless.geometry.plan import Box, boi_box, domain_box

CASE = Config.load().case
# E_V1 global bbox measured with OpenCascade (mm)
G = Box(-1950.35, -722.5, 0.0, 1024.97, 722.5, 1085.0)
L = G.xmax - G.xmin


def test_domain_from_global_bbox():
    d = domain_box(G, L, CASE["domain"])
    assert d.xmax == pytest.approx(G.xmax + 3 * L)    # upstream (+x, ahead of the nose)
    assert d.xmin == pytest.approx(G.xmin - 10 * L)   # downstream
    assert d.ymin == 0.0                              # symmetry
    assert d.ymax == pytest.approx(G.ymax + L)        # from the outer face of the wheel
    assert d.zmin == 0.0                              # ground = bottom face of RAD
    assert d.zmax == pytest.approx(G.zmax + L)        # from the highest point (RW endplate)


def test_boi_boxes():
    ov = CASE["boi"]["overshoot"]
    near = boi_box(G, L, CASE["boi"]["near"], ov)
    wake = boi_box(G, L, CASE["boi"]["wake"], ov)
    assert near.xmax == pytest.approx(G.xmax + 0.1 * L)
    assert near.xmin == pytest.approx(G.xmin - 0.1 * L)
    assert wake.xmax == pytest.approx(G.xmax + 0.5 * L)
    assert wake.xmin == pytest.approx(G.xmin - 4.0 * L)
    assert wake.ymax == pytest.approx(G.ymax + 0.2 * L)
    # they reach the ground and the symmetry (extended so as not to share faces)
    assert near.zmin == pytest.approx(-ov) and near.ymin == pytest.approx(-ov)


STEP = os.environ.get("TUNNELLESS_TEST_STEP")


@pytest.mark.skipif(not STEP or not Path(STEP).exists(), reason="set TUNNELLESS_TEST_STEP=path/E_V1.STEP")
def test_build_plan_e_v1():
    pytest.importorskip("OCP")
    from tunnelless.geometry.plan import build_plan

    cfg = Config.load()
    p = build_plan(STEP, cfg.case, cfg.naming, compute_area=True)
    assert len(p["solids"]) == 43
    assert p["L"] == pytest.approx(2975.32, abs=0.05)
    assert p["bbox"]["zmin"] == pytest.approx(0.0, abs=1e-3)
    assert p["wheels"]["fsw"]["radius"] == pytest.approx(260.35, abs=0.01)
    assert p["wheels"]["rsw"]["axis_origin"][0] == pytest.approx(-1540.0, abs=0.01)
    assert p["wheels"]["fsw"]["axis_origin"][2] == pytest.approx(260.35, abs=0.01)
    assert 0.9e6 < p["A_ref"] < 1.2e6
    assert set(p["force_groups"]) == {"fw", "rw", "fl", "ch_main", "ch_morro", "ch_percy", "ch_rods",
                                      "fsw_wheel", "fsw_rods", "rsw_wheel", "rsw_rods"}
