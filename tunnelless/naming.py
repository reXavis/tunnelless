"""Naming rules: STEP (component, solid) -> named selection and force group.

Pure Python, no Ansys dependencies: it can be tested on any machine.
"""
from __future__ import annotations

import fnmatch
import re
import unicodedata
from dataclasses import dataclass, field


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def normalize_component(name: str, strip_prefixes: list[str]) -> str:
    """Removes accents, leading spaces and prefixes such as 'Simetría' (SolidWorks)."""
    s = strip_accents(name).strip()
    changed = True
    while changed:
        changed = False
        for p in strip_prefixes:
            p_norm = strip_accents(p)
            if s.lower().startswith(p_norm.lower()):
                s = s[len(p_norm):].lstrip(" _-")
                changed = True
    return s


@dataclass
class Assignment:
    component: str
    solid: str
    family: str | None
    selection: str | None
    wall: str = "stationary"
    error: str | None = None
    rule: str = ""          # which naming.yaml rule decided the selection (for the validator)
    default: bool = False   # rule without a solid pattern in a family that does have patterns

    @property
    def ok(self) -> bool:
        return self.error is None


@dataclass
class NamingRules:
    families: dict[str, str]
    rules: dict[str, list[dict]]
    strip_prefixes: list[str] = field(default_factory=list)
    individual_rods: bool = False
    force_groups: dict[str, dict] = field(default_factory=dict)

    @classmethod
    def from_config(cls, naming: dict) -> "NamingRules":
        return cls(
            families=dict(naming.get("families", {})),
            rules={k.lower(): list(v or []) for k, v in naming.get("rules", {}).items()},
            strip_prefixes=list(naming.get("normalize", {}).get("strip_prefixes", [])),
            individual_rods=bool(naming.get("individual_rods", False)),
            force_groups=dict(naming.get("force_groups", {})),
        )

    # ------------------------------------------------------------------ assignment
    def family_of(self, component: str) -> str | None:
        comp = normalize_component(component, self.strip_prefixes).upper()
        # the longest prefix wins (FSW_ before a hypothetical F_)
        for prefix in sorted(self.families, key=len, reverse=True):
            if comp.startswith(prefix.upper()):
                return self.families[prefix]
        return None

    def assign(self, component: str, solid: str) -> Assignment:
        fam = self.family_of(component)
        if fam is None:
            return Assignment(component, solid, None, None,
                              error=f"component '{component}' does not start with any family prefix "
                                    f"({', '.join(self.families)})")
        solid_n = strip_accents(solid).strip()
        fam_rules = self.rules.get(fam, [])
        has_patterns = any(r.get("solid") for r in fam_rules)
        prefix = next((k for k, v in self.families.items() if v == fam), fam)
        for rule in fam_rules:
            pat = rule.get("solid")
            m = re.search(pat, solid_n, re.IGNORECASE) if pat else re.match("", "")
            if not m:
                continue
            sel = rule["selection"]
            if self.individual_rods and rule.get("individual"):
                sel = rule["individual"].format(**m.groupdict())
            if pat:
                why = f"{prefix} + solid /{pat}/"
            elif has_patterns:
                why = f"{prefix} with no matching solid pattern: default rule"
            else:
                why = f"{prefix}: all solids"
            return Assignment(component, solid, fam, sel.lower(), rule.get("wall", "stationary"),
                              rule=why, default=bool(not pat and has_patterns))
        return Assignment(component, solid, fam, None,
                          error=f"no rule of family '{fam}' matches solid '{solid}' "
                                f"(component '{component}')")

    # ------------------------------------------------------------------ forces
    def group_selections(self, selections: list[str]) -> dict[str, list[str]]:
        """Force group -> selections it contains (only those present)."""
        out: dict[str, list[str]] = {}
        for g, spec in self.force_groups.items():
            pats = spec.get("selections", [])
            out[g] = sorted(s for s in selections if any(fnmatch.fnmatchcase(s, p.lower()) for p in pats))
        return out

    def check_partition(self, selections: list[str]) -> list[str]:
        """Checks that every car selection falls into exactly one group.

        Returns the list of errors (empty if the sum of the groups = total)."""
        errors = []
        groups = self.group_selections(selections)
        for s in selections:
            owners = [g for g, members in groups.items() if s in members]
            if not owners:
                errors.append(f"selection '{s}' is not in any force group")
            elif len(owners) > 1:
                errors.append(f"selection '{s}' is in several groups: {owners}")
        return errors

    def report_groups(self, selections: list[str]) -> dict[str, list[str]]:
        """Groups that become Fluent reports (includes per_selection)."""
        groups = {g: m for g, m in self.group_selections(selections).items() if m}
        for g, spec in self.force_groups.items():
            if spec.get("per_selection"):
                for s in groups.get(g, []):
                    if s != g:
                        groups.setdefault(s, [s])
        return groups
