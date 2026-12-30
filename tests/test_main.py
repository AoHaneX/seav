"""The start-up order of `python -m seav`: the single-instance lock comes before any file is touched."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QLockFile

FIXTURE = Path(__file__).parent / "fixtures" / "v1_workspace"
SRC = Path(__file__).parents[1] / "src"
SCRIPT = """
import sys
from unittest import mock
from PySide6.QtWidgets import QMessageBox

shown = []
with mock.patch.object(QMessageBox, "information", staticmethod(lambda *a, **k: shown.append(a[2]))):
    from seav.__main__ import main
    code = main(["seav"])
print("DIALOGUE", shown)
sys.exit(code)
"""


def files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_a_second_instance_does_not_convert_a_v1_folder_the_first_one_is_working_on(tmp_path):
    root = tmp_path / "ws"
    shutil.copytree(FIXTURE, root)
    before = files(root)
    lock = QLockFile(str(root / ".seav.lock"))
    assert lock.tryLock(100)
    try:
        result = subprocess.run(
            [sys.executable, "-c", SCRIPT],
            cwd=tmp_path,
            env={**os.environ, "SEAV_HOME": str(root), "PYTHONPATH": str(SRC)},
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    finally:
        lock.unlock()

    assert result.returncode == 0, result.stderr
    assert "déjà ouvert" in result.stdout
    assert files(root) == before  # nothing converted, nothing created: no backups/, no profil.yaml
    assert not (root / "backups").exists() and not (root / "profil.yaml").exists()


@pytest.mark.slow
def test_self_test_prints_both_starter_pdfs_in_a_throwaway_folder(tmp_path):
    home = tmp_path / "home"
    report = tmp_path / "rapport.txt"
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "SEAV_HOME": str(home), "PYTHONPATH": str(SRC)}
    env["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu"
    result = subprocess.run(
        [sys.executable, "-m", "seav", "--self-test", str(report)],
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    text = report.read_text(encoding="utf-8")
    assert result.returncode == 0, text + result.stderr
    assert "PDF graphique : 1 page" in text and "PDF ATS : 1 page" in text and "Fenêtre principale" in text
    assert "OK" in result.stdout
    assert not home.exists()  # the real workspace variable is never used
