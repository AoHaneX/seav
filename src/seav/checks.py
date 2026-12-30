"""Quality checks of a CV: what is wrong or fragile, per CV and per format, in French (pure, no Qt, no network).

``check_cv`` reads the profile and one CV (the same documents the preview draws), resolves them for each format with
``model.resolve`` and returns a list of ``Finding``. It never changes a document and **never touches a text size**:
the user decides. The checks that need the real layout (page count, what is cut off, what is too wide) use the
optional ``Measurement`` that ``pdf_engine`` takes in the print page, in the same pass as the PDF (no extra print job).

Severity: ``bloquant`` = the export of this CV is refused (overflow, content cut off; in a final export also the
profile's own blockers), ``a_verifier`` = probably a mistake, ``conseil`` = a matter of comfort. Advisory findings
never block anything. See docs/decisions/0008-controles-qualite-e6.md.
"""

from __future__ import annotations

import html as html_module
import json
import math
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from . import appearance_model, engine, link_rules, model, progress, typography

BLOQUANT, A_VERIFIER, CONSEIL = "bloquant", "a_verifier", "conseil"
SEVERITIES = (BLOQUANT, A_VERIFIER, CONSEIL)
SEVERITY_LABELS = {BLOQUANT: "Bloquant", A_VERIFIER: "À vérifier", CONSEIL: "Conseil"}
SEVERITY_PLURALS = {
    BLOQUANT: ("bloquant", "bloquants"),
    A_VERIFIER: ("à vérifier", "à vérifier"),
    CONSEIL: ("conseil", "conseils"),
}
TOUS, GRAPHIQUE, ATS = "tous", "graphique", "ats"
FORMAT_ORDER = (TOUS, GRAPHIQUE, ATS)
FORMAT_LABELS = {TOUS: "Les deux formats", GRAPHIQUE: "CV graphique", ATS: "CV ATS"}
FORMAT_NAMES = {GRAPHIQUE: "CV graphique", ATS: "CV ATS"}
ENGINE_LAYOUT = {GRAPHIQUE: "visuel", ATS: "ats"}

SPACE_PROFILE, SPACE_CVS, SPACE_LOOK = "profil", "cvs", "apparence"
PX_PER_MM = 96 / 25.4
SHEET_HEIGHT_MM = 297.0
TOLERANCE_MM = 0.4

# When the running text gets small (see ADR 0008): the first limit is "to check", the second a mere remark, both only
# reached when the user lowered the text size. The size the sheets print is `typography.base_pt` (ADR 0026).
SMALL_PT = {GRAPHIQUE: (6.5, 7.0), ATS: (8.0, 8.8)}
TEXT_WIDTH_MM = {GRAPHIQUE: 108.0, ATS: 184.0}
SINGLE_COLUMN_WIDTH_MM = 186.0
CHARS_PER_EM = 0.5  # an average character is about half as wide as the text is tall
HOOK_LONG_LINES, HOOK_SHORT_CHARS = 5, 40
LONG_WORD = 35  # characters without a space or a hyphen
MANY_CHIPS, TOO_MANY_CHIPS = 35, 50
DENSE = 0.97
EXPECTED_ATS = ("competences", "experiences", "formation")

PLACEHOLDER = re.compile(
    progress.LEFTOVER.pattern + r"|à confirmer|à compléter|lorem ipsum|\bTODO\b|\bXXX+\b", re.IGNORECASE
)
THEME_COLOUR = re.compile(r"--(ink|muted|navy|turquoise|ice|paper|white)\s*:\s*(#[0-9a-fA-F]{6})")

# profile list -> page of Mon profil / rubrique of a CV
PROFILE_PAGE = {
    "liens": "liens",
    "experiences": "experiences",
    "formations": "formations",
    "competences": "competences",
    "langues": "langues",
    "projets": "projets",
    "certifications": "certifications",
    "centres_interet": "interets",
    "competences_transversales": "transversales",
    "complements": "complements",
}
CV_SECTION = {
    "experiences": "experiences",
    "formations": "formation",
    "projets": "projets",
    "langues": "langues",
    "competences": "competences",
    **{key: key for key in model.OPTIONAL_REFERENCES},
}
ITEM_FIELDS: dict[str, tuple[tuple[str, str], ...]] = {
    "experiences": (
        ("poste", "Poste"),
        ("entreprise", "Entreprise"),
        ("periode", "Dates"),
        ("contrat", "Contrat"),
        ("description", "Description"),
    ),
    "formations": (("titre", "Titre"), ("organisme", "Établissement"), ("periode", "Dates"), ("detail", "Détail")),
    "projets": (("nom", "Nom"), ("type", "Type"), ("description", "Description"), ("stack", "Technologies")),
    "langues": (("nom", "Langue"), ("niveau", "Niveau")),
    "certifications": (("titre", "Titre"), ("organisme", "Organisme"), ("date", "Date")),
    "centres_interet": (("texte", "Texte"),),
    "competences_transversales": (("texte", "Texte"),),
    "complements": (("titre", "Titre"), ("texte", "Texte")),
}
NOUNS = {  # profile list -> (singular, plural) for sentences about one or several items
    "experiences": ("expérience", "expériences"),
    "formations": ("formation", "formations"),
    "projets": ("projet", "projets"),
    "langues": ("langue", "langues"),
    "competences": ("catégorie de compétences", "catégories de compétences"),
    "liens": ("lien", "liens"),
    "certifications": ("certification", "certifications"),
    "centres_interet": ("centre d’intérêt", "centres d’intérêt"),
    "competences_transversales": ("compétence transversale", "compétences transversales"),
    "complements": ("information complémentaire", "informations complémentaires"),
}
ARTICLES = {  # entry of a printed section (data-section) -> "le projet", "l’expérience"...
    "experiences": "l’expérience",
    "projets": "le projet",
    "formation": "la formation",
    "competences": "la catégorie",
    "complements": "l’information",
    "certifications": "la certification",
}
HEADER_PARTS = {"nom": "votre nom", "titre": "le titre du CV", "contacts": "vos coordonnées", "liens": "vos liens"}


@dataclass(frozen=True)
class Target:
    """Where "Aller à" leads: a space of the window and the part of it (see `MainWindow.jump_to`)."""

    space: str  # SPACE_PROFILE, SPACE_CVS or SPACE_LOOK
    cv: str = ""  # id of the CV (cvs and apparence)
    section: str = ""  # profile page key (profil), CV rubrique or field (cvs: titre, accroche, pages, rubriques...)
    element: str = ""  # id of an item of the profile (profil)
    field: str = ""  # a field of the page (profil: email, telephone, github...) or a card (apparence: texte...)


@dataclass(frozen=True)
class Finding:
    id: str
    severity: str
    format: str
    title: str
    explanation: str
    how_to_fix: str
    target: Target | None = None


# ------------------------------------------------------------------------------------------------ measurements


@dataclass(frozen=True)
class Box:
    """One section or entry of the printed page, in millimetres from the top left of the sheet."""

    section: str  # the data-section id, or "entete"
    kind: str  # "section" | "entry"
    title: str  # the text of its heading
    column: str  # "main" | "aside" | ""
    top: float
    bottom: float
    left: float
    right: float
    wide: bool  # some of its text sticks out of its column

    @property
    def name(self) -> str:
        """ "la rubrique « Projets »", "le projet « Météo »": ready for a sentence."""
        shown = self.title or "sans titre"
        if self.kind == "section":
            return f"la rubrique « {shown} »"
        return f"{ARTICLES.get(self.section, 'l’élément')} « {shown} »"


@dataclass(frozen=True)
class HeaderPart:
    part: str  # a key of HEADER_PARTS
    cut: bool
    wide: bool


@dataclass(frozen=True)
class Measurement:
    """What the print page reports about one printed CV (see `pdf_engine.MEASURE_SCRIPT`). Lengths in mm."""

    layout: str  # GRAPHIQUE | ATS
    verdict: str = "ok"  # the refusal of the engine: ok | overflow | clipped | header | missing
    pages: int | None = None  # filled in once the PDF has been counted
    page_height: float = SHEET_HEIGHT_MM  # printable height of one page (the sheet minus its margins)
    boxes: tuple[Box, ...] = ()
    header: tuple[HeaderPart, ...] = ()
    column_top: float = 0.0
    column_bottom: float | None = None  # graphic: the bottom of the two columns
    column_content: float | None = None  # graphic: the bottom of the deepest column content
    content_bottom: float = 0.0  # ats: the bottom of the content, from the top of the first page
    margins: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)  # the sheet's (top, right, bottom, left), mm
    fill: Any = None  # a `fill.Fill`: how much of the sheets the printed PDF takes (set once the PDF was read)
    fonts: Mapping[str, float] = field(default_factory=dict)  # the sizes the engine drew (pt), by `typography.ELEMENTS`


