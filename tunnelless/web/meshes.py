"""Binary STLs per solid for the 3D viewer (NiceGUI ui.scene loads them by URL, so the mesh
travels in binary and not through the websocket). They are generated once from mesh.bin
(validate.py) and stored next to the report: parts/<i>.stl and half/<i>.stl (clipped by the
symmetry plane y = y_sym, kept side)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

_STL = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])


def triangles_of(meta: dict, blob: bytes) -> np.ndarray:
    P = np.frombuffer(blob, np.float32, meta["nv"] * 3, meta["voff"]).reshape(-1, 3)
    T = np.frombuffer(blob, np.uint32, meta["nt"] * 3, meta["ioff"]).reshape(-1, 3)
    return P[T]


def clip_y(tri: np.ndarray, y0: float = 0.0) -> np.ndarray:
    """Clips triangles (n,3,3) by the plane y = y0 and keeps y >= y0 (Sutherland-Hodgman per
    triangle; keeps the winding)."""
    inside = tri[:, :, 1] >= y0
    cnt = inside.sum(1)
    out = [tri[cnt == 3]]
    for t, ins in zip(tri[(cnt == 1) | (cnt == 2)], inside[(cnt == 1) | (cnt == 2)]):
        k = int(ins.sum())
        # cyclic rotation: with 1 inside, the inside one at 0; with 2 inside, the outside one at 2
        r = int(np.argmax(ins)) if k == 1 else (int(np.argmin(ins)) + 1) % 3
        a, b, c = np.roll(t, -r, axis=0)

        def cut(p, q):
            s = (y0 - p[1]) / (q[1] - p[1])
            return p + s * (q - p)
        if k == 1:
            out.append(np.array([[a, cut(a, b), cut(a, c)]]))
        else:
            pbc, pca = cut(b, c), cut(c, a)
            out.append(np.array([[a, b, pbc], [a, pbc, pca]]))
    return np.concatenate(out) if out else np.zeros((0, 3, 3), np.float32)


def stl_bytes(tri: np.ndarray) -> bytes:
    arr = np.zeros(len(tri), _STL)
    tri = tri.astype(np.float32)
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    arr["n"] = np.divide(n, ln, out=np.zeros_like(n), where=ln > 0)
    arr["v"] = tri
    return b"\0" * 80 + np.uint32(len(tri)).tobytes() + arr.tobytes()


def part_stl(folder: str | Path, index: int, half: bool = False, y_sym: float = 0.0) -> Path:
    folder = Path(folder)
    out = folder / ("half" if half else "parts") / f"{index}.stl"
    if out.exists():
        return out
    rep = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    blob = (folder / "mesh.bin").read_bytes()
    tri = triangles_of(rep["mesh"][index], blob)
    if half:
        tri = clip_y(tri, y_sym)
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(stl_bytes(tri))
    return out
