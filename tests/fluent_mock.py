"""Test double of a PyFluent session that validates paths against the settings
generated for Fluent 2025 R2 (ansys-fluent-core 0.40.x, settings_252) and the arguments of
the watertight workflow tasks against datamodel 252.

It does not check allowed text values (the Fluent server defines them), but it does check
that every attribute, command and argument exists in that version."""
from __future__ import annotations

import re
from pathlib import Path


class PathError(AssertionError):
    pass


class Node:
    def __init__(self, cls, path, session):
        object.__setattr__(self, "_cls", cls)
        object.__setattr__(self, "_path", path)
        object.__setattr__(self, "_session", session)

    # --- navigation
    def __getattr__(self, name):
        cls = self._cls
        if hasattr(cls, "child_object_type") and name in ("create", "get_object_names", "keys"):
            return getattr(self, "_" + name)
        if name in ("set_state", "allowed_values", "get_state"):
            return getattr(self, "_" + name)
        if name == "value" and cls.__mro__[1].__name__ != "Group":
            return lambda: self._session.values.get(self._path, 1.225)
        children = getattr(cls, "_child_classes", {})
        aliases = getattr(cls, "_child_aliases", {}) or {}
        if name in aliases:
            target = aliases[name][0] if isinstance(aliases[name], tuple) else aliases[name]
            name = target.split("/")[-1] if isinstance(target, str) else name
        if name not in children:
            raise PathError(f"{self._path}.{name} does not exist in settings_252 "
                            f"(hijos: {getattr(cls, 'child_names', [])}, comandos: {getattr(cls, 'command_names', [])})")
        ccls = children[name]
        if name in getattr(cls, "command_names", []) or name in getattr(cls, "query_names", []):
            return Command(ccls, f"{self._path}.{name}", self._session)
        return Node(ccls, f"{self._path}.{name}", self._session)

    def __getitem__(self, key):
        if not hasattr(self._cls, "child_object_type"):
            raise PathError(f"{self._path} is not a named object")
        return Node(self._cls.child_object_type, f"{self._path}[{key}]", self._session)

    def __delitem__(self, key):
        self._session.created.get(self._path, set()).discard(key)

    def __setattr__(self, name, value):
        getattr(self, name)._set_state(value)

    # --- operations
    def _create(self, name=None, **props):
        self._session.created.setdefault(self._path, set()).add(name)
        self._session.log.append(("create", self._path, name))
        obj = self[name]
        for k, v in props.items():  # like Fluent: create(name=..., property=value)
            setattr(obj, k, v)
        return obj

    def __setitem__(self, key, value):
        """container[name] = {...}: creates the object (scene.graphics_objects in 25R2)."""
        node = self[key]
        self._session.created.setdefault(self._path, set()).add(key)
        self._session.log.append(("setitem", self._path, key))
        for k, v in (value or {}).items():
            setattr(node, k, v)

    def _get_object_names(self):
        base = self._session.names.get(self._path.split("[")[0].lstrip("."), [])
        return list(base) + sorted(self._session.created.get(self._path, set()))

    _keys = _get_object_names

    def _set_state(self, value):
        self._session.log.append(("set", self._path, value))

    def _get_state(self):
        return None

    def _allowed_values(self):
        return []


def _touch_written(path: str, file_name) -> None:
    """Like Fluent: the write*/save* commands create the file (write_fresh checks it)."""
    leaf = path.rsplit(".", 1)[-1]
    if file_name and (leaf.startswith("write") or leaf.startswith("save")):
        from pathlib import Path

        Path(file_name).parent.mkdir(parents=True, exist_ok=True)
        Path(file_name).write_bytes(b"")


class Command:
    def __init__(self, cls, path, session):
        self.cls, self.path, self.session = cls, path, session

    def __call__(self, *args, **kw):
        allowed = set(getattr(self.cls, "argument_names", []))
        bad = set(kw) - allowed
        if bad:
            raise PathError(f"{self.path}(): arguments {bad} do not exist (valid: {sorted(allowed)})")
        self.session.log.append(("call", self.path, kw))
        _touch_written(self.path, kw.get("file_name"))
        leaf = self.path.rsplit(".", 1)[-1]
        if leaf.startswith("get_") and leaf in getattr(self.session, "query_values", {}):
            return self.session.query_values[leaf](kw)