def parse_measurement(
    raw: Any, *, verdict: str = "ok", margins: Sequence[float] = (0, 0, 0, 0), pages: int | None = None
) -> Measurement | None:
    """A `Measurement` from the JSON that `MEASURE_SCRIPT` returns (text or dict); None for anything unusable."""
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(data, Mapping) or data.get("layout") not in (GRAPHIQUE, ATS):
            return None

        def mm(value: Any) -> float:
            return round(float(value) / PX_PER_MM, 2)

        boxes = tuple(
            Box(
                str(item.get("section", "")),
                str(item.get("kind", "section")),
                str(item.get("title", "")),
                str(item.get("column", "")),
                mm(item["top"]),
                mm(item["bottom"]),
                mm(item.get("left", 0)),
                mm(item.get("right", 0)),
                bool(item.get("wide")),
            )
            for item in data.get("items", ())
        )
        header = tuple(
            HeaderPart(str(part.get("part", "")), bool(part.get("cut")), bool(part.get("wide")))
            for part in data.get("header", ())
        )
        columns = data.get("columns")
        top, _right, bottom, _left = (list(margins) + [0, 0, 0, 0])[:4]
        return Measurement(
            layout=data["layout"],
            verdict=verdict,
            pages=pages,
            page_height=round(SHEET_HEIGHT_MM - float(top) - float(bottom), 2),
            boxes=boxes,
            header=header,
            column_top=mm(columns["top"]) if columns else 0.0,
            column_bottom=mm(columns["bottom"]) if columns else None,
            column_content=mm(columns["content"]) if columns else None,
            content_bottom=mm(data.get("contentBottom", 0)),
            margins=(float(top), float(_right), float(bottom), float(_left)),
            fonts={str(name): float(pt) for name, pt in (data.get("fonts") or {}).items()},
        )
    except (KeyError, TypeError, ValueError):
        return None


def fill_ratio(measure: Measurement, max_pages: int = 1) -> float | None:
    """How much of the room the content takes (1.0 = exactly full), None when it cannot be told."""
    if measure.layout == GRAPHIQUE:
        if measure.column_bottom is None or measure.column_content is None:
            return None
        height = measure.column_bottom - measure.column_top
        return (measure.column_content - measure.column_top) / height if height > 0 else None
    room = measure.page_height * max(1, max_pages)
    return measure.content_bottom / room if room > 0 and measure.content_bottom else None


def _names(boxes: Sequence[Box], limit: int = 3) -> str:
    shown = [box.name for box in boxes[:limit]]
    if len(boxes) > limit:
        shown.append(f"{len(boxes) - limit} autre{'s' if len(boxes) - limit > 1 else ''}")
    return ", ".join(shown[:-1]) + (" et " if len(shown) > 1 else "") + shown[-1] if shown else ""


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def page_break_story(measure: Measurement, max_pages: int) -> list[str]:
    """Sentences that say which section or entry continues past the last allowed page (flowing ATS layout)."""
    limit = measure.page_height * max(1, max_pages)
    crossing = [b for b in measure.boxes if b.kind == "section" and b.top < limit - TOLERANCE_MM < b.bottom]
    cut_entries = [b for b in measure.boxes if b.kind == "entry" and b.top < limit - TOLERANCE_MM < b.bottom]
    beyond = [b for b in measure.boxes if b.kind == "section" and b.top >= limit - TOLERANCE_MM]
    story = [f"{_cap(b.name)} continue sur la page {max_pages + 1}." for b in crossing[:2]]
    story += [f"{_cap(b.name)} est à cheval sur le saut de page." for b in cut_entries[:2]]
    for box in beyond[:2]:
        story.append(f"{_cap(box.name)} se trouve entièrement sur la page {int(box.top // measure.page_height) + 1}.")
    if len(beyond) > 2:
        story.append(f"{len(beyond) - 2} autre(s) rubrique(s) suivent sur les pages suivantes.")
    return story


def clipped_story(measure: Measurement) -> list[str]:
    """Sentences that say which entry is cut off at the bottom of a column of the graphic layout."""
    if measure.column_bottom is None:
        return []
    limit = measure.column_bottom
    columns = {box.column for box in measure.boxes if box.column}
    names = {"aside": "la colonne de droite", "main": "la colonne de gauche" if len(columns) > 1 else "la colonne"}
    story: list[str] = []
    for column in ("aside", "main"):
        inside = [b for b in measure.boxes if b.column == column]
        cut = [b for b in inside if b.top < limit - TOLERANCE_MM < b.bottom]
        entries = [b for b in cut if b.kind == "entry"] or cut
        gone = [b for b in inside if b.top >= limit - TOLERANCE_MM]
        lost = {b.section for b in gone if b.kind == "section"}
        # a whole section that disappeared, or an entry that did while its section is still partly there
        gone = [b for b in gone if b.kind == "section" or b.section not in lost]
        if entries:
            story.append(f"En bas de {names[column]}, la page coupe {_names(entries, 2)}.")
        if gone:
            story.append(f"{_cap(_names(gone, 3))} n’apparaît{'' if len(gone) == 1 else 'ssent'} plus du tout.")
    return story


def header_story(measure: Measurement, wide: bool = False) -> list[str]:
    parts = list(  # a part the sheet does not know (a custom page) cannot be named: nothing is said of it
        dict.fromkeys(
            HEADER_PARTS[p.part] for p in measure.header if p.part in HEADER_PARTS and (p.wide if wide else p.cut)
        )
    )
    if not parts:
        return []
    side = "la largeur de la page" if wide else "la bande de l’en-tête"
    return [f"Dans l’en-tête, {side} coupe {_words(parts)}."]


def wide_story(measure: Measurement) -> list[str]:
    wide = [b for b in measure.boxes if b.wide and b.kind == "entry"] or [b for b in measure.boxes if b.wide]
    if not wide:
        return []
    return [f"Un mot ou une adresse très longue dépasse de la page dans {_names(wide, 3)}."]


def refusal_detail(measure: Measurement | None, verdict: str) -> str:
    """The sentences that name what the engine refused (appended to its message); "" when nothing can be named."""
    if measure is None:
        return ""
    if verdict == "clipped":
        story = clipped_story(measure)
    elif verdict == "header":
        story = header_story(measure)
    elif verdict is True or verdict == "overflow":
        story = wide_story(measure) + header_story(measure, wide=True)
    else:
        story = []
    return " ".join(story)


# ------------------------------------------------------------------------------------------------ helpers


def _text(value: Any) -> str:
    return str(value or "").strip()


def _quoted(text: str) -> str:
    return f"« {text} »"


