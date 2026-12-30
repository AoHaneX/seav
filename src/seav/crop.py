"""The geometry of the crop tool: a selection of a fixed shape that moves and zooms inside a picture (pure, no Qt).

The selection always has the same width over height (`ratio`: the banner's, or 1 for the photo). At zoom 1 it is the
biggest such rectangle that fits in the picture; zooming in makes it smaller. It never leaves the picture.
"""

from __future__ import annotations

from dataclasses import dataclass

MAX_ZOOM = 8.0
ZOOM_STEP = 1.1  # one press of + or -
MOVE_STEP = 0.02  # an arrow moves the selection by this share of the picture, five times more with Shift


@dataclass
class CropBox:
    width: float  # the picture, in pixels
    height: float
    ratio: float  # width / height of the selection
    zoom: float = 1.0
    x: float = -1.0  # top-left corner of the selection (negative at the start: centred)
    y: float = -1.0

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0 or self.ratio <= 0:
            raise ValueError("Une image et un format de recadrage ont des dimensions positives.")
        self.zoom = min(MAX_ZOOM, max(1.0, self.zoom))
        base_width, base_height = self.base_size
        if self.x < 0:
            self.x = (self.width - base_width / self.zoom) / 2
        if self.y < 0:
            self.y = (self.height - base_height / self.zoom) / 2
        self.clamp()

    @property
    def base_size(self) -> tuple[float, float]:
        """The selection at zoom 1: the biggest one of this shape that fits in the picture."""
        if self.width / self.height >= self.ratio:
            return self.height * self.ratio, self.height
        return self.width, self.width / self.ratio

    @property
    def size(self) -> tuple[float, float]:
        base_width, base_height = self.base_size
        return base_width / self.zoom, base_height / self.zoom

    @property
    def rect(self) -> tuple[float, float, float, float]:
        """(x, y, width, height) of the selection in picture pixels."""
        width, height = self.size
        return self.x, self.y, width, height

    @property
    def centre(self) -> tuple[float, float]:
        width, height = self.size
        return self.x + width / 2, self.y + height / 2

    def clamp(self) -> None:
        width, height = self.size
        self.x = min(max(0.0, self.x), self.width - width)
        self.y = min(max(0.0, self.y), self.height - height)

    def move(self, dx: float, dy: float) -> None:
        self.x += dx
        self.y += dy
        self.clamp()

    def centre_on(self, x: float, y: float) -> None:
        width, height = self.size
        self.x, self.y = x - width / 2, y - height / 2
        self.clamp()

    def set_zoom(self, zoom: float) -> None:
        """Zoom around the centre of the selection."""
        centre_x, centre_y = self.centre
        self.zoom = min(MAX_ZOOM, max(1.0, zoom))
        self.centre_on(centre_x, centre_y)

    def zoom_by(self, factor: float) -> None:
        self.set_zoom(self.zoom * factor)

    def nudge(self, key: str, big: bool = False) -> None:
        """Move by one keyboard step: key is "left", "right", "up" or "down"."""
        step = MOVE_STEP * (5 if big else 1)
        dx, dy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[key]
        self.move(dx * step * self.width, dy * step * self.height)

    def resize_from(self, corner: str, px: float, py: float) -> None:
        """Drag a corner ("nw", "ne", "sw", "se") to the point (px, py): the opposite corner stays where it is, the shape
        stays the same, the selection stays in the picture and between zoom 1 and `MAX_ZOOM`."""
        right = corner in ("ne", "se")
        down = corner in ("sw", "se")
        width, height = self.size
        anchor_x = self.x if right else self.x + width
        anchor_y = self.y if down else self.y + height
        wanted = max(abs(px - anchor_x), abs(py - anchor_y) * self.ratio)
        room_x = self.width - anchor_x if right else anchor_x
        room_y = (self.height - anchor_y if down else anchor_y) * self.ratio
        base_width = self.base_size[0]
        new_width = min(wanted, room_x, room_y, base_width)
        new_width = max(new_width, base_width / MAX_ZOOM)
        self.zoom = base_width / new_width
        width, height = self.size
        self.x = anchor_x if right else anchor_x - width
        self.y = anchor_y if down else anchor_y - height
        self.clamp()
