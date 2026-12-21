import numpy as np
import pytest

from tunnelless.config import Config
from tunnelless.results import compute, read_report_file

REPORT = '''"forces"
"Iteration" "fw-drag" "fw-lift" "fw-my" "rw-drag" "rw-lift" "rw-my" "total-drag" "total-lift" "total-my"
("Iteration" "fw-drag" "fw-lift" "fw-my" "rw-drag" "rw-lift" "rw-my" "total-drag" "total-lift" "total-my")
'''


def make_file(tmp_path, n=200):
    lines = [REPORT]
    for i in range(1, n + 1):
        fwd, fwl, fwm = 10.0, -100.0, 5.0
        rwd, rwl, rwm = 20.0, -200.0, -300.0
        osc = 1.0 * np.sin(i)
        lines.append(" ".join(str(x) for x in [i, fwd, fwl + osc, fwm, rwd, rwl, rwm,
                                                fwd + rwd, fwl + rwl + osc, fwm + rwm]))
    p = tmp_path / "forces.out"
    p.write_text("\n".join(lines) + "\n")
    return p


def test_parse_and_coefficients(tmp_path):
    cols = read_report_file(make_file(tmp_path))
    assert len(cols["Iteration"]) == 200
    case = Config.load().case
    plan = {"A_ref": 1.0e6, "force_groups": {"fw": ["fw"], "rw": ["rw"]}}  # 1 m2
    res = compute(cols, case, plan)
    q = 0.5 * 1.225 * 15 ** 2
    s = res["summary"]
    assert s["drag_N"] == pytest.approx(30.0)
    assert s["CD"] == pytest.approx(2 * 30.0 / q)            # factor 2: half car
    assert s["CL"] == pytest.approx(2 * -300.0 / q, rel=1e-3)
    # balance: 1 - My/(wb Fz) with wb = 1.54 m
    assert s["front_balance"] == pytest.approx(1 - (-295.0) / (1.54 * -300.0), rel=1e-3)
    assert abs(s["sum_check_lift_N"]) < 1e-9


def test_add_yplus_csv(tmp_path):
    import csv

    from tunnelless.results import add_yplus, write_results

    cols = read_report_file(make_file(tmp_path))
    plan = {"A_ref": 1.0e6, "force_groups": {"fw": ["fw"], "rw": ["rw"]}}
    yp = {"groups": {"fw": {"yplus_avg": 30.0, "yplus_max": 90.0}, "rw": {"yplus_avg": 50.0, "yplus_max": 120.0},
                     "total": {"yplus_avg": 43.0, "yplus_max": 120.0}}}
    res = add_yplus(compute(cols, Config.load().case, plan), yp)
    assert res["summary"]["yplus_avg"] == 43.0
    write_results(res, tmp_path)
    rows = {r["group"]: r for r in csv.DictReader(open(tmp_path / "forces_by_group.csv"))}
    assert float(rows["rw"]["yplus_avg"]) == 50.0
    assert float(rows["total"]["yplus_max"]) == 120.0
    assert add_yplus({"groups": {}, "summary": {}}, None) == {"groups": {}, "summary": {}}


def test_iterations_done(tmp_path):
    from tunnelless.solve import iterations_done

    rows = "\n".join(f"{i} {0.1 * i} {0.2 * i}" for i in range(1, 54))
    (tmp_path / "forces.out").write_text('"Convergence history of forces"\n'
                                         '"Iteration" "fw-drag" "fw-lift"\n' + rows + "\n")
    assert iterations_done(tmp_path) == 53
    assert iterations_done(tmp_path / "missing") is None
