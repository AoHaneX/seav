"""Rebuild assets/branding/icon-N.png from the mascot (run again when the mascot or its name changes).

    python scripts/make_icons.py [output_folder]
    python scripts/make_icons.py --ico seav.ico     # Windows icon (16 to 256 px), made at build time

Needs Pillow (extra `build`). The mascot is centred on a transparent square, then reduced to each size.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

BRANDING = Path(__file__).resolve().parent.parent / "src" / "seav" / "assets" / "branding"
SIZES = (16, 20, 24, 32, 48, 64, 128)  # the sizes theme.app_icon() loads


ICO_SIZES = (16, 20, 24, 32, 48, 64, 128, 256)


def mascot_square() -> Image.Image:
    source = Image.open(BRANDING / "mascot.png").convert("RGBA")
    side = max(source.size)
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(source, ((side - source.width) // 2, (side - source.height) // 2))
    return square


def make_ico(destination: Path) -> Path:
    """The executable's icon: the same mascot at every size, never stored as a binary in the repository."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    square = mascot_square()
    frames = [square.resize((size, size), Image.Resampling.LANCZOS) for size in ICO_SIZES]
    frames[-1].save(destination, sizes=[frame.size for frame in frames], append_images=frames[:-1])
    return destination


def main(output: Path = BRANDING) -> None:
    square = mascot_square()
    output.mkdir(parents=True, exist_ok=True)
    for size in SIZES:
        square.resize((size, size), Image.Resampling.LANCZOS).save(output / f"icon-{size}.png")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--ico":
        make_ico(Path(sys.argv[2]))
        raise SystemExit(0)
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else BRANDING)
