"""Undo and redo as a list of whole-document snapshots, without any Qt."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

LIMIT = 200  # snapshots kept; the oldest one is forgotten first


class History:
    """Linear history: recording after an undo drops the states that could have been redone."""

    def __init__(self, state: Any, limit: int = LIMIT, same: Callable[[Any, Any], bool] | None = None) -> None:
        self._states = [copy.deepcopy(state)]
        self._index = 0
        self._limit = limit
        self._same = same or (lambda a, b: bool(a == b))  # what "nothing changed" means (a view-only part may differ)

    @property
    def current(self) -> Any:
        return copy.deepcopy(self._states[self._index])

    @property
    def can_undo(self) -> bool:
        return self._index > 0

    @property
    def can_redo(self) -> bool:
        return self._index < len(self._states) - 1

    def record(self, state: Any) -> bool:
        """Remember `state` as the new present; False (and nothing stored) when nothing changed."""
        if self._same(state, self._states[self._index]):
            return False
        del self._states[self._index + 1 :]
        self._states.append(copy.deepcopy(state))
        if len(self._states) > self._limit:
            del self._states[0]
        self._index = len(self._states) - 1
        return True

    def undo(self) -> Any | None:
        if not self.can_undo:
            return None
        self._index -= 1
        return self.current

    def redo(self) -> Any | None:
        if not self.can_redo:
            return None
        self._index += 1
        return self.current
