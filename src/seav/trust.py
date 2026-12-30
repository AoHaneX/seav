"""What an import or an addition may settle by itself: trust levels and validation modes (no Qt, ADR 0027).

An assistant says where an information comes from (`trust`); the mode decides what is usable at once:

- `automatic` (default): what the person typed, gave in a CV or a document, or told the assistant, and a faithful
  rewording of it, is usable at once. A deduction or an uncertain reading waits in a list.
- `assisted`: only what the person typed, gave in their own CV or told the assistant is settled; what comes from another
  document or from a rewording waits in the list.
- `strict`: everything waits for the person (the behaviour before ADR 0027).

Whatever the mode, a doubt the engine finds itself (an experience without a period) and a deduction wait in the list,
and nothing here ever invents anything: a deduction must never become a claim ("Oracle module in Java" says Java and
Oracle, not Spring Boot, not three years of Java).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from . import generation_prefs, profile_import, suivi

MODES = generation_prefs.VALIDATION_MODES
TRUSTS = suivi.TRUSTS
SETTLED = {
    "automatic": {"utilisateur", "cv_fourni", "document", "dit_a_l_ia", "reformulation"},
    "assisted": {"utilisateur", "cv_fourni", "dit_a_l_ia"},
    "strict": set(),
}
TRUST_LABELS = {
    "utilisateur": "écrit par l’utilisateur",
    "cv_fourni": "tiré d’un CV fourni par l’utilisateur",
    "document": "tiré d’un autre document de l’utilisateur",
    "dit_a_l_ia": "dit explicitement à l’assistant",
    "reformulation": "reformulation fidèle d’une information fournie",
    "deduit": "déduit par l’assistant",
    "incertain": "incertain ou à vérifier",
}
DEFAULT_IMPORT_TRUST = {"path": "document", "markdown": "document", "data": "dit_a_l_ia"}
# what an experience, a formation... must say to be read without a doubt: (kind, field, reason)
_REQUIRED = (("experience", "periode", "période absente"),)


def settles(mode: str, trust: str) -> bool:
    """Whether information of this trust level is usable at once in this mode."""
    return trust in SETTLED[mode]


def doubts(kind: str, texts: Mapping[str, Any]) -> list[str]:
    """What the engine itself finds doubtful in an item (French), whatever its source says."""
    return [reason for name, field, reason in _REQUIRED if name == kind and not str(texts.get(field, "")).strip()]


def flagged(labels: list[str], found_label: str, found_texts: Mapping[str, Any]) -> bool:
    """Whether an item is one the assistant named as uncertain (by its label or one of its texts)."""
    wanted = {profile_import.key(label) for label in labels}
    mine = {profile_import.key(found_label), *(profile_import.key(text) for text in found_texts.values())}
    return bool(wanted & mine)