class FakeSolver:
    """Fake solver session: solver.settings.<path> validated against settings_252."""

    def __init__(self, zone_names: dict[str, list[str]]):
        from ansys.fluent.core.generated.solver import settings_252 as S

        self.names = zone_names  # e.g. {"setup.boundary_conditions.wall": [...]}
        self.created: dict[str, set] = {}
        self.values: dict[str, float] = {}
        self.log: list = []
        self.settings = Node(S.root, "", self)

    def exit(self, **kwargs):
        pass


# ------------------------------------------------------------------ meshing workflow
TASKS = {
    "Import Geometry": "ImportGeometry",
    "Add Local Sizing": "AddLocalSizingWTM",
    "Generate the Surface Mesh": "GenerateTheSurfaceMeshWTM",
    "Describe Geometry": "GeometrySetup",
    "Update Boundaries": "UpdateBoundaries",
    "Update Regions": "UpdateRegions",
    "Add Boundary Layers": "AddBoundaryLayers",
    "Generate the Volume Mesh": "GenerateTheVolumeMeshWTM",
}


def _datamodel_args():
    import ansys.fluent.core.generated.datamodel_252.meshing as M

    src = Path(M.__file__).read_text(encoding="utf-8")
    out = {}
    for cmd in set(TASKS.values()):
        m = re.search(rf"\n    class {cmd}\(PyCommand\):(.*?)\n    class \w+\(Py", src, re.S)
        body = m.group(1)
        top = re.search(rf"class _{cmd}Arguments\(PyArguments\):\n(.*?)\n\n", body, re.S).group(1)
        args = set(re.findall(r"self\.(\w+) = self\._\w+\(self, \"\w+\"", top))
        sub = {}
        for sm in re.finditer(r"\n            class _(\w+)\(PyArgumentsSingletonSubItem\):\n(.*?)(?=\n            class _|\Z)",
                              body, re.S):
            sub[sm.group(1)] = set(re.findall(r"self\.(\w+) = self\._\w+\(self, \"\w+\"", sm.group(2)))
        out[cmd] = (args, sub)
    return out


class FakeTask:
    def __init__(self, name, wf):
        self.name, self.wf = name, wf

    @property
    def Arguments(self):
        return self.wf.args.get(self.name, {})

    @Arguments.setter
    def Arguments(self, value):
        cmd = TASKS[self.name]
        args, sub = self.wf.spec[cmd]
        for k, v in value.items():
            if k not in args:
                raise PathError(f"'{self.name}': argument {k} does not exist ({sorted(args)})")
            if isinstance(v, dict):
                for kk in v:
                    if k in sub and kk not in sub[k]:
                        raise PathError(f"'{self.name}'.{k}: key {kk} does not exist ({sorted(sub[k])})")
        self.wf.args[self.name] = value
        self.wf.log.append(("args", self.name, value))

    def Execute(self):
        self.wf.log.append(("execute", self.name))
        return True

    def AddChildAndUpdate(self, DeferUpdate=False):
        self.wf.log.append(("add_child", self.name, dict(self.wf.args.get(self.name, {}))))

    def UpdateChildTasks(self, SetupTypeChanged=False):
        self.wf.log.append(("update_child", self.name, SetupTypeChanged))


class FakeWorkflow:
    def __init__(self):
        self.spec = _datamodel_args()
        self.args, self.log = {}, []
        self.TaskObject = {k: FakeTask(k, self) for k in TASKS}

    def InitializeWorkflow(self, WorkflowType):
        self.log.append(("init", WorkflowType))


class _Tui:
    def __init__(self, log, path=""):
        self._log, self._path = log, path

    def __getattr__(self, n):
        return _Tui(self._log, f"{self._path}.{n}")

    def __call__(self, *a):
        self._log.append(("tui", self._path, a))
        _touch_written(self._path, a[0] if a else None)


class FakeMeshing:
    def __init__(self):
        self.workflow = FakeWorkflow()
        self.tui = _Tui(self.workflow.log)

    def exit(self, **kwargs):
        pass
