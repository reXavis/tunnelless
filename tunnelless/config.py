"""Loading of the configuration YAML files (case, naming, post)."""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


class ConfigError(ValueError):
    pass


def load_yaml(path: str | Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: expected a dictionary at the root")
    return data


def deep_update(base: dict, override: dict) -> dict:
    """Recursive merge: override wins. Does not modify its arguments."""
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_update(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def get(d: dict, dotted: str, default: Any = ...) -> Any:
    """Access by path 'a.b.c'. Without a default, a missing key is a clear error."""
    cur: Any = d
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            if default is ...:
                raise ConfigError(f"missing key '{dotted}' in the configuration")
            return default
        cur = cur[part]
    return cur


class Config:
    """The three configurations of a run. They are copied to the run folder."""

    def __init__(self, case: dict, naming: dict, post: dict, config_dir: Path):
        self.case = case
        self.naming = naming
        self.post = post
        self.config_dir = Path(config_dir)

    @classmethod
    def load(cls, config_dir: str | Path | None = None, case_overrides: dict | None = None) -> "Config":
        d = Path(config_dir) if config_dir else CONFIG_DIR
        case = load_yaml(d / "case.yaml")
        if case_overrides:
            case = deep_update(case, case_overrides)
        naming = load_yaml(d / "naming.yaml")
        post = load_yaml(d / "post.yaml")
        return cls(case, naming, post, d)

    def cameras_path(self) -> Path:
        p = Path(self.post.get("cameras_file", "cameras/E_V1.json"))
        return p if p.is_absolute() else self.config_dir / p

    def dump(self, folder: str | Path) -> None:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        for name, data in (("case", self.case), ("naming", self.naming), ("post", self.post)):
            with open(folder / f"{name}.yaml", "w", encoding="utf-8") as f:
                yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
        cam = self.cameras_path()
        if cam.exists():
            (folder / "cameras").mkdir(exist_ok=True)
            (folder / "cameras" / cam.name).write_bytes(cam.read_bytes())
