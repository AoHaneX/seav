"""ReefKit look: night blue, cyan actions and focus, copper glyphs.

The suite reference is CoralPick (same PySide6 approach): the values below are the ones adapted there from the
Reef design tokens 0.2.0-draft, with a few deliberate differences (a darker primary gradient for 5:1 white text,
field borders at 3:1 against the cards, a smoothly scaled sea floor). When the tokens change, change them here.

The name and the logo of the application are defined here. Renaming also touches, on purpose, three things that
must stay stable for existing users or that are binary assets: `workspace.FOLDER_NAME` (the user's data folder:
changing it orphans their files), `.seav.lock`, and the icons in assets/branding (regenerate them from the
logo with `python scripts/make_icons.py`)."""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFontDatabase,
    QGuiApplication,
    QIcon,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer

# --- Identity: change these lines (and the PNG files in assets/branding) to rename the application.
APP_NAME = "SeaV"
MASCOT = "mascot.png"  # the logo: a pixel-art wave breaking on a beach, with a CV sheet on the sand
APP_ID = "BlueShrimp.SeaV"  # Windows taskbar identity
TAGLINE = "Un CV qui vous ressemble"
WINDOW_TITLE = f"{APP_NAME}[*]"  # [*] is Qt's "unsaved changes" mark

ASSETS = Path(__file__).resolve().parent / "assets"
CYAN = "#27E0FF"  # border.focus
ABYSS = "#082D4D"  # fields
SURFACE = "#123A50"  # secondary buttons
ACTION = "#078BCE"  # primary action edge; the fill is darker so that white text keeps 5:1
LINE = "#1F5470"  # quiet, decorative borders
INPUT_LINE = "#3A82A8"  # borders of fields and check boxes: 3:1 against their surroundings (WCAG 1.4.11)
INPUT_HOVER = "#6FB8DA"
TEXT = "#E0F2FC"
MUTED = "#ACBCE4"
ERROR = "#FFB3BD"
SUCCESS = "#8FF0C0"
WARNING = "#FFD27A"
# Cheerful accents, one per family of pages; they colour small markers only, never the reading surfaces.
ACCENT_INFO = "#27E0FF"
ACCENT_CV = "#FFB454"
ACCENT_LOOK = "#FF8FA3"
ACCENT_OUT = "#8FF0C0"
DISABLED_ICON = "#6C86A0"


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 20, 24, 32, 48, 64, 128):
        icon.addFile(str(ASSETS / "branding" / f"icon-{size}.png"))
    return icon


def background() -> QPixmap:
    """Sea floor painted behind the window (assets/backgrounds); null if missing."""
    return QPixmap(str(ASSETS / "backgrounds" / "ocean.webp"))


def title_font() -> str:
    font_id = QFontDatabase.addApplicationFont(str(ASSETS / "fonts" / "chakra-petch-bold.ttf"))
    families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
    return families[0] if families else "Consolas"


def _ratio() -> float:
    screen = QGuiApplication.primaryScreen()
    return max(1.0, screen.devicePixelRatio()) if screen else 1.0


