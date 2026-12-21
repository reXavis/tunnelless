from tunnelless.config import Config
from tunnelless.naming import NamingRules, normalize_component

# (component, solid) as they come out of E_V1.STEP (SolidWorks 2026, AP214; Spanish SolidWorks names)
E_V1 = [
    ("CH_V1_Predeterminado<Como mecanizada>", "MORRO", "ch_morro"),
    ("CH_V1_Predeterminado<Como mecanizada>", "MAIN_CH", "ch_main"),
    ("CH_V1_Predeterminado<Como mecanizada>", "ROD_7", "ch_rods"),
    ("CH_V1_Predeterminado<Como mecanizada>", "PERCY_2", "ch_percy"),
    ("FL_V2", "Combinar1", "fl"),
    ("FSW_V1", "W", "fsw_w"),
    ("FSW_V1", "S_W", "fsw_w"),
    ("FSW_V1", "RAD", "fsw_rad"),
    ("FSW_V1", "S_RAD", "fsw_rad"),
    ("FSW_V1", "S_ROD_2", "fsw_rods"),
    ("RSW_V1", "ROD_5", "rsw_rods"),
    ("RSW_V1", "S_W", "rsw_w"),
    ("CH_Pieza1", "Saliente-Extruir1", "ch_main"),
    ("CH_Pieza2", "Saliente-Extruir1", "ch_main"),
    ("FW_V2_Central", "Redondeo1mm", "fw"),
    ("SimetríaFW_V2_Central", "<FW_V2_Central>-<Redondeo1mm>", "fw"),
    ("RW_V3_Largo", "Redondeo3", "rw"),
]


def rules(**over):
    cfg = Config.load()
    n = dict(cfg.naming)
    n.update(over)
    return NamingRules.from_config(n)


def test_e_v1_assignments():
    r = rules()
    for comp, solid, sel in E_V1:
        a = r.assign(comp, solid)
        assert a.ok, a.error
        assert a.selection == sel, (comp, solid, a.selection)


def test_wall_types():
    r = rules()
    assert r.assign("FSW_V1", "W").wall == "rotating"
    assert r.assign("RSW_V1", "S_RAD").wall == "ground"
    assert r.assign("FSW_V1", "RAD").wall == "ground"
    assert r.assign("RSW_V1", "ROD_1").wall == "stationary"


def test_symmetry_prefix_variants():
    for name in ["SimetríaFW_V2", "Simetria FW_V2", "simetríaFW_x", "Symmetry_FW_a"]:
        assert normalize_component(name, ["Simetria", "Symmetry"]).upper().startswith("FW_")


def test_unknown_component_is_error():
    a = rules().assign("XX_Part", "Body")
    assert not a.ok and "prefix" in a.error


def test_individual_rods():
    r = rules(individual_rods=True)
    assert r.assign("FSW_V1", "S_ROD_2").selection == "fsw_rod_2"
    assert r.assign("CH_V1", "ROD_7").selection == "ch_rod_7"
    groups = r.group_selections(["fsw_rod_1", "fsw_rod_2", "fsw_w", "fsw_rad"])
    assert groups["fsw_rods"] == ["fsw_rod_1", "fsw_rod_2"]
    assert groups["fsw_wheel"] == ["fsw_rad", "fsw_w"]


def test_partition_sum_equals_total():
    r = rules()
    sels = sorted({sel for _, _, sel in E_V1})
    assert r.check_partition(sels) == []
    assert any("not in any force group" in e for e in r.check_partition(sels + ["new"]))


def test_per_selection_reports():
    n = Config.load().naming
    n["individual_rods"] = True
    n["force_groups"]["fsw_rods"]["per_selection"] = True
    r = NamingRules.from_config(n)
    rep = r.report_groups(["fsw_rod_1", "fsw_rod_2", "fw"])
    assert rep["fsw_rods"] == ["fsw_rod_1", "fsw_rod_2"]
    assert rep["fsw_rod_1"] == ["fsw_rod_1"]
