"""The thumbnails of the CVs: what is kept on disk, what waits, what fails quietly, and one real picture."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QColor, QImage, QPixmap

from seav import engine, thumbnails
from seav.thumbnails import Thumbnails


def png(path, color="#336699"):
    path.parent.mkdir(parents=True, exist_ok=True)
    image = QImage(32, 45, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    assert image.save(str(path), "PNG")


@pytest.fixture
def stamps():
    return {"a": "stamp-a", "b": "stamp-b"}


@pytest.fixture
def make(qt_app, tmp_path, stamps):
    made = []

    def build(html=lambda cv_id: "<html></html>", folder=None):
        service = Thumbnails(folder or tmp_path / "cache", stamps.get, html)
        made.append(service)
        return service

    yield build
    for service in made:
        service.close()


def test_the_sheet_gets_the_margins_of_the_print_page_and_a_one_colour_picture_is_blank(qt_app):
    html = "<html><head><style>@page{margin:7mm 13mm}</style></head><body>x</body></html>"
    assert "html{padding:7.0mm 0 7.0mm}" in thumbnails.with_print_margins(html)
    assert thumbnails.with_print_margins("<html><head></head></html>") == "<html><head></head></html>"
    image = QImage(100, 140, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    assert thumbnails.looks_blank(image) and thumbnails.looks_blank(QImage())
    for x in range(0, 100, 6):
        for y in range(0, 140, 6):
            image.setPixelColor(x, y, QColor("black") if (x + y) % 12 == 0 else QColor("white"))
    assert not thumbnails.looks_blank(image)


def test_a_thumbnail_found_in_the_cache_is_shown_at_once_and_nothing_is_drawn(make, tmp_path):
    png(tmp_path / "cache" / "stamp-a.png")
    service = make()
    heard = []
    service.ready.connect(heard.append)
    service.want(["a"])
    assert heard == ["a"] and service.pixmap("a") is not None and service.is_current("a")
    assert service.drawn == 0 and not service.busy  # no web page was even started
    assert service.pixmap("b") is None


def test_a_damaged_cache_file_is_dropped_and_the_cv_waits_to_be_drawn(make, tmp_path):
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "stamp-a.png").write_bytes(b"not a picture")
    service = make()
    service.pause("test")  # nothing is drawn in this test
    service.want(["a"])
    assert service.pixmap("a") is None and service.busy
    assert not (tmp_path / "cache" / "stamp-a.png").exists()


def test_nothing_is_drawn_while_a_reason_to_wait_remains_and_a_new_request_replaces_the_queue(make):
    service = make()
    service.pause("export")
    service.pause("hidden")
    service.want(["a", "b"])
    assert service.paused and list(service._queue) == ["a", "b"]
    service.want(["b"])
    assert list(service._queue) == ["b"]
    service.pause("export", False)
    assert service.paused  # still hidden
    service.pause("hidden", False)
    assert not service.paused


def test_a_cv_that_cannot_be_rendered_is_not_tried_again_until_it_changes(make, stamps, qt_app, pump):
    calls = []

    def broken(cv_id):
        calls.append(cv_id)
        raise ValueError("une couleur invalide")

    service = make(broken)
    service.want(["a"])
    assert pump(lambda: not service.busy, timeout=10) and calls == ["a"] and service.pixmap("a") is None
    service.want(["a"])
    assert not service.busy and calls == ["a"]  # same version: no second attempt
    stamps["a"] = "stamp-a2"  # the CV changed
    service.want(["a"])
    assert pump(lambda: not service.busy, timeout=10) and calls == ["a", "a"]


def test_what_is_held_for_a_removed_cv_is_dropped_and_the_cache_keeps_only_the_newest_files(
    make, tmp_path, monkeypatch
):
    png(tmp_path / "cache" / "stamp-a.png")
    service = make()
    service.want(["a"])
    service.forget(["b"])
    assert service.pixmap("a") is None
    monkeypatch.setattr(thumbnails, "KEEP", 2)
    import os

    for index in range(5):
        file = tmp_path / "cache" / f"old-{index}.png"
        png(file)
        os.utime(file, (1_000 + index, 1_000 + index))
    service.prune()
    assert sorted(p.name for p in (tmp_path / "cache").glob("*.png")) == ["old-4.png", "stamp-a.png"]


@pytest.mark.slow
def test_a_real_thumbnail_is_drawn_once_kept_on_disk_and_read_back_by_the_next_session(make, workspace, pump, tmp_path):
    html = lambda cv_id: engine.render_html("web")  # noqa: E731 - a CV as it is on the disk
    first = make(html)
    first.want(["a"])
    assert pump(lambda: first.pixmap("a") is not None, timeout=90), "no thumbnail was drawn"
    picture = first.pixmap("a")
    assert (picture.width(), picture.height()) == (thumbnails.THUMB.width(), thumbnails.THUMB.height())
    assert not thumbnails.looks_blank(picture.toImage()) and first.drawn == 1
    assert (tmp_path / "cache" / "stamp-a.png").is_file()
    first.want(["a"])  # the same version: nothing is drawn again
    assert first.drawn == 1

    second = make(html)
    second.want(["a"])
    assert second.pixmap("a") is not None and second.drawn == 0  # from the cache folder
    assert isinstance(second.pixmap("a"), QPixmap)
