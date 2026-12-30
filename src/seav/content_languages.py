"""The languages a library of content can be written in (pure data and rules, no Qt).

A language code is a lowercase BCP 47 tag (``fr``, ``en``, ``pt-br``...). It names a file (``bibliotheques/<code>.yaml``),
so it follows the path-safety rules of a CV id (see `model.valid_library_code`). `SUPPORTED` is the table of the names
the application shows; it is plain data: adding a language is adding a line. Any well-formed code is accepted for a new
library, a code that is not in the table is shown as itself.
"""

from __future__ import annotations

import re

# code -> name written in that language, as shown in lists and dialogs.
SUPPORTED: dict[str, str] = {
    "fr": "Français",
    "en": "English",
    "de": "Deutsch",
    "es": "Español",
    "it": "Italiano",
}
DEFAULT_CODE = "fr"
# primary subtag (2-3 letters), then up to two subtags of 2-8 letters or digits (script, region, variant)
CODE_PATTERN = re.compile(r"[a-z]{2,3}(?:-[a-z0-9]{2,8}){0,2}")


def well_formed(code: object) -> bool:
    """True for a string that looks like a language tag (nothing is said about files names: see `model`)."""
    return isinstance(code, str) and len(code) <= 20 and CODE_PATTERN.fullmatch(code) is not None


def display_name(code: str) -> str:
    """The name of a language for the screen: the table's, else the code itself."""
    return SUPPORTED.get(code, code)


def choices() -> list[tuple[str, str]]:
    """[(code, name)] of the supported languages, in table order (the first is the preselected one in dialogs)."""
    return list(SUPPORTED.items())
