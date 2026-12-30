"""The pictures (banner, photo): what a file must be to be accepted, the crop and encode steps, the store (no real photo)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QColor, QImage, QPainter

from seav import appearance_model, image_tools, images


def synthetic(width: int = 400, height: int = 300, alpha: bool = False) -> QImage:
    """A painted picture: a gradient-like split with a disc, never a photograph."""
    image = QImage(width, height, QImage.Format.Format_ARGB32 if alpha else QImage.Format.Format_RGB32)
    image.fill(QColor(40, 90, 160) if not alpha else QColor(0, 0, 0, 0))
    painter = QPainter(image)
    painter.fillRect(0, height // 2, width, height - height // 2, QColor(230, 190, 60))
    painter.setBrush(QColor(200, 30, 60))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(width // 8, height // 8, height // 3, height // 3)
    painter.end()
    return image


def encoded(image: QImage, fmt: str) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, fmt)  # type: ignore[call-overload]
    return bytes(data.data())


@pytest.fixture
def picture_file(tmp_path, qt_app):
    def make(name: str = "photo.png", fmt: str = "PNG", **kwargs) -> Path:
        path = tmp_path / name
        path.write_bytes(encoded(synthetic(**kwargs), fmt))
        return path

    return make


# --------------------------------------------------------------------------------------------- ids and store


def test_new_ids_are_valid_and_never_taken():
    taken = {images.new_id() for _ in range(50)}
    assert len(taken) == 50 and all(images.valid_id(identifier) for identifier in taken)
    assert images.new_id(taken) not in taken


def test_the_path_of_a_picture_cannot_leave_the_images_folder(tmp_path):
    assert images.path_for(tmp_path, "img-0123abcd") == tmp_path / "images" / "img-0123abcd.jpg"
    for bad in ("../x", "img-0123abcd/../../x", "", "C:/x"):
        with pytest.raises(images.ImageError):
            images.path_for(tmp_path, bad)


def test_the_store_loads_what_is_on_the_disk_and_keeps_new_pictures_in_memory_only(tmp_path, qt_app):
    jpeg = encoded(synthetic(), "JPG")
    (tmp_path / "images").mkdir()
    images.path_for(tmp_path, "img-0123abcd").write_bytes(jpeg)
    (tmp_path / "images" / "notes.txt").write_text("x")
    (tmp_path / "images" / "img-zzzzzzzz.jpg").write_bytes(jpeg)  # not one of our ids
    (tmp_path / "images" / "img-1111aaaa.jpg").write_bytes(b"not a picture at all")  # not a picture
    store = images.ImageStore(tmp_path)
    assert store.ids() == ["img-0123abcd"] and store.get("img-0123abcd") == jpeg
    added = store.add(jpeg)
    assert images.valid_id(added) and store.get(added) == jpeg
    assert not images.path_for(tmp_path, added).exists()  # written at the save, not before
    with pytest.raises(images.ImageError):
        store.add(b"plain text")
    assert store.payload([added, "img-00000000"]) == {added: jpeg}


def test_references_collects_the_profile_photo_and_every_banner_picture():
    profile = {"photo": "img-0000aaaa"}
    cvs = {
        "a": {"apparence": {"banniere": {"type": "image", "image": "img-0000bbbb"}}},
        "b": {"apparence": {"banniere": {"type": "unie", "couleur": "#112233"}}},
        "c": {},
    }
    assert images.references(profile, cvs) == {"img-0000aaaa", "img-0000bbbb"}
    assert images.references({}, {}) == set()


def test_a_data_address_names_the_type_by_its_content():
    assert images.data_uri(b"\xff\xd8\xff\xe0abc").startswith("data:image/jpeg;base64,")
    assert images.data_uri(b"\x89PNG\r\n\x1a\nabc").startswith("data:image/png;base64,")
    with pytest.raises(images.ImageError):
        images.data_uri(b"GIF89a")


# ------------------------------------------------------------------------------ the file the user picks


@pytest.mark.parametrize(("name", "fmt"), [("a.png", "PNG"), ("b.jpg", "JPG"), ("c.webp", "WEBP")])
def test_png_jpeg_and_webp_are_accepted(picture_file, name, fmt):
    image = image_tools.load_source(picture_file(name, fmt))
    assert (image.width(), image.height()) == (400, 300)


def test_the_type_is_read_from_the_content_not_from_the_name(picture_file):
    assert image_tools.load_source(picture_file("faux.txt", "PNG")).width() == 400  # a PNG named .txt is a PNG
    path = picture_file("vrai.png", "PNG")
    path.write_bytes(b"MZ" + b"\x00" * 200)  # an executable that says .png
    with pytest.raises(images.ImageError, match="n’est pas une image PNG, JPEG ou WebP"):
        image_tools.load_source(path)


def test_other_picture_formats_and_other_files_are_refused_in_french(picture_file, tmp_path):
    gif = tmp_path / "a.gif"
    gif.write_bytes(b"GIF89a" + b"\x01\x00\x01\x00" + b"\x00" * 40)
    for path in (gif, picture_file("b.bmp", "BMP")):
        with pytest.raises(images.ImageError, match="PNG, JPEG ou WebP"):
            image_tools.load_source(path)
    with pytest.raises(images.ImageError, match="introuvable"):
        image_tools.load_source(tmp_path / "absent.png")
    with pytest.raises(images.ImageError, match="introuvable"):
        image_tools.load_source(tmp_path)  # a folder


def test_a_corrupt_file_that_looks_like_a_picture_is_refused_after_decoding(picture_file):
    path = picture_file("cassee.png", "PNG")
    data = path.read_bytes()
    path.write_bytes(data[: len(data) // 3])  # the header is there, the pixels are not
    with pytest.raises(images.ImageError, match="pas une image lisible"):
        image_tools.load_source(path)
    jpeg = picture_file("cassee.jpg", "JPG")
    jpeg.write_bytes(jpeg.read_bytes()[:60])
    with pytest.raises(images.ImageError, match="pas une image lisible"):
        image_tools.load_source(jpeg)
    garbage = picture_file("x.png", "PNG")
    garbage.write_bytes(b"\x89PNG\r\n\x1a\n" + os.urandom(300))
    with pytest.raises(images.ImageError, match="pas une image lisible"):
        image_tools.load_source(garbage)


def test_a_file_over_fifteen_megabytes_is_refused_before_it_is_decoded(tmp_path):
    path = tmp_path / "enorme.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * (15 * 1024 * 1024))
    with pytest.raises(images.ImageError, match="pèse 15 Mo : le maximum est 15 Mo"):
        images.read_source(path)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * (15 * 1024 * 1024 - 100))
    assert images.read_source(path)  # just under the limit: the checks that need no decoding pass


def test_a_picture_wider_than_eight_thousand_pixels_is_refused(qt_app, tmp_path):
    path = tmp_path / "large.png"
    path.write_bytes(encoded(QImage(8001, 2, QImage.Format.Format_RGB32), "PNG"))
    with pytest.raises(images.ImageError, match=r"trop grande \(8001 × 2 pixels\)"):
        image_tools.load_source(path)
    path.write_bytes(encoded(QImage(2, 8001, QImage.Format.Format_RGB32), "PNG"))
    with pytest.raises(images.ImageError, match="trop grande"):
        image_tools.load_source(path)
    path.write_bytes(encoded(QImage(8000, 2, QImage.Format.Format_RGB32), "PNG"))
    assert image_tools.load_source(path).width() == 8000  # the limit itself is allowed


def test_the_real_limits_are_the_documented_ones():
    assert images.MAX_FILE_BYTES == 15 * 1024 * 1024 and images.MAX_SIDE == 8000


def test_a_symbolic_link_is_refused(picture_file, tmp_path):
    target = picture_file("cible.png")
    link = tmp_path / "lien.png"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("this account may not create symbolic links")
    with pytest.raises(images.ImageError, match="un lien"):
        image_tools.load_source(link)
    assert image_tools.load_source(target).width() == 400  # the target itself is fine


def test_a_symbolic_link_is_refused_even_when_the_system_cannot_make_one(picture_file, monkeypatch):
    path = picture_file()
    monkeypatch.setattr(Path, "is_symlink", lambda self: self == path)
    with pytest.raises(images.ImageError, match="un lien"):
        images.read_source(path)


def test_the_users_file_is_never_written_to(picture_file):
    path = picture_file()
    before = (path.read_bytes(), path.stat().st_mtime_ns)
    image = image_tools.load_source(path)
    image_tools.prepare(image, (0, 0, 400, 300), "banner")
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


# ------------------------------------------------------------------------------------ crop and encode


def test_the_banner_crop_is_shrunk_to_at_most_1260_pixels_with_the_banner_ratio(qt_app):
    big = synthetic(3000, 2000)
    data, average = image_tools.prepare(big, (0, 0, 3000, 3000 / appearance_model.BANNER_ASPECT), "banner")
    result = image_tools.decode(data)
    assert result.width() == image_tools.BANNER_WIDTH and result.height() == 300
    assert images.sniff(data) == "jpeg" and len(data) < 300_000
    assert average.startswith("#") and len(average) == 7


def test_a_small_picture_is_not_enlarged(qt_app):
    data, _ = image_tools.prepare(synthetic(500, 400), (0, 0, 420, 100), "banner")
    result = image_tools.decode(data)
    assert result.width() == 420 and result.height() == 100


def test_the_photo_crop_is_square_and_at_most_400_pixels(qt_app):
    data, _ = image_tools.prepare(synthetic(1600, 1200), (200, 100, 900, 900), "photo")
    result = image_tools.decode(data)
    assert (result.width(), result.height()) == (400, 400)
    small, _ = image_tools.prepare(synthetic(1600, 1200), (0, 0, 120, 120), "photo")
    assert image_tools.decode(small).width() == 120


def test_transparency_is_flattened_on_white(qt_app):
    flat = image_tools.flatten(synthetic(40, 40, alpha=True))
    assert not flat.hasAlphaChannel() and QColor(flat.pixel(1, 1)).name() == "#ffffff"  # transparent corner → white


def test_the_average_colour_of_a_flat_picture_is_that_colour(qt_app):
    flat = QImage(64, 64, QImage.Format.Format_RGB32)
    flat.fill(QColor("#336699"))
    assert image_tools.average_colour(flat) == "#336699"


def test_the_cropped_banner_file_stays_small_enough_for_a_cv_pdf(qt_app):
    data, _ = image_tools.prepare(synthetic(4000, 1200), (0, 0, 4000, 4000 / appearance_model.BANNER_ASPECT), "banner")
    photo, _ = image_tools.prepare(synthetic(3000, 3000), (0, 0, 3000, 3000), "photo")
    assert len(data) + len(photo) < 250_000
