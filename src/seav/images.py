"""The pictures of the workspace (banner, photo): references, checks on a file the user picks, the store (no Qt).

A picture the user chose is cropped and shrunk by `image_tools` (Qt) and saved as ``images/<id>.jpg`` in the workspace; the
profile (``photo``) and the CVs (``apparence.banniere.image``) only hold its id, ``img-`` and eight hexadecimal digits.
The page printed by the PDF engine embeds it as a ``data:`` address: it never points to a file.

The user's own file is only ever read. `ImageStore` keeps the bytes of every picture of the session in memory: a new
picture is written to the disk only when the document is saved, and a picture nobody uses any more is deleted only then
(after a copy in the backup folder, see `document.save_state`), so that undo can bring it back until the save.
"""

from __future__ import annotations

import base64
import re
import secrets
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

IMAGES_DIR = "images"
EXTENSION = ".jpg"
ID_PATTERN = re.compile(r"img-[0-9a-f]{8}")
MAX_FILE_BYTES = 15 * 1024 * 1024  # a picture file the user picks
MAX_SIDE = 8000  # pixels, either side
MAX_STORED_BYTES = 5 * 1024 * 1024  # a cropped picture of the workspace is far smaller: more is not ours
FORMATS = {"png": b"\x89PNG\r\n\x1a\n", "jpeg": b"\xff\xd8\xff", "webp": b"RIFF"}
FILE_TYPES = "Images (*.png *.jpg *.jpeg *.webp)"


class ImageError(ValueError):
    """A picture that cannot be used; the message is French and says what to do."""


def valid_id(value: Any) -> bool:
    return isinstance(value, str) and ID_PATTERN.fullmatch(value) is not None


def new_id(existing: Iterable[str] = ()) -> str:
    """A fresh picture id, different from every one of `existing`."""
    taken = set(existing)
    while True:
        identifier = f"img-{secrets.token_hex(4)}"
        if identifier not in taken:
            return identifier


def path_for(root: Path | str, identifier: str) -> Path:
    """Where the picture `identifier` lives in the workspace `root`."""
    if not valid_id(identifier):
        raise ImageError("La référence de l’image n’est pas valide.")
    return Path(root) / IMAGES_DIR / f"{identifier}{EXTENSION}"


def sniff(data: bytes) -> str | None:
    """ "png", "jpeg" or "webp" from the first bytes of a file (its name proves nothing), else None."""
    if data.startswith(FORMATS["png"]):
        return "png"
    if data.startswith(FORMATS["jpeg"]):
        return "jpeg"
    if data.startswith(FORMATS["webp"]) and data[8:12] == b"WEBP":
        return "webp"
    return None


def read_source(path: Path | str) -> bytes:
    """The bytes of a picture file chosen by the user, after the checks that need no decoding: an ordinary file (not a
    symbolic link), at most `MAX_FILE_BYTES`, and a PNG, JPEG or WebP by its content. Raises ImageError (French)."""
    path = Path(path)
    try:
        if path.is_symlink():
            raise ImageError("Ce fichier est un lien : choisissez l’image elle-même.")
        if not path.is_file():
            raise ImageError("Ce fichier est introuvable.")
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            raise ImageError(
                f"Cette image pèse {size / 1024 / 1024:.0f} Mo : le maximum est {MAX_FILE_BYTES // 1024 // 1024} Mo."
            )
        with path.open("rb") as stream:
            data = stream.read(MAX_FILE_BYTES + 1)
    except OSError as error:
        raise ImageError("Ce fichier ne peut pas être lu : vérifiez qu’il n’est pas ouvert ailleurs.") from error
    if len(data) > MAX_FILE_BYTES:
        raise ImageError(f"Cette image pèse plus de {MAX_FILE_BYTES // 1024 // 1024} Mo.")
    if sniff(data) is None:
        raise ImageError("Ce fichier n’est pas une image PNG, JPEG ou WebP.")
    return data


def mime_of(data: bytes) -> str:
    kind = sniff(data)
    if kind is None:
        raise ImageError("L’image n’est pas au format PNG, JPEG ou WebP.")
    return f"image/{kind}"


def data_uri(data: bytes) -> str:
    """The ``data:`` address that embeds the picture in the HTML."""
    return f"data:{mime_of(data)};base64,{base64.b64encode(data).decode('ascii')}"


def references(profile: Mapping[str, Any], cvs: Mapping[str, Mapping[str, Any]]) -> set[str]:
    """Every picture id the profile and the CVs point to (valid or not: the model reports the invalid ones)."""
    found = set()
    photo = profile.get("photo")
    if isinstance(photo, str) and photo:
        found.add(photo)
    for cv in cvs.values():
        apparence = cv.get("apparence")
        banner = apparence.get("banniere") if isinstance(apparence, Mapping) else None
        image = banner.get("image") if isinstance(banner, Mapping) else None
        if isinstance(image, str) and image:
            found.add(image)
    return found


def stored_ids(root: Path | str) -> list[str]:
    """The ids of the pictures that are in `<root>/images` (only files named as the application names them)."""
    folder = Path(root) / IMAGES_DIR
    if not folder.is_dir():
        return []
    return sorted(
        path.stem
        for path in folder.glob(f"img-*{EXTENSION}")
        if valid_id(path.stem) and path.is_file() and not path.is_symlink()
    )


class ImageStore:
    """The pictures of one workspace, in memory: what is on the disk plus what was added during the session."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self._data: dict[str, bytes] = {}
        for identifier in stored_ids(self.root):
            try:
                data = path_for(self.root, identifier).read_bytes()
            except OSError:
                continue  # unreadable now: a CV that needs it will say so
            if len(data) <= MAX_STORED_BYTES and sniff(data):
                self._data[identifier] = data

    def __contains__(self, identifier: object) -> bool:
        return identifier in self._data

    def ids(self) -> list[str]:
        return sorted(self._data)

    def get(self, identifier: str) -> bytes | None:
        return self._data.get(identifier)

    def add(self, data: bytes) -> str:
        """Keep a new cropped picture (not on the disk until the next save) and return its id."""
        mime_of(data)
        identifier = new_id(self._data)
        self._data[identifier] = data
        return identifier

    def put(self, identifier: str, data: bytes) -> None:
        """Keep a picture under the id it already has (a recovered draft); a bad picture is refused."""
        if not valid_id(identifier) or len(data) > MAX_STORED_BYTES or not sniff(data):
            raise ImageError("Cette image n’est pas utilisable.")
        self._data[identifier] = data

    def payload(self, identifiers: Iterable[str]) -> dict[str, bytes]:
        """The bytes of those of `identifiers` this store has."""
        return {identifier: self._data[identifier] for identifier in identifiers if identifier in self._data}
