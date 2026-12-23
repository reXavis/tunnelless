"""Stage 4: post-processing in Fluent (post.yaml scenes x viewer cameras).

Needs a Fluent session able to save images: null graphics driver or hidden window (post.yaml
`graphics`, see solve.launch_solver).
Cameras: JSON exported from the 3D viewer (m, orthographic, field = width x height at the
target). They are applied with /display/views/camera: projection, position, target,
up-vector, field.

Verified on Fluent 2025 R2 with E_V1 (18 Dec 2026). Field and colormap names are
validated in Fluent and, if they do not exist, the error lists the allowed ones.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from .fluent_utils import FluentSetupError, object_names, safe_set, write_fresh

log = logging.getLogger("tunnelless.post")


# Colormaps whose first color is the given one (single-color oil flow).
SOLID_PATHLINE_COLORMAPS = {"black": "sequential-black-body"}


def set_first(obj, paths: list[tuple[str, ...]], value, what: str):
    """Assigns value to the first attribute path that exists and accepts it (names that
    change between versions or that are only active in some cases)."""
    errors = []
    for path in paths:
        try:
            node = obj
            for attr in path:
                node = getattr(node, attr)
            node.set_state(value)
            if path != paths[0]:
                log.info("%s: using path %s", what, ".".join(path))
            return
        except Exception as e:  # noqa: BLE001 - missing or inactive path: try the next one
            errors.append(f"{'.'.join(path)}: {e}")
    raise FluentSetupError(f"{what} = {value!r}: no path worked ({'; '.join(errors)})")


# Camera names become file names (post/<scene>/<camera>.png): same rule as run names, so a
# ':' or '/' cannot make the post stage fail on Windows after hours of solve.
CAMERA_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def check_camera_names(cams: list[dict]) -> None:
    bad = [str(c.get("name")) for c in cams if not CAMERA_NAME_RE.match(str(c.get("name") or ""))]
    if bad:
        raise ValueError(f"invalid camera names (letters, digits, _ . -): {bad}")


def load_cameras(path: str | Path, which="all") -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("units", "m") != "m":
        raise ValueError(f"{path}: cameras must be in m (export from the viewer with units m)")
    cams = data["cameras"]
    check_camera_names(cams)
    if which != "all":
        by = {c["name"]: c for c in cams}
        missing = [w for w in which if w not in by]
        if missing:
            raise ValueError(f"cameras not found in {path}: {missing}")
        cams = [by[w] for w in which]
    return cams


def car_zones(zmap: dict[str, list[str]]) -> list[str]:
    return sorted({z for zs in zmap.values() for z in zs})


def resolve_surfaces(spec, zmap) -> list[str]:
    if spec == "car":
        return car_zones(zmap)
    if isinstance(spec, str):
        spec = [spec]
    out = []
    for s in spec:
        out += zmap.get(s, [s])
    return out


def apply_camera(solver, cam: dict):
    cmr = solver.settings.results.graphics.views.camera
    cmr.projection(type=cam.get("projection", "orthographic"))
    cmr.position(xyz=list(cam["position"]))
    cmr.target(xyz=list(cam["target"]))
    cmr.up_vector(xyz=list(cam["up_vector"]))
    w, h = cam["field"]
    cmr.field(width=float(w), height=float(h))


class SceneBuilder:
    def __init__(self, solver, zmap: dict[str, list[str]], post: dict):
        self.s = solver
        self.g = solver.settings.results.graphics
        self.surf = solver.settings.results.surfaces
        self.zmap = zmap
        self.post = post
        self.created: list[str] = []

    def _new(self, container, name):
        if name in container.get_object_names():
            del container[name]
        container.create(name)
        return container[name]

    def contour(self, name, layer, surfaces):
        c = self._new(self.g.contour, name)
        safe_set(c.field, layer["field"], f"{name}.field")
        safe_set(c.surfaces_list, surfaces, f"{name}.surfaces_list")
        safe_set(c.filled, True, f"{name}.filled", required=False)
        safe_set(c.node_values, True, f"{name}.node_values", required=False)
        if "range" in layer:
            lo, hi = layer["range"]
            ro = c.range_options
            safe_set(ro.auto_range, False, f"{name}.auto_range")
            safe_set(ro.minimum, float(lo), f"{name}.min")
            safe_set(ro.maximum, float(hi), f"{name}.max")
            safe_set(ro.clip_to_range, False, f"{name}.clip_to_range", required=False)
        if "colormap" in layer:
            safe_set(c.color_map.color, layer["colormap"], f"{name}.colormap")
        return name

    def solid(self, name, surfaces, color):
        m = self._new(self.g.mesh, name)
        safe_set(m.surfaces_list, surfaces, f"{name}.surfaces_list")
        safe_set(m.options.faces, True, f"{name}.faces")
        safe_set(m.options.edges, False, f"{name}.edges")
        safe_set(m.coloring.option, "manual", f"{name}.coloring", required=False)
        safe_set(m.coloring.manual.faces, color, f"{name}.color")
        return name

    def oil_flow(self, name, layer):
        p = self._new(self.g.pathline, name)
        rel = resolve_surfaces(layer.get("release_from", "car"), self.zmap)
        on = resolve_surfaces(layer.get("on", "car"), self.zmap)
        safe_set(p.release_from_surfaces, rel, f"{name}.release_from_surfaces")
        # 25R2: the options are in "option" ("options" is an alias) and onzone is on_location.
        set_first(p, [("option", "oil_flow"), ("options", "oil_flow")], True, f"{name}.oil_flow")
        try:  # optional: with oil_flow the lines already follow the walls they are released from
            set_first(p, [("onzone",), ("on_location",)], on, f"{name}.onzone")
        except FluentSetupError as e:
            log.warning("%s", e)
        set_first(p, [("option", "skip"), ("skip",)], int(layer.get("skip", 50)), f"{name}.skip")
        safe_set(p.color_map.visible, False, f"{name}.colormap.visible", required=False)
        color = layer.get("color")
        if color in SOLID_PATHLINE_COLORMAPS:
            # Fluent colors pathlines by a field and has no single-color colormap.
            # A colormap starting with that color and a range above any value of the field
            # are used: every line takes the first color.
            safe_set(p.field, "pressure", f"{name}.field")
            safe_set(p.color_map.color, SOLID_PATHLINE_COLORMAPS[color], f"{name}.colormap")
            ro = p.range_options
            safe_set(ro.auto_range, False, f"{name}.auto_range")
            safe_set(ro.minimum, 1e9, f"{name}.min")
            safe_set(ro.maximum, 2e9, f"{name}.max")
        elif color:
            log.warning("oil flow: color '%s' not supported (%s); using the default colormap",
                        color, list(SOLID_PATHLINE_COLORMAPS))
        return name

    def isosurface(self, name, layer):
        iso_name = f"{name}_surf"
        if iso_name in self.surf.iso_surface.get_object_names():
            del self.surf.iso_surface[iso_name]
        self.surf.iso_surface.create(iso_name)
        iso = self.surf.iso_surface[iso_name]
        safe_set(iso.field, layer["field"], f"{iso_name}.field")
        safe_set(iso.iso_values, [float(layer["value"])], f"{iso_name}.iso_values")
        if "color_by" in layer:
            return self.contour(name, {**layer, "field": layer["color_by"]}, [iso_name])
        return self.solid(name, [iso_name], layer.get("color", "blue"))

    def cells_below(self, name, layer):
        """Cells with field < value drawn as a volume surface.

        Cell register of type field-value / less-than and create_volume_surface, which in 25R2
        creates the surface "<register>_vol" (verified with orthogonal-quality)."""
        reg = f"{name}_reg"
        r = self._new(self.s.settings.solution.cell_registers, reg)
        safe_set(r.type.option, "field-value", f"{reg}.type")
        fv = r.type.field_value
        safe_set(fv.field, layer.get("field", "orthogonal-quality"), f"{reg}.field")
        safe_set(fv.option.option, "less-than", f"{reg}.option")
        safe_set(fv.option.less_than, float(layer["value"]), f"{reg}.less_than")
        r.create_volume_surface()
        return self.solid(name, [f"{reg}_vol"], layer.get("color", "red"))

    def build(self, scene_name: str, scene: dict) -> list[str]:
        objs = []
        for i, layer in enumerate(scene["layers"]):
            name = f"{scene_name}_{i}".lower()
            t = layer["type"]
            if t == "contour":
                objs.append(self.contour(name, layer, resolve_surfaces(layer.get("surfaces", "car"), self.zmap)))
            elif t == "solid":
                objs.append(self.solid(name, resolve_surfaces(layer.get("surfaces", "car"), self.zmap),
                                       layer.get("color", self.post.get("car_color", "light gray"))))
            elif t == "oil_flow":
                objs.append(self.oil_flow(name, layer))
            elif t == "isosurface":
                objs.append(self.isosurface(name, layer))
            elif t == "cells_below":
                objs.append(self.cells_below(name, layer))
            else:
                raise ValueError(f"unknown layer type '{t}' in {scene_name}")
        return objs


def create_custom_fields(solver, post: dict, case: dict | None) -> list[str]:
    """Creates the post.yaml custom field functions (e.g. cpt, which 25R2 no longer ships)."""
    defs = post.get("custom_fields") or {}
    if not defs:
        return []
    flow = (case or {}).get("flow", {})
    vals = {"rho": float(flow.get("density", 1.225)), "U": float(flow.get("velocity", 15.0)), "p_ref": 0.0}
    cff = solver.settings.results.custom_field_functions
    names = []
    for name, expr in defs.items():
        text = expr.format(**vals)
        if name in cff.get_object_names():
            del cff[name]
        try:
            cff.create(name=name, custom_field_function=text)
        except Exception as e:  # noqa: BLE001
            raise FluentSetupError(f"custom field function {name} = '{text}' failed: {e}") from e
        log.info("Custom field function %s = %s", name, text)
        names.append(name)
    return names


def setup_picture(solver, post: dict):
    pic = solver.settings.results.graphics.picture
    w, h = post.get("resolution", [1920, 1080])
    safe_set(pic.use_window_resolution, False, "picture.use_window_resolution", required=False)
    safe_set(pic.x_resolution, int(w), "picture.x_resolution")
    safe_set(pic.y_resolution, int(h), "picture.y_resolution")
    safe_set(pic.driver_options.hardcopy_format, "png", "picture.format", required=False)
    bg = post.get("background", "white")
    # In batch colors.background is not active; the Fluent background is dark and the image
    # is inverted to white with invert_background.
    safe_set(pic.invert_background, bg == "white", "picture.invert_background", required=False)


def _save_picture(solver, file_name: str) -> None:
    """save_picture tolerating the PyFluent failure after writing the image.

    In 25R2, after saving, the PyFluent transfer manager queries the parent object and
    sometimes Fluent answers with a Scheme error ("wta(1st) to string->symbol") although
    the image is already written. write_fresh deletes the file first, so if it exists it
    is new."""
    try:
        solver.settings.results.graphics.picture.save_picture(file_name=file_name)
    except RuntimeError as e:
        if not Path(file_name).exists():
            raise
        log.warning("save_picture raised an error but wrote %s: %s", file_name, str(e).splitlines()[0])


def quality_histogram(solver, q: dict, out_dir: Path) -> dict:
    """Mesh quality histogram (e.g. orthogonal-quality from 0 to 0.2) in the fluid cell
    zones. Writes histogram.json and histogram.png to out_dir."""
    field = q.get("field", "orthogonal-quality")
    lo, hi, n = q.get("histogram", [0.0, 0.2, 20])
    zones = object_names(solver.settings.setup.cell_zone_conditions.fluid)
    h = solver.settings.results.plot.histogram
    safe_set(h.cell_function, field, "histogram.cell_function")
    safe_set(h.auto_range, False, "histogram.auto_range")
    safe_set(h.minimum, float(lo), "histogram.minimum")
    safe_set(h.maximum, float(hi), "histogram.maximum")
    safe_set(h.num_divisions, int(n), "histogram.num_divisions")
    safe_set(h.zones, zones, "histogram.zones")
    raw = h.get_values() or {}
    dist = raw.get("distribution", [])
    # Fluent adds a "below min" bin (rmin None) and an "above max" bin (rmax None).
    bins = [{"min": d["rmin"], "max": d["rmax"], "cells": int(d["num"])}
            for d in dist if d.get("rmin") is not None and d.get("rmax") is not None]
    below = sum(int(d["num"]) for d in dist if d.get("rmin") is None)
    above = sum(int(d["num"]) for d in dist if d.get("rmax") is None)
    total = below + above + sum(b["cells"] for b in bins)
    under = below + sum(b["cells"] for b in bins)
    res = {"field": field, "zones": zones, "range": [lo, hi], "total_cells": total,
           f"cells_below_{hi}": under, f"percent_below_{hi}": 100.0 * under / total if total else 0.0,
           "bins": bins}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "histogram.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    log.info("Quality: %d of %d cells with %s < %g (%.3f %%)", under, total, field, hi,
             res[f"percent_below_{hi}"])
    if bins:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots(figsize=(9, 5))
        ax.bar([b["min"] for b in bins], [b["cells"] for b in bins],
               width=[b["max"] - b["min"] for b in bins], align="edge", color="tab:red", edgecolor="black")
        for b in bins:
            if b["cells"]:
                ax.annotate(str(b["cells"]), (0.5 * (b["min"] + b["max"]), b["cells"]),
                            ha="center", va="bottom", fontsize=8)
        ax.set_xlim(lo, hi)
        ax.set_xlabel(field)
        ax.set_ylabel("cells")
        ax.set_title(f"{field} < {hi}: {under} of {total} cells ({res[f'percent_below_{hi}']:.3f} %)")
        ax.grid(axis="y", alpha=0.3)
        fig.tight_layout()
        fig.savefig(out_dir / "histogram.png", dpi=120)
        plt.close(fig)
    return res


def run_post(solver, post: dict, cameras: list[dict], zmap: dict[str, list[str]], out_dir: Path,
             scenes: list[str] | None = None, case: dict | None = None) -> list[Path]:
    out_dir = Path(out_dir)
    create_custom_fields(solver, post, case)
    if post.get("mesh_quality"):
        quality_histogram(solver, post["mesh_quality"], out_dir / "mesh_quality")
    setup_picture(solver, post)
    pic = solver.settings.results.graphics.picture
    default_res = current_res = [int(v) for v in post.get("resolution", [1920, 1080])]
    views = solver.settings.results.graphics.views
    builder = SceneBuilder(solver, zmap, post)
    images = []
    for sname, scene in post["scenes"].items():
        if scenes and sname not in scenes:
            continue
        objs = builder.build(sname, scene)
        sc_name = f"scene_{sname}".lower()
        rs = solver.settings.results.scene
        if sc_name in rs.get_object_names():
            del rs[sc_name]
        rs.create(sc_name)
        for o in objs:
            # in 25R2 graphics_objects.create is inactive: it is added by assigning the name
            rs[sc_name].graphics_objects[o] = {}
        safe_set(views.mirror_zones, ["symmetry"] if scene.get("mirror", False) else [],
                 f"{sname}.mirror", required=False)
        rs[sc_name].display()
        (out_dir / sname).mkdir(parents=True, exist_ok=True)
        for cam in cameras:
            apply_camera(solver, cam)
            res = [int(v) for v in (cam.get("resolution") or default_res)]
            if res != current_res:  # resolution of the camera (generator), else post.yaml
                safe_set(pic.x_resolution, res[0], "picture.x_resolution")
                safe_set(pic.y_resolution, res[1], "picture.y_resolution")
                current_res = res
            png = out_dir / sname / f"{cam['name']}.png"
            write_fresh(lambda f: _save_picture(solver, f), png)
            images.append(png)
            log.info("Image %s", png)
    return images
