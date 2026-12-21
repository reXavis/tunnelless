"""Utilities for the PyFluent settings API.

The allowed values of many fields (e.g. "k-omega", "Coupled") are defined by the Fluent
server at runtime, so they cannot be checked without Fluent. safe_set() tries to assign
and, if it fails, logs the allowed values so the error can be fixed by changing one line
(or the YAML) without investigating.
"""
from __future__ import annotations

import fnmatch
import logging
import os
import re
from pathlib import Path

log = logging.getLogger("tunnelless.fluent")


class FluentSetupError(RuntimeError):
    pass


def write_fresh(write, path, *extra) -> Path:
    """Writes with Fluent a file that may already exist and checks that it was written.

    If the file exists, Fluent asks whether to overwrite and in batch it may write nothing
    without raising an error (it happened with write_mesh). path and the extras (e.g. the
    .dat.h5 that goes with a .cas.h5) are deleted first and the date is checked afterwards."""
    import time

    path = Path(path)
    for p in (path, *[Path(e) for e in extra]):
        if p.exists():
            p.unlink()
    t0 = time.time()
    write(str(path))
    if not path.exists() or path.stat().st_mtime < t0 - 1:
        raise FluentSetupError(f"Fluent did not write {path}")
    return path


def apply_ansys_root(case: dict) -> None:
    """Sets AWP_ROOT<ver> if tools.ansys_root is in case.yaml.

    PyFluent picks the installation through that variable. If there are several
    installations of the same version, the one reading .scdocx must include
    Discovery/SpaceClaim (Fluent Meshing uses them to import the geometry)."""
    tools = case.get("tools", {})
    root = tools.get("ansys_root")
    if not root:
        return
    ver = str(tools.get("fluent_version", "25.2")).replace(".", "")[:3]
    if not (Path(root) / "fluent").exists():
        raise FluentSetupError(f"tools.ansys_root = '{root}' does not contain the fluent folder")
    os.environ[f"AWP_ROOT{ver}"] = str(root)
    log.info("AWP_ROOT%s = %s", ver, root)


def close_fluent(session, wait: float = 120) -> None:
    """Closes a Fluent session and makes sure its processes are gone.

    session.exit() with PyFluent's defaults sends the exit request, swallows any error and
    returns without checking. On 21 Dec 2026 (E_V2) the solve session (8 fl_mpi, ~35 GB)
    survived its exit() and stayed alive while post launched another Fluent: out of RAM,
    the PC paged and the web stopped responding. Here we wait for the host and cortex
    processes to finish and, if they do not, PyFluent forces the exit (cleanup script)."""
    pids = []
    try:
        props = session._fluent_connection.connection_properties
        pids = [p for p in (props.fluent_host_pid, props.cortex_pid) if p]
    except Exception:  # noqa: BLE001
        pass
    try:
        session.exit(timeout=60, timeout_force=True, wait=wait)
    except Exception as e:  # noqa: BLE001
        log.warning("Fluent exit failed (%s); forcing it", e)
        try:
            session.force_exit()
        except Exception as e2:  # noqa: BLE001
            log.error("Fluent force exit failed: %s", e2)
    alive = [p for p in pids if _pid_alive(p)]
    if alive:
        log.error("Fluent processes still alive after exit: %s", alive)
    else:
        log.info("Fluent closed")


def _pid_alive(pid: int) -> bool:
    try:
        import psutil
        return psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except ImportError:
        return False
    except Exception:  # noqa: BLE001
        return False


def _allowed(obj):
    try:
        return obj.allowed_values()
    except Exception:
        return None


def safe_set(obj, value, what: str, required: bool = True):
    """obj.set_state(value) with diagnostics. obj is a settings node (not its parent)."""
    try:
        obj.set_state(value)
        return True
    except Exception as e:  # noqa: BLE001 - we want the server message
        msg = f"{what} = {value!r} failed: {e}"
        allowed = _allowed(obj)
        if allowed:
            msg += f" | allowed values: {allowed}"
        if required:
            raise FluentSetupError(msg) from e
        log.warning(msg)
        return False


def first_working(obj, values: list, what: str):
    """Assigns the first value Fluent accepts (for names that change between versions)."""
    errors = []
    for v in values:
        try:
            obj.set_state(v)
            if v != values[0]:
                log.info("%s: using '%s'", what, v)
            return v
        except Exception as e:  # noqa: BLE001
            errors.append(f"{v!r}: {e}")
    allowed = _allowed(obj)
    raise FluentSetupError(f"{what}: no value accepted ({'; '.join(errors)}) | allowed: {allowed}")


def object_names(named_obj) -> list[str]:
    try:
        return list(named_obj.get_object_names())
    except Exception:  # noqa: BLE001
        try:
            return list(named_obj.keys())
        except Exception:  # noqa: BLE001
            return []


def match_zones(selection: str, zones: list[str]) -> list[str]:
    """Fluent zones that come from a named selection.

    Fluent Meshing names the zones after the label, sometimes with suffixes (':12', '.1',
    '-1') if a label yields several zones. The exact one and every suffixed one are
    returned: in E_V1 an isolated rsw_rods bar yields 'rsw_rods' + 'rsw_rods:171'."""
    sel = selection.lower()
    pat = re.compile(rf"^{re.escape(sel)}([:.\-_]\d+)*$", re.IGNORECASE)
    return [z for z in zones if pat.match(z)]


def resolve_selections(selections: list[str], zones: list[str]) -> tuple[dict[str, list[str]], list[str]]:
    """selection -> zones, and list of errors (selection without zone or car zone without selection)."""
    out, errors = {}, []
    for s in selections:
        z = match_zones(s, zones)
        if not z:
            errors.append(f"selection '{s}' has no zone in the mesh")
        out[s] = z
    claimed = {z for zs in out.values() for z in zs}
    for z in zones:
        if z not in claimed and not any(fnmatch.fnmatchcase(z.lower(), p) for p in
                                        ("ground*", "top*", "side*", "symmetry*", "inlet*", "outlet*")):
            errors.append(f"wall zone '{z}' does not belong to any car selection")
    return out, errors
