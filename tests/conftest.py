"""Shared fixtures: every test works in a throw-away workspace seeded from the demo files."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # no window ever appears during the tests
# No GPU offscreen: without this Chromium logs context errors and its PDF viewer (the preview) paints nothing.
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")

import pytest  # noqa: E402
from PySide6.QtCore import QCoreApplication, Qt  # noqa: E402

from seav import engine, pdf_engine  # noqa: E402
from seav import workspace as workspace_module

# Same as __main__: Qt WebEngine wants this set before any QApplication exists (the tests create one, session-wide).
QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)


def pytest_collection_modifyitems(items):
    """In a sandbox that forbids desktops Qt WebEngine aborts the whole process (0x80000003): the tests that print are
    skipped, with the reason, instead of taking the run down."""
    if reason := pdf_engine.environment_blocker():
        for item in items:
            if item.get_closest_marker("slow"):
                item.add_marker(pytest.mark.skip(reason=reason))


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    try:
        return (yield)
    except pdf_engine.EngineBlocked as error:
        pytest.skip(str(error))


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Keep the real Documents folder out of reach, whatever a test does."""
    monkeypatch.setenv("SEAV_HOME", str(tmp_path / "home"))


@pytest.fixture(autouse=True)
def no_blocking_question(monkeypatch):
    """A save that finds the files changed would open a modal box and hang the run: answer "cancel" by default."""
    from seav.window import MainWindow

    monkeypatch.setattr(MainWindow, "ask_external_change", lambda self: "cancel")


@pytest.fixture(autouse=True)
def release_windows():
    """Free the windows and dialogs a test left behind. Closing is not enough: connections keep them alive, ~1000
    widgets per test piled up (80 000 after 80 tests), and every application-wide `setStyleSheet` re-polishes ALL of
    them (30 s a call at 80 000). Only objects of the application are deleted; WebEngine and test holders are not."""
    yield
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    if QApplication.instance() is None:
        return
    for _ in range(
        3
    ):  # zero-delay timers of the windows (`QTimer.singleShot(0, ...)`) run now, not on a deleted widget
        QCoreApplication.processEvents()
    for widget in QApplication.topLevelWidgets():
        if type(widget).__module__.startswith("seav"):
            widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def blank_workspace(tmp_path: Path):
    """A NEW workspace as the application creates it (the blank profile), bound to the engine."""
    previous = engine.ROOT
    root = engine.set_root(tmp_path / "SeaV blank")
    try:
        yield root
    finally:
        engine.ROOT = previous


@pytest.fixture
def workspace(tmp_path: Path):
    """A seeded workspace bound to the engine; the previous root is restored afterwards."""
    previous = engine.ROOT
    workspace_module.ensure_workspace(tmp_path / "SeaV", workspace_module.DEMO)  # example data for most tests
    root = engine.set_root(tmp_path / "SeaV")
    try:
        yield root
    finally:
        engine.ROOT = previous


@pytest.fixture(scope="session")
def qt_app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def pump(qt_app):
    """Run the Qt event loop until `condition()` holds (False after `timeout` seconds)."""
    import time

    def run(condition, timeout: float = 60.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            qt_app.processEvents()
            if condition():
                return True
            time.sleep(0.005)
        return False

    return run


@pytest.fixture
def renderer(qt_app, pump):
    """A real PdfRenderer (Qt WebEngine, offscreen) and `print_all(jobs)` returning the (success, payload) answers."""
    from seav.pdf_engine import PdfRenderer

    engine_under_test = PdfRenderer()
    answers: list = []
    engine_under_test.finished.connect(lambda ok, payload: answers.append((ok, payload)))

    def print_all(jobs, timeout: float = 60.0):
        answers.clear()
        for html, pdf in jobs:
            engine_under_test.render(html, pdf)
        assert pump(lambda: len(answers) == len(jobs), timeout), "le moteur PDF n’a pas répondu"
        return list(answers)

    engine_under_test.print_all = print_all  # type: ignore[attr-defined]
    yield engine_under_test
    engine_under_test.close()
