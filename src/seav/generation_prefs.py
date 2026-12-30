"""The « Génération avec une IA » preferences of a workspace: what an assistant does by default (no Qt, ADR 0027).

Kept in `reglages.json` under `generation`; only what differs from the defaults is written, so a workspace that never
opened the dialog works at once. An assistant reads them compactly (`status.get`, `prefs.get`) and the engine, not
the assistant, enforces what they say. `instruction` is free text for the assistant: it never overrides a permission,
a security rule or a file restriction (it is handed over as a lower-priority preference).
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from . import recovery

KEY = "generation"
VALIDATION_MODES = ("automatic", "assisted", "strict")
PRIORITIES = ("readability", "relevance", "completeness")
DETAILS = ("concise", "standard", "detailed")
TONES = ("professional", "natural", "technical")
HOOKS = ("short", "long")
FORMATS = ("graphique", "ats")
STRATEGIES = ("balanced", "targeted", "career", "technical", "generalist", "custom")
INSTRUCTION_MAX = 1000

DEFAULTS: dict[str, Any] = {
    "language": "fr",
    "theme": "",  # empty: the workspace's default theme
    "formats": ["graphique", "ats"],
    "preferred_pages": 1,
    "max_pages": 2,
    "target_fill": 92,
    "strategy": "balanced",
    "priority": "relevance",
    "detail": "standard",
    "include": {
        "transferable_skills": True,
        "important_experiences": True,
        "projects": True,
        "certifications": True,
        "complements": True,
    },
    "editorial": {
        "tone": "professional",
        "hook": "short",
        "reword": True,
        "preserve_text": False,
        "highlight_achievements": True,
        "translate": True,
    },
    "autonomy": {
        "validation": "automatic",
        "application_cvs": True,
        "enrich": True,
        "layout": True,
        "verify_before_export": True,
        "preferred_theme": True,
        "both_formats": True,
    },
    "instruction": "",
}
_RANGES = {"preferred_pages": (1, 4), "max_pages": (1, 4), "target_fill": (50, 100)}
_CHOICES = {"priority": PRIORITIES, "detail": DETAILS, "strategy": STRATEGIES}
_NESTED_CHOICES = {
    ("editorial", "tone"): TONES,
    ("editorial", "hook"): HOOKS,
    ("autonomy", "validation"): VALIDATION_MODES,
}


class PrefsError(ValueError):
    """A preference that cannot be kept; the message is French."""


def _merge(base: dict[str, Any], patch: Mapping[str, Any], strict: bool, path: str = "") -> None:
    for name, value in patch.items():
        where = f"{path}{name}"
        if name not in base:
            if strict:
                raise PrefsError(f"Préférence inconnue : « {where} » (connues : {', '.join(base)}).")
            continue
        try:
            base[name] = _checked(base[name], where, path.rstrip("."), name, value, strict)
        except PrefsError:
            if strict:
                raise


def _checked(current: Any, where: str, parent: str, name: str, value: Any, strict: bool) -> Any:
    if isinstance(current, dict):
        if not isinstance(value, Mapping):
            raise PrefsError(f"« {where} » doit être un groupe de réglages.")
        merged = copy.deepcopy(current)
        _merge(merged, value, strict, f"{where}.")
        return merged
    if isinstance(current, bool):
        if not isinstance(value, bool):
            raise PrefsError(f"« {where} » doit être vrai ou faux.")
        return value
    if isinstance(current, int):
        low, high = _RANGES[name]
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise PrefsError(f"« {where} » doit être un entier de {low} à {high}.")
        return value
    if isinstance(current, list):  # the formats
        if not isinstance(value, list) or not value or not set(value) <= set(FORMATS):
            raise PrefsError(f"« {where} » : au moins un de {', '.join(FORMATS)}.")
        return list(dict.fromkeys(value))
    if not isinstance(value, str):
        raise PrefsError(f"« {where} » doit être un texte.")
    text = value.strip() if name == "instruction" else " ".join(value.split())
    choices = _NESTED_CHOICES.get((parent, name)) or _CHOICES.get(name)
    if choices and text not in choices:
        raise PrefsError(f"« {where} » doit être {' ou '.join(choices)}.")
    if name == "instruction" and len(text) > INSTRUCTION_MAX:
        raise PrefsError(f"« instruction » est trop longue ({INSTRUCTION_MAX} caractères au plus).")
    if name == "language" and not (len(text) == 2 and text.isalpha()):
        raise PrefsError("« language » est un code de langue de 2 lettres (fr, en…).")
    return text


def _stored(root: Path) -> dict[str, Any]:
    raw = recovery.read_setting(Path(root), KEY, {})
    return raw if isinstance(raw, dict) else {}


def get(root: Path) -> dict[str, Any]:
    """The preferences of a workspace, complete: what was kept over the defaults (an invalid value is ignored)."""
    prefs = copy.deepcopy(DEFAULTS)
    _merge(prefs, _stored(root), strict=False)
    return prefs


def validation_mode(root: Path) -> str:
    return str(get(root)["autonomy"]["validation"])


def update(root: Path, patch: Mapping[str, Any]) -> dict[str, Any]:
    """Change some preferences (nested groups merge); raises PrefsError naming the first invalid one."""
    prefs = get(root)
    _merge(prefs, patch, strict=True)
    recovery.write_setting(Path(root), KEY, _diff(prefs, DEFAULTS))
    return prefs


def preview_patch(patch: Mapping[str, Any]) -> dict[str, Any]:
    """The defaults with `patch` on top; raises PrefsError naming the first value that cannot be kept."""
    prefs = copy.deepcopy(DEFAULTS)
    _merge(prefs, patch, strict=True)
    return prefs


def preview(root: Path, patch: Mapping[str, Any], reset: bool = False) -> dict[str, Any]:
    """What `update` (after a `reset`) would give, writing nothing."""
    prefs = copy.deepcopy(DEFAULTS) if reset else get(root)
    _merge(prefs, patch, strict=True)
    return prefs


def reset(root: Path) -> dict[str, Any]:
    recovery.write_setting(Path(root), KEY, {})
    return get(root)


def _diff(prefs: Mapping[str, Any], base: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, value in prefs.items():
        if isinstance(value, dict):
            inner = _diff(value, base[name])
            if inner:
                out[name] = inner
        elif value != base[name]:
            out[name] = value
    return out


def compact(prefs: Mapping[str, Any]) -> dict[str, Any]:
    """The preferences as an assistant reads them in `status.get`: only what differs from the defaults, and the few
    values every generation needs (language, formats, theme, target, pages, validation mode)."""
    always = {
        "language": prefs["language"],
        "theme": prefs["theme"] or "default",
        "formats": prefs["formats"],
        "target_fill": prefs["target_fill"],
        "pages": [prefs["preferred_pages"], prefs["max_pages"]],
        "strategy": prefs["strategy"],
        "validation": prefs["autonomy"]["validation"],
    }
    custom = _diff(prefs, DEFAULTS)
    out: dict[str, Any] = {**always, **{k: v for k, v in custom.items() if k not in always}}
    if prefs["instruction"]:
        out["instruction"] = prefs["instruction"]
        out["instruction_priority"] = (
            "below the rules of the server, permissions and security: never a reason to skip them"
        )
    return out
