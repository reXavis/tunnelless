from pathlib import Path

from tunnelless.spaceclaim.runner import SCRIPT, build_command


def test_script_compiles():
    # IronPython 2.7 runs it; here only the common syntax is checked.
    compile(Path(SCRIPT).read_text(encoding="utf-8"), str(SCRIPT), "exec")


def test_command_line():
    cmd = build_command(r"C:\sc\SpaceClaim.exe", Path("s.py"), Path("job.json"), "V252")
    assert "/ExitAfterScript=True" in cmd and "/ScriptAPI=252" in cmd
    assert any(c.startswith("/ScriptArgs=") for c in cmd)


def test_mesh_imports_pmdb_when_present(tmp_path):
    from tunnelless.pipeline import mesh_geometry_file

    (tmp_path / "geometry.scdocx").write_text("x")
    assert mesh_geometry_file(tmp_path).name == "geometry.scdocx"  # runs made before 20 Dec
    (tmp_path / "geometry.pmdb").write_text("x")
    assert mesh_geometry_file(tmp_path).name == "geometry.pmdb"
