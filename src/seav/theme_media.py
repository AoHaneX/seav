"""The picture side of themes: the thumbnail drawn from a style, and the re-encoding of a decorative picture (Qt images, no widget).

The thumbnail is a small schematic page painted from the settings of the theme (banner and its ornaments, columns, side
panel, titles, skills): it needs no PDF and no browser, so the gallery shows every theme at once, an imported theme
included, and the picture file that travels with a theme is always one SeaV drew itself. A theme's own picture is only
ever kept after it was decoded and written again as a plain JPEG (`image_tools`: no metadata, no trailing bytes).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter, QPen

from . import appearance_model as look
from . import image_tools, images

SIZE = (210, 297)  # pixels of the thumbnail: an A4 page at 1 px per mm
SCALE = 2  # drawn twice as big, then shrunk: smooth edges
BASE_COLOURS = {
    "paper": "#ffffff",
    "navy": "#00192d",
    "turquoise": "#1bc5eb",
    "copper": "#a33f0e",
    "ice": "#eef7fb",
    "ink": "#102b48",
    "muted": "#526a7b",
    "border": "#b9d3e0",
}


def reencode(data: bytes) -> bytes:
    """A picture of a theme as a plain JPEG: decoded for real (a bad file is refused) and written again."""
    if images.sniff(data) is None:
        raise images.ImageError("Cette image n’est pas au format PNG, JPEG ou WebP.")
    encoded = image_tools.encode(image_tools.decode(data))
    if len(encoded) > images.MAX_STORED_BYTES:
        raise images.ImageError("Cette image pèse trop lourd une fois réduite.")
    return encoded


def _qcolour(value: str, alpha: float = 1.0) -> QColor:
    colour = QColor(value)
    colour.setAlphaF(max(0.0, min(1.0, alpha)))
    return colour


def _gradient(width: float, height: float, angle: float, first: str, last: str) -> QLinearGradient:
    """A CSS-like gradient: `angle` in degrees, 0 towards the top, clockwise."""
    radians = math.radians(angle)
    dx, dy = math.sin(radians), -math.cos(radians)
    half = (abs(width * dx) + abs(height * dy)) / 2
    cx, cy = width / 2, height / 2
    gradient = QLinearGradient(QPointF(cx - dx * half, cy - dy * half), QPointF(cx + dx * half, cy + dy * half))
    gradient.setColorAt(0, QColor(first))
    gradient.setColorAt(1, QColor(last))
    return gradient


def render(block: Mapping[str, Any] | None) -> QImage:
    """The thumbnail of the style `block` (an ``apparence`` block, or a theme's)."""
    effective = look.effective(block)
    colours = {**BASE_COLOURS, **effective["couleurs"]}
    width, height = SIZE[0] * SCALE, SIZE[1] * SCALE
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(QColor(colours["paper"]))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    mm = height / 297  # pixels per millimetre
    banner = effective["banniere"]
    band = look.header_mm(effective) * mm
    text, accent = colours["ink"], colours["navy"]
    stops: tuple[str, ...] = ()
    if banner["type"] != "aucune":
        _paint_banner(painter, banner, width, band, mm, colours)
        text, accent, stops = look.banner_colours(banner)
        texts = banner.get("textes") or {}
        text, accent = texts.get("nom", text), texts.get("poste", accent)
    else:
        painter.setPen(QPen(_qcolour(colours["border"]), 0.6 * mm))
        painter.drawLine(QPointF(0, band), QPointF(width, band))
    _paint_header_text(painter, effective, width, band, mm, text, accent)
    _paint_body(painter, effective, colours, width, height, band, mm)
    painter.end()
    return image.scaled(
        SIZE[0], SIZE[1], Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
    )


def _paint_banner(
    painter: QPainter, banner: Mapping[str, Any], width: float, band: float, mm: float, colours: Mapping[str, str]
) -> None:
    kind = banner["type"]
    original = kind == "modele" and banner.get("modele", look.DEFAULT_PRESET) == look.DEFAULT_PRESET
    if kind == "modele":
        preset = look.PRESETS[banner.get("modele", look.DEFAULT_PRESET)]
        stops = (colours["navy"], "#021426") if original else tuple(preset["stops"])
        fill: QBrush = QBrush(_gradient(width, band, 135, stops[0], stops[-1]))
    elif kind == "degrade":
        first, last = look.gradient_stops(banner)
        fill = QBrush(_gradient(width, band, banner.get("angle", look.GRADIENT_DEFAULT[2]), first, last))
    elif kind == "unie":
        fill = QBrush(QColor(look.gradient_stops(banner)[0]))
    else:  # a picture: its average colour, with the veil
        average = banner.get("moyenne") or "#808080"
        fill = QBrush(
            QColor(look.blend(average, look.picture_text(average, look.veil_share(banner))[1], look.veil_share(banner)))
        )
    painter.fillRect(QRectF(0, 0, width, band), fill)
    rule = banner.get("filet")
    on = original if not isinstance(rule, Mapping) else rule.get("actif", True)
    if on:
        thickness = (
            (rule or {}).get("epaisseur", look.RULE_DEFAULT[0]) if isinstance(rule, Mapping) else look.RULE_DEFAULT[0]
        )
        colour = (rule or {}).get("couleur") if isinstance(rule, Mapping) else None
        painter.fillRect(QRectF(0, 0, width, thickness * mm), QColor(colour or colours["turquoise"]))
    _paint_ornaments(painter, banner, kind, original, width, band, mm)


def _paint_ornaments(
    painter: QPainter, banner: Mapping[str, Any], kind: str, original: bool, width: float, band: float, mm: float
) -> None:
    ornaments = banner.get("decorations")
    if isinstance(ornaments, Mapping):
        if not ornaments.get("actif", True):
            return
        colour = ornaments.get("couleur", look.ORNAMENT_DEFAULT)
        opacity = look.share(ornaments.get("opacite"))
        scale = look.ORNAMENT_SIZES[ornaments.get("taille", "normale")][1]
        left = ornaments.get("position") == "gauche"
    elif original:
        colour, opacity, scale, left = look.ORNAMENT_DEFAULT, 1.0, 1.0, False
    elif kind == "modele":
        line = look.PRESETS[banner.get("modele", look.DEFAULT_PRESET)]["deco"][0]
        if not line:
            return
        colour, opacity, scale, left = "#" + "".join(f"{int(n):02x}" for n in line.split(",")[:3]), 1.0, 1.0, False
    else:
        return
    painter.save()
    painter.setClipRect(QRectF(0, 0, width, band))
    ring = look.RING[0] * scale * mm
    centre_x = (-look.RING[1] * scale * mm + ring / 2) if left else (width + look.RING[1] * scale * mm - ring / 2)
    centre_y = band + look.RING[2] * scale * mm - ring / 2
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for extra, alpha in ((0, 0.3), (8 * scale * mm, 0.1), (20 * scale * mm, 0.07)):
        painter.setPen(QPen(_qcolour(colour, alpha * opacity), 0.8 * mm))
        radius = ring / 2 + extra
        painter.drawEllipse(QPointF(centre_x, centre_y), radius, radius)
    painter.setPen(QPen(_qcolour(colour, 0.8 * opacity), 0.7 * mm))
    for size, across, down in look.BUBBLES:
        diameter = size * scale * mm
        x = across * mm if left else width - across * mm - diameter
        painter.drawEllipse(QRectF(x, down * mm, diameter, diameter))
    painter.restore()


def _paint_header_text(
    painter: QPainter, effective: Mapping[str, Any], width: float, band: float, mm: float, text: str, accent: str
) -> None:
    """The name, the job and two lines of contacts as bars, aligned as the header is."""
    align = effective["entete"]["alignement"]
    bars = ((9, 26 * mm, text), (4, 17 * mm, accent), (2.4, 36 * mm, text), (2.4, 30 * mm, text))
    y = band * 0.22
    painter.setPen(Qt.PenStyle.NoPen)
    for index, (thickness, length, colour) in enumerate(bars):
        x = 13 * mm if align == "gauche" else (width - length) / 2 if align == "centre" else width - 13 * mm - length
        alpha = 1.0 if index < 2 else 0.7
        painter.setBrush(_qcolour(colour, alpha))
        painter.drawRoundedRect(QRectF(x, y, length, thickness * mm), 1.2 * mm, 1.2 * mm)
        y += (thickness + 3.2) * mm


def _paint_body(
    painter: QPainter,
    effective: Mapping[str, Any],
    colours: Mapping[str, str],
    width: float,
    height: float,
    band: float,
    mm: float,
) -> None:
    place, decor = effective["disposition"], effective["decor"]
    two = effective["colonnes"] != 1
    main_mm, aside_mm = look.GRID[place["largeur"]]
    aside_w = aside_mm * mm if two else 0
    left = place["colonne"] == "gauche"
    aside_x = 0 if left else width - aside_w
    top, bottom = band, height - 9 * mm
    style = effective["style"]
    if two:
        tint = decor["fond_colonne"] == "teinte" or (decor["fond_colonne"] == "modele" and style == "moderne")
        if tint:
            painter.fillRect(QRectF(aside_x, top, aside_w, bottom - top), QColor(colours["ice"]))
        border = decor["bordure_colonne"]
        if border == "marquee" or (border == "modele" and style == "professionnel"):
            line, line_colour = 0.8 * mm, colours["navy"]
        elif border == "aucune":
            line, line_colour = 0, colours["border"]
        else:
            line, line_colour = 0.3 * mm, colours["border"]
        if line:
            edge = aside_x + aside_w - line / 2 if left else aside_x + line / 2
            painter.setPen(QPen(QColor(line_colour), line))
            painter.drawLine(QPointF(edge, top), QPointF(edge, bottom))
    columns = [(14 * mm, (width - aside_w - 14 * mm - 6 * mm) if left else (width - aside_w - 20 * mm), 4)]
    if left:
        columns = [(aside_w + 6 * mm, width - aside_w - 20 * mm, 4)]
    if two:
        columns.append(((8 * mm) if left else (aside_x + 6 * mm), aside_w - 14 * mm, 3))
    for index, (x, length, titles) in enumerate(columns):
        _paint_column(
            painter, effective, colours, x, top + 6 * mm, bottom, length, mm, titles, index == len(columns) - 1 and two
        )


def _paint_column(
    painter: QPainter,
    effective: Mapping[str, Any],
    colours: Mapping[str, str],
    x: float,
    y: float,
    bottom: float,
    length: float,
    mm: float,
    sections: int,
    skills: bool,
) -> None:
    style, decor = effective["style"], effective["decor"]
    painter.setPen(Qt.PenStyle.NoPen)
    step = (bottom - y - 4 * mm) / sections
    for index in range(sections):
        top = y + index * step
        if style == "professionnel":
            painter.setBrush(_qcolour(colours["ice"]))
            painter.drawRect(QRectF(x, top, length, 4.4 * mm))
            painter.setBrush(_qcolour(colours["navy"]))
            painter.drawRect(QRectF(x, top, 0.9 * mm, 4.4 * mm))
        painter.setBrush(_qcolour(colours["navy"]))
        painter.drawRoundedRect(
            QRectF(x + (2 * mm if style == "professionnel" else 0), top + 0.8 * mm, length * 0.45, 2.6 * mm), mm, mm
        )
        if style != "professionnel" and decor["separateurs"] != "aucun":
            painter.setBrush(_qcolour(colours["copper" if style == "moderne" else "border"]))
            painter.drawRect(
                QRectF(x, top + 4.6 * mm, length, 0.5 * mm * (2 if decor["separateurs"] == "double" else 1))
            )
        line_y = top + 7.6 * mm
        painter.setBrush(_qcolour(colours["muted"], 0.55))
        rows = max(2, int((step - 11 * mm) / (3.4 * mm)))
        for row in range(rows):
            if skills and decor["competences"] == "pastilles":
                if row % 2:
                    continue
                for pill in range(3):
                    painter.drawRoundedRect(
                        QRectF(x + pill * (length / 3), line_y, length / 3 - 2 * mm, 2.6 * mm), 1.3 * mm, 1.3 * mm
                    )
            else:
                shrink = 0.55 if row % 3 == 2 else 1.0
                painter.drawRoundedRect(QRectF(x, line_y, length * shrink, 1.7 * mm), 0.8 * mm, 0.8 * mm)
            line_y += 3.4 * mm


def png(block: Mapping[str, Any] | None) -> bytes:
    """The thumbnail of `block` as PNG bytes (it goes into a ``.seavtheme`` file)."""
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    # the stubs want bytes, PySide6 wants a str
    if not render(block).save(buffer, "PNG"):  # type: ignore[call-overload]
        raise images.ImageError("La miniature n’a pas pu être dessinée.")
    return bytes(data.data())
