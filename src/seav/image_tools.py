"""Picture work done with Qt images: decode a file the user picked, crop, shrink and encode it (no widget).

The result of a crop is a small JPEG (a banner of at most 1260 x 300 pixels, a photo of at most 400 x 400): the CV PDF
stays light, and the user's own file is never written to.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter

from . import appearance_model, images
from .images import ImageError

BANNER_WIDTH = 1260  # 210 mm at 150 dpi
PHOTO_SIDE = 400
JPEG_QUALITY = 86
WORK_SIDE = 1600  # the crop tool works on a copy no bigger than this


def decode(data: bytes) -> QImage:
    """Decode PNG, JPEG or WebP bytes, honouring the orientation stored in the file; refuse what does not really decode
    or is bigger than `images.MAX_SIDE` pixels. Raises ImageError (French)."""
    buffer = QBuffer()
    buffer.setData(QByteArray(data))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer)
    reader.setAutoTransform(True)
    size = reader.size()
    if not size.isValid():
        raise ImageError("Ce fichier n’est pas une image lisible : il est peut-être abîmé.")
    if max(size.width(), size.height()) > images.MAX_SIDE:
        raise ImageError(
            f"Cette image est trop grande ({size.width()} × {size.height()} pixels) : "
            f"le maximum est {images.MAX_SIDE} pixels de côté."
        )
    image = reader.read()
    if image.isNull():
        raise ImageError("Ce fichier n’est pas une image lisible : il est peut-être abîmé.")
    return flatten(image)


def load_source(path: Path | str) -> QImage:
    """The picture file the user chose, checked (`images.read_source`) and decoded; raises ImageError (French)."""
    return decode(images.read_source(path))


def flatten(image: QImage) -> QImage:
    """The picture on a white background, without transparency (a JPEG has none)."""
    if not image.hasAlphaChannel():
        return image.convertToFormat(QImage.Format.Format_RGB32)
    flat = QImage(image.size(), QImage.Format.Format_RGB32)
    flat.fill(QColor("white"))
    painter = QPainter(flat)
    painter.drawImage(0, 0, image)
    painter.end()
    return flat


def working_copy(image: QImage) -> tuple[QImage, float]:
    """(a copy at most `WORK_SIDE` pixels wide or high, its size over the original's): the crop tool draws this one."""
    biggest = max(image.width(), image.height())
    if biggest <= WORK_SIDE:
        return image, 1.0
    scaled = image.scaled(
        WORK_SIDE, WORK_SIDE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
    )
    return scaled, scaled.width() / image.width()


def output_size(kind: str, crop_width: float) -> tuple[int, int]:
    """The size (pixels) of the cropped picture: the target of its kind, never bigger than the part cut out."""
    if kind == "banner":
        width = max(1, min(BANNER_WIDTH, round(crop_width)))
        return width, max(1, round(width / appearance_model.BANNER_ASPECT))
    side = max(1, min(PHOTO_SIDE, round(crop_width)))
    return side, side


def crop(image: QImage, rect: tuple[float, float, float, float], kind: str) -> QImage:
    """The part `rect` (x, y, width, height in pixels) of `image`, shrunk to the size of its `kind` ("banner"/"photo")."""
    x, y, width, height = rect
    part = image.copy(QRectF(x, y, width, height).toAlignedRect().intersected(image.rect()))
    target_width, target_height = output_size(kind, part.width())
    return part.scaled(
        target_width,
        target_height,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


def encode(image: QImage) -> bytes:
    """The picture as JPEG bytes."""
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    # the stubs want bytes, PySide6 wants a str
    if not flatten(image).save(buffer, "JPG", JPEG_QUALITY):  # type: ignore[call-overload]
        raise ImageError("L’image n’a pas pu être préparée pour le CV.")
    return bytes(data.data())


def average_colour(image: QImage) -> str:
    """The mean colour of the picture as `#rrggbb` (the banner text colour is chosen from it)."""
    small = image.scaled(24, 24, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    small = small.convertToFormat(QImage.Format.Format_RGB32)
    total = [0, 0, 0]
    for y in range(small.height()):
        for x in range(small.width()):
            colour = small.pixelColor(x, y)
            total[0] += colour.red()
            total[1] += colour.green()
            total[2] += colour.blue()
    count = small.width() * small.height()
    return "#{:02x}{:02x}{:02x}".format(*(round(part / count) for part in total))


def prepare(image: QImage, rect: tuple[float, float, float, float], kind: str) -> tuple[bytes, str]:
    """(JPEG bytes, mean colour) of the cropped, shrunk picture."""
    cropped = crop(image, rect, kind)
    return encode(cropped), average_colour(cropped)
