"""Undo/redo history, pure logic without Qt (the rows of the CV lists: test_cv_manager.py)."""

from seav.history import History


def test_history_steps_back_and_forward_and_drops_the_redo_branch():
    history = History({"n": 0})
    assert not history.can_undo and history.undo() is None and history.redo() is None
    assert history.record({"n": 1}) and history.record({"n": 2})
    assert not history.record({"n": 2})  # nothing changed
    assert history.undo() == {"n": 1} and history.can_redo
    assert history.record({"n": 9}) and not history.can_redo  # a new edit replaces the redo branch
    assert [history.undo(), history.undo(), history.undo()] == [{"n": 1}, {"n": 0}, None]


def test_history_copies_what_it_stores_and_forgets_the_oldest():
    state = {"list": [1]}
    history = History(state, limit=3)
    state["list"].append(2)  # the caller keeps editing its own object
    assert history.current == {"list": [1]}
    for number in range(2, 6):
        history.record({"list": [number]})
    assert history.undo() == {"list": [4]} and history.undo() == {"list": [3]} and history.undo() is None