def mascot(size: int) -> QPixmap:
    """The mascot reduced to `size` logical pixels (smooth, sharp on high-DPI screens)."""
    source = QPixmap(str(ASSETS / "branding" / MASCOT))
    if source.isNull():
        return source
    ratio = _ratio()
    pixmap = source.scaled(
        round(size * ratio),
        round(size * ratio),
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def glyph(kind: str) -> QIcon:
    """ReefKit's copper pixel-art icon (assets/icons): "close" (also "remove")."""
    path = ASSETS / "icons" / f"{'close' if kind == 'remove' else kind}.png"
    return QIcon(str(path)) if path.is_file() else QIcon()


def _drawn_icon(size: int, draw, normal: str, disabled: str | None = None) -> QIcon:
    """Vector icon: `draw(painter, color)` paints on a `size` square, once per state (normal, disabled)."""
    icon = QIcon()
    ratio = _ratio()
    for color, mode in ((normal, QIcon.Mode.Normal), (disabled, QIcon.Mode.Disabled)):
        if color is None:
            continue
        pixmap = QPixmap(round(size * ratio), round(size * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw(painter, QColor(color))
        painter.end()
        icon.addPixmap(pixmap, mode)
    return icon


def line_icon(name: str, color: str = TEXT, size: int = 18) -> QIcon:
    """A line icon of assets/icons/<name>.svg (64 grid, stroke in `currentColor`), tinted and greyed when disabled."""
    path = ASSETS / "icons" / f"{name}.svg"
    if not path.is_file():
        return QIcon()
    source = path.read_text(encoding="utf-8")

    def draw(painter: QPainter, tint: QColor) -> None:
        svg = QByteArray(source.replace("currentColor", tint.name()).encode("utf-8"))
        QSvgRenderer(svg).render(painter, QRectF(0, 0, size, size))

    return _drawn_icon(size, draw, color, DISABLED_ICON)


def nav_icon(name: str, size: int = 28) -> QIcon:
    """The ReefKit illustration assets/icons/nav-<name>.png when the suite has one, else the cyan line icon <name>.svg."""
    path = ASSETS / "icons" / f"nav-{name}.png"
    return QIcon(str(path)) if path.is_file() else line_icon(name, CYAN, size)


def eye_icon(shown: bool) -> QIcon:
    """Open eye (cyan) when the element is shown, closed eye with lashes (grey) when it is hidden."""

    def draw(painter: QPainter, color: QColor) -> None:
        painter.setPen(QPen(color, 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        outline = QPainterPath(QPointF(2, 11))
        if shown:
            outline.quadTo(11, 1, 20, 11)
            outline.quadTo(11, 21, 2, 11)
            painter.drawPath(outline)
            painter.setBrush(color)
            painter.drawEllipse(QPointF(11, 11), 3.2, 3.2)
        else:
            outline.quadTo(11, 19, 20, 11)
            painter.drawPath(outline)
            for x1, y1, x2, y2 in ((5.5, 13.6, 4, 16.6), (11, 15.1, 11, 18.4), (16.5, 13.6, 18, 16.6)):
                painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    return _drawn_icon(22, draw, CYAN if shown else "#7B92AD")


def grip_icon() -> QIcon:
    """Six dots in two columns: the handle that a row is dragged by."""

    def draw(painter: QPainter, color: QColor) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        for x in (6.5, 11.5):
            for y in (5, 11, 17):
                painter.drawEllipse(QPointF(x, y), 1.7, 1.7)

    return _drawn_icon(18, draw, "#7FA4BE")


def check_icon(done: bool, size: int = 26) -> QIcon:
    """A green disc with a tick when the step is done, an empty ring when it is still to do."""

    def draw(painter: QPainter, color: QColor) -> None:
        box = QRectF(2, 2, size - 4, size - 4)
        if done:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(box)
            tick = QPainterPath(QPointF(size * 0.29, size * 0.52))
            tick.lineTo(size * 0.44, size * 0.67)
            tick.lineTo(size * 0.72, size * 0.35)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(
                QPen(QColor("#04182a"), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            )
            painter.drawPath(tick)
        else:
            painter.setPen(QPen(color, 2.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(box)

    return _drawn_icon(size, draw, SUCCESS if done else "#7FA4BE")


SEVERITY_COLORS = {"bloquant": ERROR, "a_verifier": WARNING, "conseil": "#9FE3F5", "ok": SUCCESS}


def severity_icon(severity: str, size: int = 22) -> QIcon:
    """A shape per severity, so that it never rests on colour alone: a disc with a cross (bloquant), a triangle with
    an exclamation mark (à vérifier), a ring with an "i" (conseil), a disc with a tick (nothing to say: "ok")."""
    if severity == "ok":
        return check_icon(True, size)

    def draw(painter: QPainter, color: QColor) -> None:
        box = QRectF(2, 2, size - 4, size - 4)
        ink = QColor("#04182a")
        pen = QPen(ink, max(2.0, size / 10), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        centre = size / 2
        if severity == "bloquant":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(box)
            painter.setPen(pen)
            reach = size * 0.17
            painter.drawLine(QPointF(centre - reach, centre - reach), QPointF(centre + reach, centre + reach))
            painter.drawLine(QPointF(centre - reach, centre + reach), QPointF(centre + reach, centre - reach))
        elif severity == "a_verifier":
            triangle = QPainterPath(QPointF(centre, 2.5))
            triangle.lineTo(size - 2.5, size - 3.5)
            triangle.lineTo(2.5, size - 3.5)
            triangle.closeSubpath()
            painter.setPen(QPen(color, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(color)
            painter.drawPath(triangle)
            painter.setPen(pen)
            painter.drawLine(QPointF(centre, size * 0.38), QPointF(centre, size * 0.64))
            painter.drawPoint(QPointF(centre, size * 0.80))
        else:
            painter.setPen(QPen(color, 2.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(box)
            painter.setPen(QPen(color, max(2.0, size / 10), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(centre, size * 0.45), QPointF(centre, size * 0.70))
            painter.drawPoint(QPointF(centre, size * 0.30))

    return _drawn_icon(size, draw, SEVERITY_COLORS[severity])


def arrow_icon(direction: str, size: int = 20) -> QIcon:
    """Chevron ("up", "down") or arrow with a shaft ("left", "right"); dimmed when the button is disabled."""
    dx, dy = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}[direction]
    shaft = direction in ("left", "right")

    def draw(painter: QPainter, color: QColor) -> None:
        painter.setPen(QPen(color, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        centre, reach = size / 2, size * (0.3 if shaft else 0.2)

        def point(along: float, across: float) -> QPointF:  # along the arrow, then across it
            return QPointF(centre + along * dx - across * dy, centre + along * dy + across * dx)

        head = reach * 0.8 if shaft else reach
        painter.drawPolyline([point(reach - head, -head), point(reach, 0), point(reach - head, head)])
        if shaft:
            painter.drawLine(point(-reach, 0), point(reach, 0))

    return _drawn_icon(size, draw, "#9FE3F5", "#4A6580")


def star_icon(size: int = 16) -> QIcon:
    """A filled copper star: what marks the main language (the font may not have a star of its own)."""

    def draw(painter: QPainter, color: QColor) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        centre = size / 2
        points = [
            QPointF(
                centre + (size / 2 - 1) * (1 if i % 2 == 0 else 0.45) * math.sin(i * math.pi / 5),
                centre - (size / 2 - 1) * (1 if i % 2 == 0 else 0.45) * math.cos(i * math.pi / 5),
            )
            for i in range(10)
        ]
        painter.drawPolygon(points)

    return _drawn_icon(size, draw, ACCENT_CV)


def palette() -> QPalette:
    """Dark palette for the widgets that the stylesheet does not reach (colour dialog, spin boxes)."""
    result = QPalette()
    roles = {
        QPalette.ColorRole.Window: "#061D30",
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: ABYSS,
        QPalette.ColorRole.AlternateBase: "#0A2A47",
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: SURFACE,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.Highlight: "#087CAC",
        QPalette.ColorRole.HighlightedText: "#FFFFFF",
        QPalette.ColorRole.PlaceholderText: "#8FA7C0",
        QPalette.ColorRole.ToolTipBase: "#08253D",
        QPalette.ColorRole.ToolTipText: "#D8EEFF",
        QPalette.ColorRole.Link: CYAN,
        QPalette.ColorRole.BrightText: "#FFFFFF",
    }
    for role, color in roles.items():
        result.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        result.setColor(QPalette.ColorGroup.Disabled, role, QColor("#7B92AD"))
    return result


def stylesheet(font: str) -> str:
    return f"""
    QWidget {{ color: {TEXT}; font-family: 'Segoe UI'; font-size: 14px; }}
    QWidget#window {{ background: transparent; }}
    QDialog, QMessageBox, QInputDialog, QColorDialog {{ background: #061d30; }}
    QLabel {{ background: transparent; }}
    QScrollArea {{ background: transparent; border: none; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    QWidget#pageBody {{ background: transparent; }}

    QFrame#card {{ background: rgba(2, 20, 38, 218); border: 2px solid #1f6a8f; border-radius: 15px; }}
    QFrame#subcard {{ background: rgba(16, 43, 72, 140); border: 2px solid #2a6285; border-radius: 11px; }}
    QFrame#sidebar {{ background: rgba(2, 18, 34, 235); border: 1px solid #164969; border-radius: 15px; }}
    QFrame#hero {{ background: rgba(4, 38, 66, 225); border: 1px solid #1d6a8c; border-radius: 15px; }}
    QFrame#info {{ background: rgba(8, 60, 96, 170); border: 2px solid #1d6a8c; border-radius: 11px; }}
    QFrame#visRow {{ background: rgba(8, 45, 77, 200); border: 1px solid {LINE}; border-radius: 9px; }}
    QFrame#visRow[off="true"] {{ background: rgba(4, 26, 46, 160); border: 1px dashed #2a5470; }}
    QFrame#visRow[off="true"] QLabel {{ color: #7b92ad; }}
    QFrame#visRow[active="true"] {{ border: 2px solid {CYAN}; }}
    QFrame#visRow[dragging="true"] {{ background: rgba(6, 63, 102, 120); border: 2px dashed #13caed; }}
    QFrame#dropLine {{ background: {CYAN}; border: none; border-radius: 2px; }}
    QLabel#rowNote {{ color: {WARNING}; font-size: 12px; font-weight: 600; }}
    QFrame#visRow[off="true"] QLabel#rowNote {{ color: {WARNING}; }}
    QFrame#cvRow {{ background: rgba(8, 45, 77, 200); border: 1px solid {LINE}; border-radius: 12px; }}
    QFrame#libraryBar {{ background: rgba(2, 20, 38, 218); border: 1px solid #1f6a8f; border-radius: 13px; }}
    QFrame#viewSwitch {{ background: rgba(8, 45, 77, 235); border: 1px solid {LINE}; border-radius: 10px; }}
    QToolButton#viewToggle {{ background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 0; }}
    QToolButton#viewToggle:hover {{ background: #0c3655; }}
    QToolButton#viewToggle:checked {{ background: #063f66; border: 1px solid #13caed; }}
    QToolButton#viewToggle:focus {{ border: 2px solid {CYAN}; }}
    QLabel#libraryCount {{ color: {MUTED}; font-weight: 600; padding-left: 6px; }}
    QLabel#reorderHint {{ color: {MUTED}; font-size: 12px; padding-left: 4px; }}
    QPushButton#quiet {{ background: transparent; border: 1px solid transparent; color: {CYAN}; padding: 4px 8px; min-height: 28px; }}
    QPushButton#quiet:hover {{ border-color: {LINE}; background: rgba(18, 58, 80, 210); }}
    QPushButton#quiet:focus {{ border: 2px solid {CYAN}; padding: 3px 7px; }}
    QFrame#selectionBar {{ background: #063f66; border: 1px solid #13caed; border-radius: 12px; }}
    QLabel#selectionCount {{ font-weight: 700; color: #bfeeff; }}
    QToolButton#barButton, QToolButton#barDanger {{ background: rgba(8, 45, 77, 235); border: 1px solid {LINE}; border-radius: 8px; padding: 4px 10px; min-height: 22px; color: {TEXT}; }}
    QToolButton#barButton:hover, QToolButton#barDanger:hover {{ background: #0c3655; border-color: {CYAN}; }}
    QToolButton#barButton:focus, QToolButton#barDanger:focus {{ border: 2px solid {CYAN}; padding: 3px 9px; }}
    QToolButton#barButton:disabled, QToolButton#barDanger:disabled {{ color: #7b92ad; background: rgba(8, 30, 52, 160); border-color: #1b4560; }}
    QToolButton#barButton::menu-indicator {{ image: none; width: 0; }}
    QToolButton#barDanger {{ color: {ERROR}; }}
    QToolButton#barDanger:hover {{ border-color: #ff8b9b; }}
    QFrame#cvTile {{ background: rgba(8, 45, 77, 200); border: 2px solid rgba(31, 84, 112, 170); border-radius: 12px; }}
    QFrame#cvTile:hover {{ background: #0c3655; border-color: #2a6285; }}
    QFrame#cvTile[selected="true"] {{ background: #063f66; border-color: {CYAN}; }}
    QFrame#cvTile:focus {{ border-color: #ffffff; }}
    QFrame#cvTile[dragging="true"] {{ background: rgba(6, 63, 102, 110); border: 2px dashed #13caed; }}
    QFrame#exportRow {{ background: rgba(8, 45, 77, 200); border: 1px solid {LINE}; border-radius: 10px; }}
    QFrame#exportRow:hover {{ background: #0c3655; border-color: #2a6285; }}
    QLabel#exportName {{ background: transparent; color: {TEXT}; font-size: 14px; font-weight: 700; }}
    QFrame#exportList {{ background: rgba(3, 26, 48, 170); border: 1px solid {LINE}; border-radius: 12px; }}
    QFrame#listHead {{ background: transparent; border: none; border-bottom: 1px solid #1f5470; }}
    QFrame#cvRow {{ background: transparent; border: none; border-bottom: 1px solid rgba(31, 84, 112, 120); }}
    QFrame#cvRow:hover {{ background: rgba(12, 54, 85, 170); }}
    QFrame#cvRow[selected="true"] {{ background: rgba(8, 72, 112, 200); }}
    QFrame#formatCard {{ background: rgba(8, 45, 77, 200); border: 1px solid {LINE}; border-radius: 10px; }}
    QFrame#formatCard:hover {{ background: #0c3655; border-color: #2a6285; }}
    QFrame#formatCard[selected="true"] {{ background: #063f66; border: 1px solid {CYAN}; }}
    QLabel#selectionCount {{ color: {CYAN}; font-size: 15px; font-weight: 700; }}
    QFrame#qualityPill {{ border-radius: 11px; border: 1px solid {LINE}; background: rgba(4, 30, 52, 235); }}
    QFrame#qualityPill QLabel {{ font-size: 12px; font-weight: 700; color: {TEXT}; }}
    QFrame#qualityPill[level="ok"] {{ background: rgba(14, 70, 52, 235); border-color: #3f9a73; }}
    QFrame#qualityPill[level="ok"] QLabel {{ color: #8ff0c4; }}
    QFrame#qualityPill[level="a_verifier"] {{ background: rgba(60, 50, 12, 235); border-color: #c9a23a; }}
    QFrame#qualityPill[level="a_verifier"] QLabel {{ color: {WARNING}; }}
    QFrame#qualityPill[level="bloquant"] {{ background: rgba(60, 24, 30, 235); border-color: #d06a7a; }}
    QFrame#qualityPill[level="bloquant"] QLabel {{ color: #ffc3cb; }}
    QFrame#banner {{ border-radius: 10px; border: 1px solid {LINE}; background: rgba(4, 30, 52, 235); }}
    QFrame#banner QLabel {{ font-size: 14px; font-weight: 600; color: {TEXT}; }}
    QFrame#banner[level="ok"] {{ background: rgba(14, 70, 52, 235); border-color: #3f9a73; }}
    QFrame#banner[level="a_verifier"] {{ background: rgba(60, 50, 12, 235); border-color: #c9a23a; }}
    QFrame#banner[level="bloquant"] {{ background: rgba(60, 24, 30, 235); border-color: #d06a7a; }}
    QFrame#hairline {{ background: #1f5470; border: none; min-height: 1px; max-height: 1px; }}
    QFrame#tabRow {{ background: transparent; border: none; border-bottom: 1px solid rgba(39, 220, 255, 110); }}
    QFrame#tabStrip {{ background: rgba(2, 20, 38, 235); border: 1px solid #1f6a8f; border-bottom: none; border-top-left-radius: 12px; border-top-right-radius: 12px; }}
    QPushButton#tab {{ background: transparent; border: 1px solid transparent; border-radius: 9px; min-height: 36px; padding: 0 18px; font-size: 15px; font-weight: 600; }}
    QPushButton#tab:hover {{ background: #0c3655; }}
    QPushButton#tab:checked {{ background: rgba(6, 63, 102, 235); border: 1px solid #13caed; color: #27dcff; }}
    QPushButton#tab:focus {{ border: 2px solid {CYAN}; }}
    QFrame#exportsFooter {{ background: rgba(2, 20, 38, 190); border: 1px solid #1f5470; border-radius: 10px; }}
    QToolButton#moreButton {{ background: transparent; border: 1px solid transparent; border-radius: 8px; color: {TEXT}; font-size: 20px; font-weight: 700; padding: 0 0 6px 0; }}
    QToolButton#moreButton::menu-indicator {{ image: none; width: 0; }}
    QToolButton#moreButton:hover {{ background: #0c3655; border-color: #2a6285; }}
    QToolButton#moreButton:focus {{ border: 2px solid {CYAN}; }}
    QLabel#saveState {{ color: {TEXT}; font-weight: 600; font-size: 13px; }}
    QLabel#saveState[level="warning"] {{ color: {WARNING}; }}
    QLabel#tileName {{ font-weight: 700; font-size: 14px; color: {TEXT}; background: transparent; }}
    QLabel#tileTitle {{ color: {MUTED}; font-size: 13px; background: transparent; }}
    QLabel#badge {{ background: rgba(6, 63, 102, 235); border: 1px solid #13caed; border-radius: 10px; color: #bfeeff; font-size: 12px; font-weight: 700; padding: 0 9px; min-height: 20px; max-height: 20px; }}
    QLabel#badge[format="ats"] {{ background: rgba(60, 50, 12, 235); border: 1px solid #c9a23a; color: {WARNING}; }}
    QPushButton#danger {{ color: {ERROR}; }}
    QPushButton#danger:hover {{ border-color: #ff8b9b; }}
    QPushButton#danger:disabled {{ color: #7b92ad; }}
    QFrame#pageHeader {{ background: rgba(2, 18, 34, 215); border: 2px solid #1f6a8f; border-radius: 15px; }}
    QFrame#swatch {{ border: 1px solid {LINE}; border-radius: 7px; }}

    QLabel#tagline {{ color: {MUTED}; font-size: 13px; }}
    QLabel#pageTitle {{ font-family: '{font}'; font-size: 26px; font-weight: bold; color: {TEXT}; }}
    QLabel#heroTitle {{ font-family: '{font}'; font-size: 28px; font-weight: bold; color: {TEXT}; }}
    QLabel#subtitle {{ color: {MUTED}; font-size: 14px; }}
    QLabel#cardTitle {{ font-family: '{font}'; font-size: 19px; font-weight: bold; color: {TEXT}; }}
    QLabel#subTitle {{ font-size: 15px; font-weight: 600; color: {TEXT}; }}
    QLabel#navGroup {{ color: #9fbfd4; font-size: 12px; font-weight: 700; padding: 8px 0 2px 12px; }}
    QLabel#hint, QLabel#muted {{ color: {MUTED}; font-size: 13px; }}
    QPushButton[sidePreview="true"]:checked {{ background: #063f66; border: 1px solid #13caed; color: #27dcff; }}
    QFrame#sideDock {{ background: rgba(2, 20, 38, 218); border: 2px solid #1f6a8f; border-radius: 15px; }}
    QSplitter::handle {{ background: transparent; }}
    QFrame#info QLabel#subTitle {{ color: #9fe3f5; }}
    QLabel#field {{ color: #cfe4f3; font-size: 13px; font-weight: 600; padding-left: 2px; }}
    QPushButton#chip {{ font-size: 14px; font-weight: 700; color: #04182a; border: 2px solid transparent; border-radius: 15px; padding: 0 16px; min-height: 30px; }}
    QPushButton#chip:hover {{ border-color: #ffffff; }}
    QPushButton#chip:focus {{ border: 2px solid #ffffff; }}
    QLabel#status {{ color: #21dafa; font-weight: 600; font-size: 14px; }}
    QLabel#status[level="success"] {{ color: {SUCCESS}; }}
    QLabel#status[level="error"] {{ color: {ERROR}; }}
    QLabel#dirty {{ color: {WARNING}; font-weight: 600; font-size: 13px; }}
    QFrame#demoBanner {{ background: #3a2f12; border: 1px solid {WARNING}; border-radius: 9px; }}
    QLabel#demoText {{ color: {WARNING}; font-weight: 600; }}
    QLabel#error {{ color: {ERROR}; font-size: 13px; font-weight: 600; }}

    QPushButton {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 9px; padding: 0 16px; min-height: 36px; font-weight: 600; }}
    QPushButton:hover {{ background: #184a66; border-color: #2f7396; }}
    QPushButton:pressed {{ background: #0d3045; }}
    QPushButton:focus, QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QToolButton:focus {{ border: 1px solid {CYAN}; }}
    QPushButton:disabled {{ background: #14354d; color: #7b92ad; border-color: #204762; }}
    QPushButton#primary {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #0676b0, stop:1 #0560c0); color: #ffffff; border: 1px solid {ACTION}; min-height: 40px; padding: 0 22px; }}
    QPushButton#primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #0678b6, stop:1 #0568cc); border-color: #6fdcff; }}
    QPushButton#primary:pressed {{ background: #05669a; border-color: #0676b0; }}
    QPushButton#primary:focus {{ border: 2px solid #9fe8ff; }}
    QPushButton#primary:disabled {{ background: #14354d; color: #7b92ad; border-color: #204762; }}
    QPushButton#add {{ background: rgba(8, 45, 77, 235); border: 1px dashed #2f7396; color: #cfeeff; }}
    QPushButton#add:hover {{ background: #0e3a5c; border: 1px solid {CYAN}; }}
    QPushButton#add:focus {{ background: #0e3a5c; border: 2px solid {CYAN}; }}
    QPushButton#link {{ background: transparent; border: 1px solid transparent; color: #9fe3f5; padding: 0 8px; min-height: 28px; font-weight: 600; }}
    QPushButton#link:hover {{ color: #ffffff; text-decoration: underline; }}
    QPushButton#link:focus {{ border: 1px solid {CYAN}; }}
    QPushButton#nav {{ background: transparent; border: 1px solid transparent; border-left: 4px solid transparent; border-radius: 10px; text-align: left; padding: 0 10px 0 6px; min-height: 42px; font-size: 15px; font-weight: 600; color: #cfe4f3; }}
    QPushButton#nav:hover {{ background: rgba(12, 54, 85, 210); color: #ffffff; }}
    QPushButton#nav:checked {{ background: rgba(6, 63, 102, 220); border: 1px solid transparent; border-left: 4px solid #13caed; color: #27dcff; }}
    QPushButton#nav:focus {{ border: 2px solid {CYAN}; }}
    QPushButton#nav[collapsed="true"] {{ padding: 0; text-align: center; }}
    QToolButton#sideToggle {{ border: 1px solid transparent; border-radius: 8px; padding: 4px; }}
    QToolButton#sideToggle:hover {{ background: rgba(12, 54, 85, 210); border-color: {LINE}; }}
    QPushButton#cardFold {{ background: transparent; border: none; border-left: 4px solid {CYAN}; border-radius: 0; text-align: left; padding: 0 6px 0 10px; min-height: 28px; font-family: '{font}'; font-size: 19px; font-weight: bold; color: {TEXT}; }}
    QPushButton#cardFold:hover {{ color: #ffffff; background: rgba(12, 54, 85, 120); }}
    QPushButton#cardFold:focus {{ border: 1px solid {CYAN}; border-left: 4px solid {CYAN}; }}
    QPushButton#spaceTab {{ background: rgba(8, 45, 77, 235); border: 1px solid {LINE}; border-radius: 17px; padding: 0 16px; min-height: 32px; font-weight: 700; }}
    QPushButton#spaceTab:hover {{ background: #0e3a5c; }}
    QPushButton#spaceTab:checked {{ background: rgba(6, 63, 102, 235); border: 1px solid #13caed; color: #27dcff; }}
    QPushButton#spaceTab:focus {{ border: 2px solid {CYAN}; }}
    QPushButton#spaceAdd {{ background: transparent; border: 1px dashed #2f7396; border-radius: 17px; padding: 0 14px; min-height: 32px; color: #cfeeff; }}
    QPushButton#spaceAdd:hover {{ background: #0e3a5c; border: 1px solid {CYAN}; }}
    QPushButton#spaceAdd:focus {{ border: 2px solid {CYAN}; }}
    QPushButton#tab {{ background: rgba(8, 45, 77, 235); border: 1px solid {LINE}; border-radius: 17px; padding: 0 16px; min-height: 32px; }}
    QPushButton#tab:hover {{ background: #0e3a5c; }}
    QPushButton#tab:checked {{ background: rgba(6, 63, 102, 235); border: 1px solid #13caed; color: #27dcff; }}
    QPushButton#tab:focus {{ border: 2px solid {CYAN}; }}
    QPushButton#step {{ background: rgba(8, 45, 77, 205); border: 1px solid #2a6285; border-radius: 12px; padding: 0; min-height: 66px; text-align: left; }}
    QPushButton#step:hover {{ background: #0e3a5c; border-color: #2f7396; }}
    QPushButton#step:focus {{ border: 2px solid {CYAN}; }}
    QPushButton#step[done="true"] {{ background: rgba(4, 30, 52, 190); border-color: #1f5470; }}
    QPushButton#step QLabel#stepTitle {{ font-size: 15px; font-weight: 700; color: {TEXT}; }}
    QPushButton#step[done="true"] QLabel#stepTitle {{ color: #bfe9d4; }}
    QLabel#ringValue {{ font-family: '{font}'; font-size: 22px; font-weight: bold; color: {TEXT}; }}
    QPushButton#segment {{ border-radius: 0; min-height: 34px; padding: 0 16px; background: rgba(8, 45, 77, 235); }}
    QPushButton#segment[position="first"] {{ border-top-left-radius: 9px; border-bottom-left-radius: 9px; }}
    QPushButton#segment[position="last"] {{ border-top-right-radius: 9px; border-bottom-right-radius: 9px; }}
    QPushButton#segment:hover {{ background: #0e3a5c; }}
    QPushButton#segment:checked {{ background: rgba(6, 63, 102, 235); border: 1px solid #13caed; color: #27dcff; }}
    QPushButton#segment:focus {{ border: 2px solid {CYAN}; }}
    QFrame#previewPane {{ background: rgba(2, 20, 38, 218); border: 2px solid #1f6a8f; border-radius: 15px; }}
    QLabel#previewMessage {{ color: {MUTED}; font-size: 15px; padding: 16px; }}
    QLabel#previewMessage[level="error"] {{ color: {ERROR}; }}
    QLabel#previewStatus {{ color: {MUTED}; font-size: 14px; font-weight: 600; }}
    QLabel#previewStatus[level="ok"] {{ color: {SUCCESS}; }}
    QLabel#previewStatus[level="warn"] {{ color: {WARNING}; }}
    QLabel#previewStatus[level="error"] {{ color: {ERROR}; }}
    QLabel#fillText {{ color: {TEXT}; font-size: 13px; font-weight: 600; }}
    QLabel#fillRoom {{ color: {MUTED}; font-size: 12px; }}
    QProgressBar#fillBar {{ background: rgba(8, 45, 77, 230); border: 1px solid {LINE}; border-radius: 4px; }}
    QProgressBar#fillBar::chunk {{ border-radius: 3px; background: #6FB8DA; }}
    QProgressBar#fillBar[level="equilibre"]::chunk {{ background: #3FCF8E; }}
    QProgressBar#fillBar[level="juste"]::chunk {{ background: #FFB454; }}
    QProgressBar#fillBar[level="depasse"]::chunk {{ background: #FF6B81; }}
    QFrame#findingRow {{ background: rgba(8, 45, 77, 200); border: 1px solid {LINE}; border-left: 5px solid #9fe3f5; border-radius: 10px; }}
    QFrame#findingRow[severity="bloquant"] {{ border-left-color: {ERROR}; }}
    QFrame#findingRow[severity="a_verifier"] {{ border-left-color: {WARNING}; }}
    QLabel#severityWord {{ font-size: 12px; font-weight: 800; color: #9fe3f5; }}
    QLabel#severityWord[severity="bloquant"] {{ color: {ERROR}; }}
    QLabel#severityWord[severity="a_verifier"] {{ color: {WARNING}; }}
    QLabel#findingTitle {{ font-size: 15px; font-weight: 700; color: {TEXT}; }}
    QLabel#findingText {{ color: #c9deec; font-size: 13px; }}
    QLabel#qualityHeading {{ font-size: 16px; font-weight: 700; color: {TEXT}; }}
    QFrame#qualityBadge {{ background: rgba(4, 30, 52, 235); border: 1px solid {LINE}; border-radius: 10px; }}
    QFrame#qualityBadge[level="bloquant"] {{ border-color: #ff8b9b; }}
    QFrame#qualityBadge[level="a_verifier"] {{ border-color: #c9a23a; }}
    QFrame#qualityBadge[level="ok"] {{ border-color: #3f9a73; }}
    QFrame#qualityBadge QLabel {{ font-size: 12px; font-weight: 700; color: {TEXT}; }}
    QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 7px; padding: 3px; }}
    QToolButton:hover {{ background: rgba(18, 58, 80, 210); border-color: {LINE}; }}
    QToolButton#eye, QToolButton#move {{ border: 1px solid {LINE}; background: rgba(8, 45, 77, 235); }}
    QToolButton#eye:hover, QToolButton#move:hover {{ background: #0e3a5c; border-color: {CYAN}; }}
    QToolButton#eye:checked {{ border-color: #13caed; }}
    QToolButton#eye:focus, QToolButton#move:focus, QToolButton#eye:checked:focus {{ border: 2px solid {CYAN}; }}
    QToolButton#move:disabled {{ background: rgba(8, 30, 52, 160); border-color: #1b4560; }}
    QToolButton#help {{ background: rgba(8, 45, 77, 235); border: 1px solid {INPUT_LINE}; border-radius: 13px; color: #9fe3f5; font-weight: 800; padding: 0; }}
    QToolButton#help:hover {{ background: #0e3a5c; border-color: {CYAN}; color: #ffffff; }}
    QToolButton#help:focus {{ border: 2px solid {CYAN}; }}
    QToolButton#remove {{ background: rgba(8, 45, 77, 235); border: 1px solid rgba(224, 242, 252, 110); }}
    QToolButton#remove:hover, QToolButton#remove:focus {{ background: #0e3a5c; border-color: {CYAN}; }}

    QLineEdit, QPlainTextEdit, QComboBox {{ background: {ABYSS}; border: 1px solid {INPUT_LINE}; border-radius: 8px; padding: 0 9px; min-height: 32px; selection-background-color: #087cac; }}
    QPlainTextEdit {{ padding: 5px 7px; }}
    QLineEdit:hover, QPlainTextEdit:hover, QComboBox:hover {{ border-color: {INPUT_HOVER}; }}
    QLineEdit:hover:focus, QPlainTextEdit:hover:focus, QComboBox:hover:focus {{ border-color: {CYAN}; }}
    QLineEdit[invalid="true"] {{ border: 1px solid #ff8b9b; }}
    QComboBox {{ padding-right: 30px; }}
    QComboBox::drop-down {{ border: none; width: 0; }}
    QComboBox QAbstractItemView {{ background: {ABYSS}; border: 1px solid {LINE}; selection-background-color: #126184; selection-color: #ffffff; outline: 0; padding: 4px; }}
    QRadioButton {{ spacing: 10px; padding: 3px 0; }}
    QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 9px; border: 2px solid {INPUT_LINE}; background: {ABYSS}; }}
    QRadioButton::indicator:checked {{ border: 2px solid {CYAN}; background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0 {CYAN}, stop:0.55 {CYAN}, stop:0.6 {ABYSS}, stop:1 {ABYSS}); }}
    QRadioButton:focus {{ color: #ffffff; }}
    QRadioButton::indicator:focus {{ border-color: #ffffff; }}
    QLabel#scopeTag {{ background: rgba(6, 63, 102, 235); border: 1px solid #13caed; border-radius: 10px; color: #bfeeff; font-size: 12px; font-weight: 700; padding: 0 9px; min-height: 20px; max-height: 20px; }}
    QLabel#scopeTag[scope="format-ats"] {{ background: rgba(60, 50, 12, 235); border: 1px solid #c9a23a; color: {WARNING}; }}
    QLabel#scopeTag[scope="unique"] {{ background: rgba(70, 38, 12, 240); border: 1px solid #d9904f; color: #ffd3a6; }}
    QLabel#scopeTag[scope="ai"] {{ background: rgba(40, 30, 86, 240); border: 1px solid #9c86f0; color: #ddd3ff; }}
    QLabel#scopeTag[scope="library"] {{ background: rgba(60, 50, 12, 235); border: 1px solid #c9a23a; color: {WARNING}; }}
    QLabel#scopeTag[scope="archived"] {{ background: rgba(60, 24, 30, 235); border: 1px solid #d06a7a; color: #ffc3cb; }}
    QSlider::groove:horizontal {{ height: 8px; background: #112f4e; border: 1px solid #214967; border-radius: 5px; }}
    QSlider::sub-page:horizontal {{ background: #16c7ea; border-radius: 5px; }}
    QSlider::handle:horizontal {{ width: 20px; height: 20px; margin: -8px 0; border-radius: 11px; background: #e8edff; border: 2px solid {CYAN}; }}
    QSlider::handle:horizontal:hover {{ background: #ffffff; }}
    QSlider:focus {{ border: none; }}
    QSlider::handle:horizontal:focus {{ background: {CYAN}; border-color: #ffffff; }}
    QProgressBar {{ background: #112f4e; border: 1px solid #214967; border-radius: 6px; max-height: 12px; min-height: 12px; }}
    QProgressBar::chunk {{ background: #16c7ea; border-radius: 5px; }}
    QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: #235b78; border-radius: 4px; min-height: 36px; }}
    QScrollBar::handle:vertical:hover {{ background: #2f7396; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QMenuBar {{ background: rgba(2, 16, 30, 235); color: {TEXT}; border-bottom: 1px solid #164969; padding: 2px 6px; }}
    QMenuBar::item {{ background: transparent; padding: 6px 12px; border-radius: 7px; }}
    QMenuBar::item:selected, QMenuBar::item:pressed {{ background: #0e4a6e; }}
    QMenuBar::item:disabled {{ color: #7b92ad; }}
    QMenu::item:disabled {{ color: #7b92ad; }}
    QMenu::separator {{ height: 1px; background: {LINE}; margin: 4px 8px; }}
    QMenu {{ background: #061D30; border: 1px solid #2a6285; border-radius: 10px; padding: 6px; }}
    QMenu::item {{ padding: 7px 22px; border-radius: 7px; }}
    QMenu::item:selected {{ background: #0e4a6e; color: {TEXT}; }}
    QToolTip {{ background: #08253d; color: #d8eeff; border: 1px solid #2d718b; padding: 4px; }}
    """
