"""The type sizes of a CV, read from the print stylesheets themselves (ADR 0026).

One source for the renderer, the diagnostics, the optimiser and the assistants: nobody keeps a copy of "7.35 pt" any
more. Three readings of a size, never mixed up:

- *configured*: what the stylesheet says, times the text scale and the density (`scaled`, no browser needed);
- *computed*: what the generated page's own `<style>` says (`rendered`), proves the first one against the renderer;
- *measured*: what the print engine reports once it has drawn the page (`pdf_engine.MEASURE_SCRIPT`).

Qt-free.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from functools import cache
from pathlib import Path

STYLES = Path(__file__).resolve().parent / "styles"  # not `workspace.STYLES`: the model imports this module

SHEETS = {"graphique": "visuel", "ats": "ats"}
# what a CV prints -> the selector that sizes it in the sheets, and what it inherits when the sheet does not size it
ELEMENTS: dict[str, tuple[str, str | None]] = {
    "texte": ("body", None),
    "nom": ("h1", "texte"),
    "titre": (".job", "texte"),
    "surtitre": (".kicker", "texte"),  # only declared by the appearance's CSS (see KICKER_PT)
    "coordonnees": (".contacts", "texte"),
    "liens": ("nav", "texte"),
    "rubriques": ("h2", "texte"),
    "titres": ("h3", "texte"),
    "metadonnees": (".meta", "texte"),
    "missions": (".stage", "texte"),
    "titres_missions": (".stage h3", "titres"),
    "competences": (".skill p", "missions"),
    "formations": (".formation p", "missions"),
    "details_formation": (".formation .detail", "metadonnees"),
    "projets": (".project p", "missions"),
    "technologies": (".project .stack", "metadonnees"),
    "pied": ("footer", "texte"),
}
HEADER = ("nom", "titre", "coordonnees", "liens")  # the band of fixed height: it never grows with the density
KICKER_PT = 6.6  # the surtitre, drawn by the appearance's own CSS (graphic page only) and never scaled
_RULE = re.compile(r"([^{}@]+)\{([^{}]*)\}")
_SIZE = re.compile(r"(?<![\w-])font(?:-size)?\s*:\s*([0-9]+(?:\.[0-9]+)?)pt")


def _selector(text: str) -> str:
    return re.sub(r"^body(?:\.[\w-]+)*\s+", "", " ".join(text.split()))


def parse(css: str) -> dict[str, float]:
    """The size in pt of every element of `ELEMENTS` that `css` sizes, as the cascade ends (the last rule wins; shortcut:
    specificity is not weighed, the sheets never need it)."""
    by_selector: dict[str, float] = {}
    for selectors, body in _RULE.findall(css):
        size = _SIZE.search(body)
        if size:
            for selector in selectors.split(","):
                by_selector[_selector(selector)] = float(size.group(1))
    found: dict[str, float] = {}
    for name, (selector, _inherit) in ELEMENTS.items():
        if selector in by_selector:
            found[name] = by_selector[selector]
    return found


def _resolve(found: Mapping[str, float]) -> dict[str, float]:
    """`found` completed with what each element inherits (the running text, or the element it follows)."""
    out: dict[str, float] = {}
    pending = dict(ELEMENTS)
    while pending:
        for name, (_selector_name, inherit) in list(pending.items()):
            if name in found:
                out[name] = found[name]
            elif inherit in out:
                out[name] = out[inherit]
            else:
                continue
            del pending[name]
    return out


@cache
def base(fmt: str) -> dict[str, float]:
    """The sizes of one format's sheets at a text scale of 100 % (the base sheet and its two optional parts)."""
    sheet = SHEETS[fmt]
    css = "".join(
        path.read_text(encoding="utf-8")
        for path in (STYLES / f"{sheet}.css", STYLES / f"{sheet}-rubriques.css", STYLES / f"{sheet}-details.css")
        if path.exists()
    )
    sizes = _resolve(parse(css))
    if fmt == "graphique":
        return {**sizes, "surtitre": KICKER_PT}
    return {name: pt for name, pt in sizes.items() if name != "surtitre"}  # the plain page has no surtitre


def base_pt(fmt: str) -> float:
    """The running text of one format at a text scale of 100 % (the sheet's `body` size)."""
    return base(fmt)["texte"]


def scaled(fmt: str, scale: float, factor: float = 1.0) -> dict[str, float]:
    """The configured sizes: `base` times the text `scale`, and the density's text `factor` (which never grows the
    header, as `engine.render_html` does)."""
    head = round(scale * min(1.0, factor), 4) if fmt == "graphique" else round(scale * factor, 4)
    body = round(scale * factor, 4)
    return {
        name: pt if name == "surtitre" else round(pt * (head if name in HEADER else body), 2)
        for name, pt in base(fmt).items()
    }


def rendered(html: str) -> dict[str, float]:
    """The sizes the generated page declares (every `<style>` of `html`), resolved like `base`; no `surtitre` when the
    page prints none."""
    found = parse("".join(re.findall(r"<style[^>]*>(.*?)</style>", html, flags=re.S)))
    return {name: pt for name, pt in _resolve(found).items() if name != "surtitre" or name in found}
