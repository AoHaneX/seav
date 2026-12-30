"""The icons come from the ReefKit suite: copied byte for byte, and the line icons really draw something."""

from __future__ import annotations

import hashlib

import pytest
from PySide6.QtGui import QColor, QIcon

from seav import theme

# SHA-256 of the suite's files (reef-design/assets/nav-icons/README.md for the nav icons): the copies must stay identical.
REEFKIT = {
    "nav-home.png": "a96022c2b0cdc508fcf2c0737eba922e60daa528ef5cca2dc5487b64a6c6cbd8",
    "nav-profiles.png": "5ac401f2b244a6901c85e748caedc36a42ad842fa878773faae85862747bf0b7",
    "nav-layers.png": "315fe78b326cacad4dbba3ded43047f53ff64ae6e093907c9b99b14621abd3ec",
    # the copper close icon shared by CoralPick, JellyTimer, PufferPop, SardiPing and SeaKey
    "close.png": "8192b10be22a5a014012bbf743457391cd6890d6229724ea36ea065df235577a",
}
LINE_ICONS = sorted(path.stem for path in (theme.ASSETS / "icons").glob("*.svg"))


@pytest.mark.parametrize("name", REEFKIT)
def test_reefkit_nav_icons_are_the_suite_files_byte_for_byte(name):
    data = (theme.ASSETS / "icons" / name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == REEFKIT[name]


@pytest.mark.parametrize("name", LINE_ICONS)
def test_a_line_icon_draws_in_the_asked_colour_and_greys_out_when_disabled(qt_app, name):
    icon = theme.line_icon(name, "#FF0000", 32)
    for mode, expected in ((QIcon.Mode.Normal, QColor("#FF0000")), (QIcon.Mode.Disabled, QColor(theme.DISABLED_ICON))):
        image = icon.pixmap(32, 32, mode).toImage()
        inked = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())]
        inked = [pixel for pixel in inked if pixel.alpha() > 200]
        assert inked, f"{name} is blank"
        # edges are anti-aliased: the colour is exact only up to the rounding of a half-transparent pixel
        assert all(
            abs(p.red() - expected.red()) + abs(p.green() - expected.green()) + abs(p.blue() - expected.blue()) < 30
            for p in inked
        )