def _plural(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def _words(items: Sequence[str]) -> str:
    return ", ".join(items[:-1]) + (" et " if len(items) > 1 else "") + items[-1] if items else ""


def flatten(text: str) -> str:
    """A text as compared with what a PDF gives back: no space, no line break, no case, no soft hyphen."""
    return re.sub(r"[\s\u00ad\u200b\u00a0]+", "", unicodedata.normalize("NFKC", text)).casefold()


def theme_colours(theme: str) -> dict[str, str]:
    return {name: value for name, value in THEME_COLOUR.findall(theme or "")}


def _scale(cv: Mapping[str, Any], fmt: str, theme: str, *, with_density: bool = True) -> float:
    look = appearance_model.effective(cv.get("apparence"), fmt)
    own = look["echelle"].get(fmt)
    factor = look["densite"]["texte"] / 100 if with_density else 1.0  # the density's text setting multiplies it
    if own is not None:
        return float(own) * factor
    try:
        return engine.read_text_scale(theme or "", ENGINE_LAYOUT[fmt]) * factor
    except ValueError:
        return factor


def text_scale(cv: Mapping[str, Any], fmt: str, theme: str = "", *, with_density: bool = True) -> float:
    """The text scale of one format for this CV (`with_density`: with the density's text setting applied)."""
    return _scale(cv, fmt, theme, with_density=with_density)


def effective_sizes(cv: Mapping[str, Any], fmt: str, theme: str = "") -> dict[str, float]:
    """The configured sizes in pt of what one format prints (`typography.ELEMENTS`) once the text scale and the density
    are applied: the same numbers the renderer draws."""
    factor = appearance_model.effective(cv.get("apparence"), fmt)["densite"]["texte"] / 100
    return typography.scaled(fmt, _scale(cv, fmt, theme, with_density=False), factor)


def effective_text_size(cv: Mapping[str, Any], fmt: str, theme: str = "") -> float:
    """The size in pt of the running text of one format once the text size setting is applied."""
    return effective_sizes(cv, fmt, theme)["texte"]


def counts(findings: Iterable[Finding]) -> dict[str, int]:
    found = {severity: 0 for severity in SEVERITIES}
    for finding in findings:
        found[finding.severity] += 1
    return found


def summary_text(found: Mapping[str, int]) -> str:
    """ "1 bloquant · 2 à vérifier · 3 conseils", or the honest sentence when there is nothing to say."""
    parts = [
        f"{found[severity]} {SEVERITY_PLURALS[severity][0 if found[severity] == 1 else 1]}"
        for severity in SEVERITIES
        if found.get(severity)
    ]
    return " · ".join(parts) if parts else "Aucun problème repéré"


# ------------------------------------------------------------------------------------------------ visible items


@dataclass(frozen=True)
class Item:
    kind: str  # a profile list: experiences, formations, projets, langues, competences, certifications...
    id: str
    label: str
    texts: tuple[tuple[str, str], ...]  # (name of the field, text) of what the CV prints


def _label(*parts: str) -> str:
    return " · ".join(part for part in (_text(p) for p in parts) if part)


def _entries(profile: Mapping[str, Any], kind: str) -> dict[str, Mapping[str, Any]]:
    value = profile.get(kind, {})
    return dict(value) if isinstance(value, Mapping) else {item["id"]: item for item in value}


def _lookup(index: Mapping[str, Any], identifier: str, cv_id: str, what: str) -> Any:
    if identifier not in index:
        raise model.ModelError(f"cvs/{cv_id}.yaml : {what} « {identifier} » n’existe pas dans le profil.")
    return index[identifier]


def _sub_fields(
    cv: Mapping[str, Any], fmt: str, key: str, parent_id: str, holder: Mapping[str, Any]
) -> tuple[tuple[str, str], ...]:
    """The sub-items (acquis, réalisations...) the CV chose for one item, as (list label, text) fields."""
    chosen = model.chosen_sub_items(cv, fmt, key, parent_id, holder)
    return tuple(
        (model.SUBLISTS[key][field], _text(item["texte"]))
        for field, items in chosen.items()
        for item in items
        if _text(item["texte"])
    )


def _unchosen_subs(cv: Mapping[str, Any], fmt: str, key: str, parent_id: str, holder: Mapping[str, Any]) -> list[Any]:
    """The sub-items of one item that the CV does NOT print (every one when the item itself is not printed)."""
    printed = {
        item["id"] for items in model.chosen_sub_items(cv, fmt, key, parent_id, holder).values() for item in items
    }
    return [item for _, item in model.sub_items(holder, key) if item["id"] not in printed]


def visible_items(profile: Mapping[str, Any], cv: Mapping[str, Any], fmt: str) -> dict[str, list[Item]]:
    """The items one format prints, by profile list, in the CV's order. Raises `model.ModelError` on a dangling id."""
    hide = "masquer_ats" if fmt == ATS else "masquer_graphique"
    cv_id = cv["id"]
    result: dict[str, list[Item]] = {kind: [] for kind in ITEM_FIELDS}
    result["competences"] = []
    result["liens"] = []

    def texts(kind: str, item: Mapping[str, Any]) -> tuple[tuple[str, str], ...]:
        return tuple((name, _text(item.get(key))) for key, name in ITEM_FIELDS[kind] if _text(item.get(key)))

    index = _entries(profile, "experiences")
    for chosen in model.selection(cv, fmt, "experiences"):
        item = _lookup(index, chosen["id"], cv_id, "l’expérience")
        missions = tuple(
            ("Mission", _text(_lookup(item["missions"], mission, cv_id, "la mission")))
            for mission in chosen["missions"]
        )
        label = _label(item["poste"], item["entreprise"])
        subs = _sub_fields(cv, fmt, "experiences", item["id"], item)
        result["experiences"].append(
            Item("experiences", item["id"], label, (*texts("experiences", item), *missions, *subs))
        )
    for kind, key in (("formations", "formations"), ("langues", "langues")):
        index = _entries(profile, kind)
        for identifier in model.selection(cv, fmt, key):
            item = _lookup(index, identifier, cv_id, "la formation" if kind == "formations" else "la langue")
            if kind == "formations" and not any(_text(item[k]) for k, _ in ITEM_FIELDS[kind]):
                continue  # an entirely empty education is not printed
            label = _label(item["titre"], item["organisme"]) if kind == "formations" else _text(item["nom"])
            subs = _sub_fields(cv, fmt, "formations", item["id"], item) if kind == "formations" else ()
            result[kind].append(Item(kind, item["id"], label, (*texts(kind, item), *subs)))
    for identifier in model.selection(cv, fmt, "projets"):
        item = _lookup(profile["projets"], identifier, cv_id, "le projet")
        if item[hide] or not any(_text(item[k]) for k, _ in ITEM_FIELDS["projets"]):
            continue
        subs = _sub_fields(cv, fmt, "projets", identifier, item)
        result["projets"].append(Item("projets", identifier, _text(item["nom"]), (*texts("projets", item), *subs)))
    chips = model.selection(cv, fmt, "pastilles", {})
    for identifier in model.selection(cv, fmt, "competences"):
        group = _lookup(profile["competences"], identifier, cv_id, "le groupe de compétences")
        elements = group["elements"]
        if identifier in chips:
            by_id = {chip["id"]: chip for chip in elements}
            elements = [_lookup(by_id, chip, cv_id, "la pastille") for chip in chips[identifier]]
        fields = tuple(("Compétence", _text(chip["texte"])) for chip in elements if _text(chip["texte"]))
        result["competences"].append(Item("competences", identifier, _text(group["titre"]), fields))
    for kind in model.OPTIONAL_REFERENCES:
        index = _entries(profile, kind)
        chosen = model.selection(cv, fmt, kind)
        for identifier in list(index) if chosen is None else chosen:
            item = _lookup(index, identifier, cv_id, model.OPTIONAL_REFERENCES[kind])
            fields = texts(kind, item)
            if fields and kind == "certifications":
                fields = (*fields, *_sub_fields(cv, fmt, kind, identifier, item))
            if fields:
                label = _text(item.get("titre") or item.get("texte"))
                result[kind].append(Item(kind, identifier, label, fields))
    for link in model.selected_links(profile, cv, fmt):
        if not link[hide]:
            result["liens"].append(
                Item(
                    "liens",
                    link["id"],
                    _text(link["label"]),
                    (("Texte", _text(link["label"])), ("Adresse", _text(link["url"]))),
                )
            )
    return result


# ------------------------------------------------------------------------------------------------ hidden items


@dataclass(frozen=True)
class HiddenItem:
    name: str  # "le lien « Portfolio »"
    texts: tuple[str, ...]
    urls: tuple[str, ...]


@dataclass(frozen=True)
class HiddenItems:
    items: tuple[HiddenItem, ...] = ()


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for key, inner in value.items():
            if key not in ("apparence", "template", "sections", "affichage", "photo_id", "max_pages"):
                yield from _strings(inner)
    elif isinstance(value, (list, tuple)):
        for inner in value:
            yield from _strings(inner)


def _stripped(url: str) -> str:
    return re.sub(r"^https?://", "", url.strip(), flags=re.IGNORECASE).strip("/")


def hidden_items(profile: Mapping[str, Any], cv: Mapping[str, Any], layout: str) -> HiddenItems:
    """What the profile holds but this CV does not print in `layout` (a format name or an engine layout).

    Only texts that cannot be found in what the format does print are kept, so that a hidden "Python" chip cannot be
    mistaken for a leak when "Python" is printed elsewhere. Used on the generated HTML and on the printed PDF.
    """
    fmt = model.LAYOUT_ALIASES[layout]
    profile, cv = model.normalise_profile(profile), model.normalise_cv(cv)
    profile = dict(model.effective_profile(profile, cv))
    context = model.resolve_composed(profile, cv, fmt)
    shown = flatten(" ".join(_strings(context)))
    visible_urls = {
        link_rules.normalised(url)
        for url in (
            [link["url"] for link in context["liens"]]
            + [context["github"]]
            + [p["url"] for p in context["projets"] if p["visible"]]
            + [link["url"] for p in context["projets"] if p["visible"] for link in p["liens"]]
            + [c["url"] for c in context["certifications"]]
        )
        if url
    }
    hide = "masquer_ats" if fmt == ATS else "masquer_graphique"
    found: list[HiddenItem] = []

    def add(name: str, texts: Iterable[str], urls: Iterable[str] = ()) -> None:
        kept = tuple(
            dict.fromkeys(
                text for text in (_text(t) for t in texts) if len(flatten(text)) >= 6 and flatten(text) not in shown
            )
        )
        gone = tuple(
            dict.fromkeys(
                url for url in (_text(u) for u in urls) if url and link_rules.normalised(url) not in visible_urls
            )
        )
        if kept or gone:
            found.append(HiddenItem(name, kept, gone))

    listed_links = {link["id"] for link in model.selected_links(profile, cv, fmt)}
    for link in profile["liens"]:
        if link[hide] or link["id"] not in listed_links:
            add(
                f"le lien {_quoted(_text(link['label']) or _stripped(link['url']))}",
                (link["label"], _stripped(link["url"])),
                (link["url"],),
            )

    def add_subs(name: str, key: str, parent_id: str, holder: Mapping[str, Any], printed: bool) -> None:
        """The sub-items the CV does not print: every one of an item that is not printed itself."""
        subs = (
            _unchosen_subs(cv, fmt, key, parent_id, holder) if printed else [i for _, i in model.sub_items(holder, key)]
        )
        add(name, (item["texte"] for item in subs), (item.get("url", "") for item in subs))

    selected_exp = {chosen["id"]: chosen["missions"] for chosen in model.selection(cv, fmt, "experiences")}
    for item in profile["experiences"]:
        name = f"l’expérience {_quoted(_label(item['poste'], item['entreprise']) or 'sans titre')}"
        if item["id"] not in selected_exp:
            add(name, (item["poste"], item["entreprise"], item["description"], *item["missions"].values()))
        else:
            add(name, (text for mission, text in item["missions"].items() if mission not in selected_exp[item["id"]]))
        add_subs(name, "experiences", item["id"], item, item["id"] in selected_exp)
    for kind, key, noun in (("formations", "formations", "la formation"), ("langues", "langues", "la langue")):
        chosen_ids = set(model.selection(cv, fmt, key))
        for item in profile[kind]:
            if item["id"] not in chosen_ids:
                fields = [item.get(k) for k, _ in ITEM_FIELDS[kind]]
                add(f"{noun} {_quoted(_label(*fields[:1]) or 'sans titre')}", fields)
            if kind == "formations":
                add_subs(
                    f"{noun} {_quoted(_label(item['titre']) or 'sans titre')}",
                    "formations",
                    item["id"],
                    item,
                    item["id"] in chosen_ids,
                )
    chosen_projects = set(model.selection(cv, fmt, "projets"))
    for identifier, item in profile["projets"].items():
        name = f"le projet {_quoted(_text(item['nom']) or 'sans nom')}"
        if identifier not in chosen_projects or item[hide]:
            add(name, (item["nom"], item["description"], _stripped(item["url"])), (item["url"],))
        add_subs(name, "projets", identifier, item, identifier in chosen_projects and not item[hide])
    chosen_groups = set(model.selection(cv, fmt, "competences"))
    chips = model.selection(cv, fmt, "pastilles", {})
    for identifier, group in profile["competences"].items():
        if identifier not in chosen_groups:
            add(
                f"la catégorie {_quoted(_text(group['titre']) or 'sans nom')}",
                (group["titre"], *(c["texte"] for c in group["elements"])),
            )
        elif identifier in chips:
            add(
                f"une compétence de la catégorie {_quoted(_text(group['titre']))}",
                (c["texte"] for c in group["elements"] if c["id"] not in chips[identifier]),
            )
    for kind, noun in model.OPTIONAL_REFERENCES.items():
        chosen = model.selection(cv, fmt, kind)
        if chosen is None:
            continue
        for item in profile[kind]:
            if item["id"] not in chosen:
                fields = [item.get(k) for k, _ in ITEM_FIELDS[kind]]
                add(f"{noun} {_quoted(_label(*fields[:1]) or 'sans titre')}", fields, [item.get("url", "")])
    chosen_certifications = model.selection(cv, fmt, "certifications")
    for item in profile["certifications"]:
        add_subs(
            f"la certification {_quoted(_label(item['titre']) or 'sans titre')}",
            "certifications",
            item["id"],
            item,
            chosen_certifications is None or item["id"] in chosen_certifications,
        )
    return HiddenItems(tuple(found))


def find_leaks(hidden: HiddenItems, text: str, uris: Iterable[str] = ()) -> list[str]:
    """The names of the hidden items whose text or address shows up in `text` or in the link addresses `uris`."""
    flat = flatten(text)
    targets = {link_rules.normalised(uri) for uri in uris}
    return [
        item.name
        for item in hidden.items
        if any(flatten(t) in flat for t in item.texts) or any(link_rules.normalised(u) in targets for u in item.urls)
    ]


# ------------------------------------------------------------------------------------------------ the findings


class _Collector:
    """Builds the findings of one CV; a finding made for each format that is the same in both becomes one."""

    def __init__(self) -> None:
        self.found: list[Finding] = []

    def add(
        self,
        fmt: str,
        base: str,
        severity: str,
        title: str,
        explanation: str,
        how: str,
        target: Target | None = None,
    ) -> None:
        self.found.append(Finding(base, severity, fmt, title, explanation, how, target))

    def merged(self) -> list[Finding]:
        grouped: dict[tuple, Finding] = {}
        formats: dict[tuple, set[str]] = {}
        for finding in self.found:
            key = (finding.id, finding.severity, finding.title, finding.explanation, finding.how_to_fix, finding.target)
            grouped.setdefault(key, finding)
            formats.setdefault(key, set()).add(finding.format)
        result = []
        for key, finding in grouped.items():
            both = formats[key] >= {GRAPHIQUE, ATS}
            fmt = TOUS if both or finding.format == TOUS else finding.format
            result.append(replace(finding, format=fmt, id=finding.id if fmt == TOUS else f"{finding.id}:{fmt}"))
        return result


ATS_TITLE_LONG = 40  # characters: a longer custom title is no longer a heading a tool will recognise


def unusual_titles(cv: Mapping[str, Any], sections: Iterable[str]) -> list[tuple[str, str]]:
    """[(section id, why)] for the custom titles of `sections` that look odd as ATS headings: blank (the standard title
    is printed instead), very long, or made of symbols and digits only. Advice only: nothing is blocked or changed."""
    raw = cv.get("titres_rubriques")
    found = []
    for section in sections:
        if not isinstance(raw, Mapping) or not isinstance(raw.get(section), str):
            continue
        text = " ".join(raw[section].split())
        if not text:
            found.append((section, "Le titre est vide : le titre standard est imprimé à la place."))
        elif len(text) > ATS_TITLE_LONG:
            found.append(
                (
                    section,
                    f"Le titre fait {len(text)} caractères : un titre aussi long ne ressemble plus à une rubrique.",
                )
            )
        elif not any(character.isalpha() for character in text):
            found.append((section, "Le titre ne contient aucune lettre, seulement des chiffres ou des symboles."))
    return found


def _cv_target(cv_id: str, section: str) -> Target:
    return Target(SPACE_CVS, cv=cv_id, section=section)


def _profile_target(kind: str, element: str = "", field: str = "") -> Target:
    return Target(SPACE_PROFILE, section=PROFILE_PAGE.get(kind, kind), element=element, field=field)


def _hook_lines(cv: Mapping[str, Any], fmt: str, theme: str) -> int:
    size = effective_text_size(cv, fmt, theme)
    width = TEXT_WIDTH_MM[fmt]
    look = appearance_model.effective(cv.get("apparence"))
    if fmt == GRAPHIQUE and look["colonnes"] == 1:
        width = SINGLE_COLUMN_WIDTH_MM
    elif fmt == GRAPHIQUE:  # the main column is wider or narrower than 126 mm with the width of the side column
        width += appearance_model.GRID[look["disposition"]["largeur"]][0] - appearance_model.GRID["normale"][0]
    per_line = max(10.0, width / (CHARS_PER_EM * size * 0.3528))
    return math.ceil(len(_text(cv["accroche"])) / per_line)


def _long_word(texts: Iterable[str]) -> str:
    for text in texts:
        for token in text.split():
            if token.lower().startswith(("http", "www.")):
                continue  # an address may be long: it is checked as a link
            for word in re.split(r"[/-]+", token):
                if len(word) > LONG_WORD:
                    return word
    return ""


@dataclass(frozen=True)
class _LinkRef:
    kind: str  # lien | github | projet | certification
    id: str
    label: str
    url: str
    formats: tuple[str, ...]

    @property
    def noun(self) -> str:
        if self.kind == "github":
            return "le lien GitHub"
        if self.kind == "projet":
            return f"le lien du projet {_quoted(self.label or 'sans nom')}"
        if self.kind == "certification":
            return f"le lien de la certification {_quoted(self.label or 'sans titre')}"
        return f"le lien {_quoted(self.label or _stripped(self.url))}"

    @property
    def of_noun(self) -> str:
        """`noun` after "de" : "du lien « X »", "du lien GitHub"."""
        return "du" + self.noun[2:]

    @property
    def target(self) -> Target:
        if self.kind == "github":
            return _profile_target("liens", field="github")
        page = {"lien": "liens", "projet": "projets", "certification": "certifications"}[self.kind]
        return _profile_target(page, self.id)


def _link_refs(profile: Mapping[str, Any], items: Mapping[str, Mapping[str, list[Item]]]) -> list[_LinkRef]:
    refs: list[_LinkRef] = []
    for link in profile["liens"]:
        shown = tuple(fmt for fmt in (GRAPHIQUE, ATS) if any(i.id == link["id"] for i in items[fmt]["liens"]))
        if shown and _text(link["url"]):
            refs.append(_LinkRef("lien", link["id"], _text(link["label"]), _text(link["url"]), shown))
    if _text(profile["github"]):
        refs.append(_LinkRef("github", "", "GitHub", _text(profile["github"]), (GRAPHIQUE, ATS)))
    for kind, page in (("projet", "projets"), ("certification", "certifications")):
        entries = _entries(profile, page)
        for identifier, item in entries.items():
            shown = tuple(fmt for fmt in (GRAPHIQUE, ATS) if any(i.id == identifier for i in items[fmt][page]))
            if shown and _text(item.get("url")):
                refs.append(
                    _LinkRef(kind, identifier, _text(item.get("nom") or item.get("titre")), _text(item["url"]), shown)
                )
    return refs


def _link_findings(profile: Mapping[str, Any], items: Mapping[str, Mapping[str, list[Item]]], out: _Collector) -> None:
    refs = _link_refs(profile, items)
    for ref in refs:
        issue = link_rules.check_link(ref.url)
        for fmt in ref.formats:
            if issue is not None:
                title = (
                    f"L’adresse {ref.of_noun} est à corriger"
                    if issue.severity == A_VERIFIER
                    else f"L’adresse {ref.of_noun} pourrait être améliorée"
                )
                base = f"lien-{issue.code}:{ref.kind}:{ref.id}"
                out.add(fmt, base, issue.severity, title, issue.problem, issue.fix, ref.target)
            if ref.kind == "lien" and fmt == GRAPHIQUE:
                label = ref.label.casefold()
                if not label:
                    out.add(
                        fmt,
                        f"lien-sans-texte:{ref.id}",
                        A_VERIFIER,
                        "Un lien n’a pas de texte",
                        f"Le lien vers {_stripped(ref.url)} s’imprime sans rien d’écrit : il sera invisible dans le CV graphique.",
                        "Donnez-lui un texte (« Portfolio », « LinkedIn »…) dans Mon profil, Liens.",
                        ref.target,
                    )
                elif label.rstrip("/") in (ref.url.casefold().rstrip("/"), link_rules.normalised(ref.url)):
                    out.add(
                        fmt,
                        f"lien-texte-adresse:{ref.id}",
                        CONSEIL,
                        f"Le texte du lien {_quoted(ref.label)} est l’adresse elle-même",
                        "Une adresse entière est longue à lire dans un CV imprimé.",
                        "Remplacez ce texte par un mot clair : « Portfolio », « LinkedIn »…",
                        ref.target,
                    )
    groups: dict[str, list[_LinkRef]] = {}
    for ref in refs:
        if link_rules.check_link(ref.url) is None:
            groups.setdefault(link_rules.normalised(ref.url), []).append(ref)
    for key, group in groups.items():
        for fmt in (GRAPHIQUE, ATS):
            if sum(fmt in ref.formats for ref in group) > 1:
                out.add(
                    fmt,
                    f"lien-doublon:{key}",
                    CONSEIL,
                    "Le même lien apparaît plusieurs fois",
                    "Ces éléments mènent à la même adresse : " + _words([ref.noun for ref in group]) + ".",
                    "Gardez-le une seule fois : masquez l’autre avec l’œil, ou supprimez-le dans Mon profil.",
                    group[0].target,
                )


def _identity_findings(profile: Mapping[str, Any], cv: Mapping[str, Any], final: bool, out: _Collector) -> None:
    cv_id = cv["id"]
    blocking = BLOQUANT if final else A_VERIFIER
    if not _text(profile["nom"]):
        out.add(
            TOUS,
            "nom-vide",
            A_VERIFIER,
            "Votre nom n’est pas renseigné",
            "Il s’imprime en gros en tête du CV et dans le nom du fichier.",
            "Écrivez votre nom dans Mon profil, Identité.",
            _profile_target("identite", field="nom"),
        )
    leftovers = [
        (key, noun)
        for key, noun in (
            ("nom", "le nom"),
            ("localisation", "la ville"),
            ("email", "l’adresse e-mail"),
            ("telephone", "le téléphone"),
            ("disponibilite", "la disponibilité"),
            ("github", "le lien GitHub"),
        )
        if PLACEHOLDER.search(_text(profile[key]))
    ]
    if leftovers:
        out.add(
            TOUS,
            "exemple:identite",
            A_VERIFIER,
            "Vos coordonnées contiennent encore du texte d’exemple",
            "Ce texte vient du profil d’exemple (« Prénom NOM », « Votre ville », example.com…) : "
            + _words([noun for _, noun in leftovers])
            + ".",
            "Remplacez-le par le vôtre dans Mon profil, Identité.",
            _profile_target("identite", field=leftovers[0][0]),
        )
    for key, noun, problem in (
        ("email", "adresse e-mail", link_rules.email_problem),
        ("telephone", "numéro de téléphone", link_rules.phone_problem),
    ):
        value = _text(profile[key])
        target = _profile_target("identite", field=key)
        if not value:
            out.add(
                TOUS,
                f"{key}-vide",
                blocking,
                f"Votre {noun} n’est pas renseigné{'e' if key == 'email' else ''}",
                "Sans lui, un recruteur ne peut pas vous répondre."
                + (" L’export final est refusé tant qu’il manque." if final else ""),
                "Ajoutez-le dans Mon profil, Identité.",
                target,
            )
        elif PLACEHOLDER.search(value):
            continue  # said once, with the other example texts
        elif (message := problem(value)) is not None:
            out.add(
                TOUS,
                f"{key}-invalide",
                A_VERIFIER,
                f"Votre {noun} semble mal écrit{'e' if key == 'email' else ''}",
                message,
                "Corrigez-le dans Mon profil, Identité.",
                target,
            )
    if not _text(cv["titre"]):
        out.add(
            TOUS,
            "titre-vide",
            CONSEIL,
            "Ce CV n’a pas de titre",
            "La ligne sous votre nom, qui dit le poste visé, est vide.",
            "Écrivez le poste visé dans le champ « Titre » de ce CV.",
            _cv_target(cv_id, "titre"),
        )
    unconfirmed = engine.unconfirmed_blockers(profile, cv)
    if final and unconfirmed:
        out.add(
            TOUS,
            "elements-a-confirmer",
            BLOQUANT,
            "Ce CV montre des éléments que personne n’a confirmés",
            "L’export final est refusé tant qu’ils y sont : " + " ; ".join(unconfirmed),
            "Relisez-les dans la bibliothèque (Éléments à confirmer) puis confirmez-les, ou retirez-les de ce CV.",
            _profile_target("autres"),
        )
    pending = [text for text in engine.final_blockers(profile) if text != "Renseigner email et telephone"]
    if final and pending:
        out.add(
            TOUS,
            "a-confirmer",
            BLOQUANT,
            "Il reste des mentions « à confirmer » ou « à compléter » dans le profil",
            "L’export final est refusé tant qu’elles y sont : " + " ; ".join(pending),
            "Remplacez-les dans Mon profil (la page « À confirmer et recommandations » liste ce qui reste).",
            _profile_target("autres"),
        )


def _placeholder_findings(
    profile: Mapping[str, Any],
    cv: Mapping[str, Any],
    fmt: str,
    items: Mapping[str, list[Item]],
    example: Mapping[str, Any] | None,
    out: _Collector,
) -> None:
    cv_id = cv["id"]
    known = (
        {
            kind: {
                tuple(_text(item.get(k)) for k, _ in ITEM_FIELDS.get(kind, ()))
                for item in _entries(example, kind).values()
            }
            for kind in ("experiences", "formations", "projets")
        }
        if example
        else {}
    )
    for kind in ("experiences", "formations", "projets", "liens", "certifications", "complements", "competences"):
        hits = []
        for item in items[kind]:
            fingerprint = (
                tuple(_text(_entries(profile, kind)[item.id].get(k)) for k, _ in ITEM_FIELDS[kind])
                if kind in known
                else None
            )
            if any(PLACEHOLDER.search(text) for _, text in item.texts) or (fingerprint and fingerprint in known[kind]):
                hits.append(item)
        if hits:
            singular, plural = NOUNS[kind]
            names = _words([_quoted(i.label) for i in hits[:3] if i.label])
            out.add(
                fmt,
                f"exemple:{kind}",
                A_VERIFIER,
                f"Il reste du texte d’exemple dans {_plural(len(hits), singular, plural)}",
                "Du texte du profil d’exemple est encore là" + (f" : {names}." if names else "."),
                "Remplacez-le par votre texte, ou masquez l’élément dans ce CV.",
                _profile_target(kind, hits[0].id),
            )
    fields = [  # (key, noun, field name) of the title and the hook that still read like the model
        field
        for field in (("titre", "Le titre", "Titre"), ("accroche", "L’accroche", "Accroche"))
        if PLACEHOLDER.search(_text(cv[field[0]]))
    ]
    if fields:
        out.add(
            fmt,
            "exemple:cv",
            A_VERIFIER,
            f"{' et '.join(noun for _, noun, _ in fields)} du CV contien{'nent' if len(fields) > 1 else 't'} du texte d’exemple",
            "Une phrase du CV vient encore du modèle (« Votre ville »…).",
            f"Réécrivez-la avec vos mots, dans le champ {' et '.join(f'« {name} »' for _, _, name in fields)} du CV "
            "(SeaV ne traduit ni ne remplace jamais le texte saisi).",
            _cv_target(cv_id, fields[0][0]),
        )


def check_cv(
    profile: Mapping[str, Any],
    cv: Mapping[str, Any],
    *,
    theme: str = "",
    measurements: Mapping[str, Measurement] | None = None,
    html: Mapping[str, str] | None = None,
    final: bool = False,
    example: Mapping[str, Any] | None = None,
) -> list[Finding]:
    """All the findings of one CV, most serious first, then by format, then in the order of the CV.

    `measurements` ({"graphique": ..., "ats": ...}) comes from the print page; `html` ({"ats": ...}) is the generated
    page (see `ats_html`); `final` makes the profile's own blockers "bloquant", as in a final export; `example` is
    the starter profile (items identical to it count as leftovers). Nothing is read from the disk or the network.
    """
    profile, cv = model.normalise_profile(profile), model.normalise_cv(cv)
    profile = dict(model.effective_profile(profile, cv))  # what this CV prints: its own wordings in place
    cv_id = cv["id"]
    out = _Collector()
    try:
        contexts = {fmt: model.resolve_composed(profile, cv, fmt) for fmt in (GRAPHIQUE, ATS)}
        items = {fmt: visible_items(profile, cv, fmt) for fmt in (GRAPHIQUE, ATS)}
    except model.ModelError as error:
        return [
            Finding(
                "modele-invalide",
                BLOQUANT,
                TOUS,
                "Ce CV mentionne un élément qui n’existe plus dans le profil",
                str(error),
                "Ouvrez ce CV et affichez de nouveau ses rubriques ; l’élément manquant sera ignoré.",
                _cv_target(cv_id, ""),
            )
        ]
    _identity_findings(profile, cv, final, out)
    for fmt in (GRAPHIQUE, ATS):
        _format_findings(profile, cv, fmt, contexts[fmt], items[fmt], theme or "", example, out)
    _link_findings(profile, items, out)
    findings = out.merged()
    for fmt, measure in (measurements or {}).items():
        if fmt in (GRAPHIQUE, ATS) and measure is not None:
            findings += _measure_findings(cv, fmt, measure, contexts[fmt])
    if html and html.get(ATS):
        findings += audit_ats_html(html[ATS], profile, cv)
    rank = {severity: index for index, severity in enumerate(SEVERITIES)}
    order = {fmt: index for index, fmt in enumerate(FORMAT_ORDER)}
    return sorted(findings, key=lambda f: (rank[f.severity], order[f.format]))


def _format_findings(
    profile: Mapping[str, Any],
    cv: Mapping[str, Any],
    fmt: str,
    context: Mapping[str, Any],
    items: Mapping[str, list[Item]],
    theme: str,
    example: Mapping[str, Any] | None,
    out: _Collector,
) -> None:
    cv_id = cv["id"]
    name = FORMAT_NAMES[fmt]
    sections = list(context["sections"])
    look = appearance_model.effective(cv.get("apparence"))
    for section in sections:
        if section not in ("profil", "competences") and section in context["vides"]:
            label = model.section_title(cv, section)
            out.add(
                fmt,
                f"rubrique-vide:{section}",
                A_VERIFIER,
                f"La rubrique {_quoted(label)} est vide",
                "Elle est activée mais ne contient aucun élément visible dans ce format : ni elle ni son titre ne sont "
                "imprimés (le réglage est gardé dans l’éditeur).",
                "Ajoutez des éléments dans Mon profil, affichez-en dans ce CV (œil ouvert), ou retirez la rubrique.",
                _cv_target(cv_id, section),
            )
    hook = _text(cv["accroche"])
    if "profil" in sections and not hook:
        out.add(
            fmt,
            "accroche-vide",
            A_VERIFIER,
            "L’accroche de ce CV est vide",
            "La rubrique Profil s’imprime sans texte.",
            "Écrivez en deux ou trois phrases qui vous êtes et ce que vous cherchez, dans le champ « Accroche » de ce CV.",
            _cv_target(cv_id, "accroche"),
        )
    elif hook and "profil" in sections:
        lines = _hook_lines(cv, fmt, theme)
        if lines >= HOOK_LONG_LINES:
            out.add(
                fmt,
                "accroche-longue",
                CONSEIL,
                "L’accroche est longue",
                f"Elle prend environ {lines} lignes dans le {name} : on la lit plus vite en deux ou trois lignes.",
                "Gardez l’essentiel : qui vous êtes, ce que vous cherchez, ce que vous apportez.",
                _cv_target(cv_id, "accroche"),
            )
        elif len(hook) < HOOK_SHORT_CHARS:
            out.add(
                fmt,
                "accroche-courte",
                CONSEIL,
                "L’accroche est très courte",
                f"Elle tient en {len(hook)} caractères : elle dit peu de choses sur vous.",
                "Ajoutez une phrase sur ce que vous cherchez et ce que vous apportez.",
                _cv_target(cv_id, "accroche"),
            )
        word = _long_word([hook])
        if word:
            out.add(
                fmt,
                "mot-trop-long:accroche",
                A_VERIFIER,
                "Un mot de l’accroche est très long",
                f"Le mot « {word[:30]}… » ne peut pas passer à la ligne : il risque de dépasser de la page.",
                "Coupez-le ou remplacez-le par une version plus courte.",
                _cv_target(cv_id, "accroche"),
            )
    chips = sum(len(group.texts) for group in items["competences"]) if "competences" in sections else 0
    if not chips:
        if "competences" in sections:
            out.add(
                fmt,
                "aucune-competence",
                A_VERIFIER,
                "Aucune compétence n’est affichée",
                "La rubrique Compétences est vide : c’est souvent ce que les recruteurs cherchent d’abord.",
                "Ajoutez vos compétences dans Mon profil, ou affichez des pastilles dans ce CV.",
                _cv_target(cv_id, "competences"),
            )
        elif not (fmt == ATS and profile.get("competences")):  # the ATS remark below already says it
            out.add(
                fmt,
                "aucune-competence",
                A_VERIFIER,
                "Aucune compétence n’est affichée",
                "Ce CV n’a pas de rubrique Compétences dans ce format.",
                "Affichez la rubrique Compétences (œil ouvert) dans la liste des rubriques de ce CV.",
                _cv_target(cv_id, "rubriques"),
            )
    elif chips > MANY_CHIPS:
        out.add(
            fmt,
            "trop-de-competences",
            A_VERIFIER if chips > TOO_MANY_CHIPS else CONSEIL,
            f"Ce CV affiche beaucoup de compétences ({chips})",
            "Une longue liste noie les compétences importantes et alourdit la page.",
            "Gardez celles qui comptent pour le poste visé : masquez les autres dans ce CV (pastilles).",
            _cv_target(cv_id, "competences"),
        )
    if not items["experiences"] and not items["projets"]:
        out.add(
            fmt,
            "ni-experience-ni-projet",
            A_VERIFIER,
            "Ce CV ne montre ni expérience ni projet",
            "Rien dans ce CV ne prouve ce que vous savez faire.",
            "Affichez une expérience ou un projet dans ce CV, ou ajoutez-en dans Mon profil.",
            _cv_target(cv_id, "experiences"),
        )
    for item in items["experiences"]:
        missing = [
            what
            for key, what in (
                ("poste", "l’intitulé du poste"),
                ("entreprise", "l’entreprise"),
                ("periode", "les dates"),
            )
            if not any(field == dict(ITEM_FIELDS["experiences"])[key] and text for field, text in item.texts)
        ]
        if missing:
            out.add(
                fmt,
                f"experience-incomplete:{item.id}",
                A_VERIFIER,
                f"L’expérience {_quoted(item.label or 'sans titre')} est incomplète",
                f"Il manque {_words(missing)}.",
                "Complétez-la dans Mon profil, Expériences.",
                _profile_target("experiences", item.id),
            )
    for item in items["formations"]:
        if not any(field == "Titre" for field, _ in item.texts):
            out.add(
                fmt,
                f"formation-sans-titre:{item.id}",
                A_VERIFIER,
                "Une formation n’a pas de titre",
                f"La formation {_quoted(item.label)} s’imprime sans intitulé de diplôme ou de cours."
                if item.label
                else "Une formation s’imprime sans intitulé.",
                "Écrivez son titre dans Mon profil, Formations.",
                _profile_target("formations", item.id),
            )
    for item in items["projets"]:
        fields = dict(item.texts)
        if "Nom" not in fields:
            out.add(
                fmt,
                f"projet-sans-nom:{item.id}",
                A_VERIFIER,
                "Un projet n’a pas de nom",
                "Il s’imprime sans titre.",
                "Donnez-lui un nom dans Mon profil, Projets.",
                _profile_target("projets", item.id),
            )
        elif "Description" not in fields:
            out.add(
                fmt,
                f"projet-sans-description:{item.id}",
                CONSEIL,
                f"Le projet {_quoted(item.label)} n’a pas de description",
                "Un nom seul ne dit pas ce que vous avez fait.",
                "Décrivez-le en une ou deux phrases dans Mon profil, Projets.",
                _profile_target("projets", item.id),
            )
    _placeholder_findings(profile, cv, fmt, items, example, out)
    for kind, entries in items.items():
        for item in entries:
            if kind == "liens":
                continue
            word = _long_word(text for _, text in item.texts)
            if word:
                where = _quoted(item.label) if item.label else f"un élément ({NOUNS[kind][0]})"
                out.add(
                    fmt,
                    f"mot-trop-long:{kind}:{item.id}",
                    A_VERIFIER,
                    f"Un mot est très long dans {where}",
                    f"Le mot « {word[:30]}… » ne peut pas passer à la ligne : il risque de dépasser de la page.",
                    "Coupez-le ou remplacez-le par une version plus courte.",
                    _profile_target(kind, item.id),
                )
    size = effective_text_size(cv, fmt, theme)
    check, remark = SMALL_PT[fmt]
    if size < remark:
        out.add(
            fmt,
            "texte-petit",
            A_VERIFIER if size < check else CONSEIL,
            f"Le texte du {name} est petit",
            f"Avec la taille choisie ({round(_scale(cv, fmt, theme) * 100)} %), le texte courant mesure environ {size:g} pt à l’impression ; "
            f"sous {remark:g} pt il devient pénible à lire sur papier.",
            "Augmentez la taille du texte dans Apparence ; si le CV déborde alors, masquez un élément moins important. Le texte n’est jamais réduit tout seul.",
            Target(SPACE_LOOK, cv=cv_id, field="texte"),
        )
    margin = look["marges"].get(fmt, appearance_model.DEFAULT_MARGIN)
    if margin == "etroites":
        out.add(
            fmt,
            "marges-etroites",
            CONSEIL,
            f"Les marges du {name} sont étroites",
            "Certaines imprimantes ne peuvent pas imprimer tout près du bord de la feuille : le texte risque d’être rogné.",
            "Choisissez des marges normales dans Apparence, ou gardez-les si le CV ne sera lu qu’à l’écran.",
            Target(SPACE_LOOK, cv=cv_id, field="marges"),
        )
    if fmt == GRAPHIQUE:
        photo = look["photo"]
        if photo["afficher"] and not _text(profile.get("photo")):
            out.add(
                fmt,
                "photo-absente",
                A_VERIFIER,
                "La photo est activée, mais le profil n’en a pas",
                "Le CV graphique s’imprimera sans photo.",
                "Choisissez une photo dans Mon profil, Identité, ou désactivez-la dans Apparence.",
                _profile_target("identite", field="photo"),
            )
        if look["banniere"].get("type") == "image":
            out.add(
                fmt,
                "banniere-image",
                CONSEIL,
                "L’en-tête est une image",
                "Le texte du nom et des contacts se lit sur une image : l’impression en noir et blanc ou une image chargée le rend moins net.",
                "Choisissez une image calme et uniforme, ou une bannière unie dans Apparence.",
                Target(SPACE_LOOK, cv=cv_id, field="banniere"),
            )
        for number, text in enumerate(appearance_model.warnings(cv.get("apparence"), theme_colours(theme)), 1):
            out.add(
                fmt,
                f"contraste-{number}",
                A_VERIFIER,
                "Un contraste de couleurs est trop faible",
                text,
                "Choisissez une couleur plus foncée (ou plus claire) dans Apparence, Couleurs.",
                Target(SPACE_LOOK, cv=cv_id, field="couleurs"),
            )
    if fmt == ATS:
        for section, reason in unusual_titles(cv, sections):
            out.add(
                fmt,
                f"ats-titre-inhabituel:{section}",
                CONSEIL,
                f"Le titre de la rubrique {_quoted(model.default_title(section, str(cv.get('langue') or 'fr')))} est inhabituel pour un CV ATS",
                reason,
                "Gardez un titre court et courant (par exemple « Expériences » ou « Formation »), ou rétablissez le titre "
                "standard dans les titres des rubriques du CV.",
                _cv_target(cv_id, "titres"),
            )
        missing = [
            section
            for section, kind in (
                ("competences", "competences"),
                ("experiences", "experiences"),
                ("formation", "formations"),
            )
            if section not in sections and profile.get(kind)
        ]
        if "experiences" in missing and not profile.get("experiences"):
            missing.remove("experiences")
        if missing:
            labels = [_quoted(model.section_title(cv, s)) for s in missing]
            out.add(
                fmt,
                "ats-rubriques-attendues",
                CONSEIL,
                f"Le CV ATS n’a pas {'la rubrique' if len(missing) == 1 else 'les rubriques'} {_words(labels)}",
                "Les recruteurs et les logiciels de tri cherchent d’abord ces rubriques, que votre profil contient pourtant.",
                "Affichez-les (œil ouvert) dans la liste des rubriques du CV ATS.",
                _cv_target(cv_id, "rubriques"),
            )


def _measure_findings(
    cv: Mapping[str, Any], fmt: str, measure: Measurement, context: Mapping[str, Any]
) -> list[Finding]:
    """Findings from the layout measured in the print page (a CV never measured simply has none of these)."""
    cv_id = cv["id"]
    name = FORMAT_NAMES[fmt]
    maximum = max(1, int(cv.get("max_pages", 1) or 1))
    found: list[Finding] = []

    def target_for(boxes: Sequence[Box]) -> Target:
        section = next((b.section for b in boxes if b.section in model.SECTION_IDS), "rubriques")
        return _cv_target(cv_id, section)

    def add(base: str, severity: str, title: str, story: list[str], how: str, boxes: Sequence[Box] = ()) -> None:
        explanation = " ".join(story)
        found.append(Finding(f"{base}:{fmt}", severity, fmt, title, explanation, how, target_for(boxes)))

    if fmt == ATS and measure.pages is not None and measure.pages > maximum:
        story = page_break_story(measure, maximum) or ["Le contenu dépasse la dernière page autorisée."]
        beyond = [b for b in measure.boxes if b.kind == "section" and b.bottom > measure.page_height * maximum]
        add(
            "depasse-pages",
            BLOQUANT,
            f"Le {name} dépasse {maximum} page{'s' if maximum > 1 else ''} (il en fait {measure.pages})",
            [f"L’export est refusé tant que le CV est plus long que le nombre de pages choisi. {story[0]}", *story[1:]],
            "Masquez un élément moins important dans Mes CV, raccourcissez un texte, ou autorisez une page de plus dans ce CV. Le texte n’est jamais réduit tout seul.",
            beyond,
        )
    if measure.verdict == "clipped":
        story = clipped_story(measure) or ["Une colonne est coupée en bas de la page."]
        cut = [b for b in measure.boxes if b.column and b.bottom > (measure.column_bottom or 1e9) + TOLERANCE_MM]
        add(
            "colonne-coupee",
            BLOQUANT,
            "Une colonne du CV graphique est coupée en bas de la page",
            ["L’export est refusé : ce qui dépasse n’apparaîtrait pas dans le PDF.", *story],
            "Masquez un élément moins important dans Mes CV, réduisez la taille du texte dans Apparence (vous seul décidez), ou utilisez le CV ATS qui peut passer sur une deuxième page.",
            cut,
        )
    elif measure.verdict == "header":
        story = header_story(measure) or ["Une partie de l’en-tête est coupée."]
        add(
            "entete-coupe",
            BLOQUANT,
            "L’en-tête du CV graphique est coupé",
            ["L’export est refusé : une partie du texte de l’en-tête ne serait pas imprimée.", *story],
            "Raccourcissez le titre ou les liens (Mon profil), retirez la photo ou réduisez la taille du texte dans Apparence, ou utilisez le CV ATS.",
        )
    elif measure.verdict == "overflow":
        story = wide_story(measure) + header_story(measure, wide=True) or ["Un texte dépasse de la largeur de la page."]
        wide = [b for b in measure.boxes if b.wide]
        add(
            "deborde-largeur",
            BLOQUANT,
            f"Un texte du {name} est trop large pour la page",
            ["L’export est refusé tant qu’un élément déborde sur le côté.", *story],
            "Raccourcissez ce texte ou coupez le mot ou l’adresse très long (Mon profil).",
            wide,
        )
    elif any(p.wide for p in measure.header):
        add(
            "entete-large",
            A_VERIFIER,
            f"Le texte de l’en-tête du {name} dépasse sur le côté",
            header_story(measure, wide=True),
            "Raccourcissez les liens ou le titre (Mon profil), ou retirez la photo.",
        )
    if measure.verdict == "ok" and not (measure.pages and measure.pages > maximum):
        ratio = fill_ratio(measure, maximum)
        if ratio is not None and ratio >= DENSE:
            add(
                "page-dense",
                CONSEIL,
                f"Le {name} remplit presque toute la page",
                [
                    f"Le contenu occupe environ {min(100, round(ratio * 100))} % de la place : la moindre phrase ajoutée le fera déborder."
                ],
                "Gardez un peu d’air : masquez un élément moins important si vous voulez encore modifier ce CV.",
            )
    return found


# ------------------------------------------------------------------------------------------------ ATS HTML


def ats_html(profile: Mapping[str, Any], cv: Mapping[str, Any], theme: str = "") -> str | None:
    """The ATS page of a CV as the engine writes it, for `check_cv(html=…)`; None when the engine refuses to build it."""
    try:
        cv = model.normalise_cv(cv)
        documents = {"profil": model.normalise_profile(profile), "cv": cv}
        return str(engine.render_html(cv["id"], documents, theme or "", layout="ats"))
    except (ValueError, OSError, KeyError):
        return None


def html_text_and_links(html: str) -> tuple[str, list[str]]:
    """The visible text and the link addresses of a CV page (styles and title left out)."""
    body = re.sub(r"<(style|title|script)\b.*?</\1>", " ", html, flags=re.DOTALL | re.IGNORECASE)
    links = [html_module.unescape(link) for link in re.findall(r'href="([^"]*)"', body)]
    return html_module.unescape(re.sub(r"<[^>]+>", " ", body)), links


def audit_ats_html(html: str, profile: Mapping[str, Any], cv: Mapping[str, Any]) -> list[Finding]:
    """The generated ATS page checked against what it promises: no image, no column, nothing hidden, every heading."""
    cv_id = cv["id"]
    findings: list[Finding] = []
    target = _cv_target(cv_id, "rubriques")
    if re.search(r"<img\b|<svg\b|class=\"columns|<aside\b|<table\b", html, re.IGNORECASE):
        findings.append(
            Finding(
                "ats-image-ou-colonne",
                BLOQUANT,
                ATS,
                "Le CV ATS contient une image ou des colonnes",
                "Une page ATS doit rester sobre : une seule colonne, aucune image.",
                "Signalez ce défaut : la page ATS ne devrait jamais en contenir.",
                target,
            )
        )
    text, links = html_text_and_links(html)
    leaks = find_leaks(hidden_items(profile, cv, ATS), text, links)
    if leaks:
        findings.append(
            Finding(
                "ats-element-masque",
                BLOQUANT,
                ATS,
                "Un élément masqué apparaît dans le CV ATS",
                "Ce que vous avez masqué est pourtant présent : " + _words(leaks[:3]) + ".",
                "Signalez ce défaut : un élément masqué ne devrait jamais être imprimé.",
                target,
            )
        )
    context = model.resolve_composed(model.normalise_profile(profile), model.normalise_cv(cv), ATS)
    headings = {
        section: html_module.unescape(re.sub(r"<[^>]+>", "", title)).strip().casefold()
        for section, title in re.findall(r'<section[^>]*data-section="([^"]+)"[^>]*>\s*<h2>(.*?)</h2>', html, re.DOTALL)
    }
    absent = [
        section
        for section in context["sections"]
        if section not in context["vides"]  # nothing to print: its title is left out on purpose
        and not headings.get(section, "").startswith(model.section_title(cv, section).casefold())
    ]
    if absent:
        findings.append(
            Finding(
                "ats-rubrique-absente",
                BLOQUANT,
                ATS,
                "Une rubrique choisie manque dans le CV ATS",
                "Le titre de "
                + _words([_quoted(model.section_title(cv, s)) for s in absent])
                + " est introuvable dans la page.",
                "Signalez ce défaut : chaque rubrique choisie doit avoir son titre.",
                target,
            )
        )
    return findings


def checked_summary(measured: Iterable[str] = ()) -> list[str]:
    """What the checks look at, for the empty state (honest: only what is really verified is listed)."""
    lines = [
        "coordonnées et textes d’exemple restés dans le CV",
        "rubriques vides et éléments incomplets (expériences, formations, projets)",
        "écriture des liens (sans les ouvrir : aucun accès au réseau)",
        "lisibilité : taille du texte, accroche, mots trop longs, contrastes, marges",
        "CV ATS : une colonne, aucune image, éléments masqués absents, titres des rubriques présents",
    ]
    done = list(measured)
    if done:
        lines.append("mise en page mesurée sur l’aperçu : " + _words([FORMAT_NAMES[fmt] for fmt in done]))
    else:
        lines.append("mise en page (pages, débordements) : pas encore mesurée, ouvrez l’aperçu de ce CV")
    return lines
