"""The appearance of one CV: schema, validation, contrast rules and the CSS it generates (pure, no Qt).

A CV file may hold an optional ``apparence`` block. It is *sparse*: only what differs from the base look is written,
and an absent block (or an absent key) means "as before": the page then carries not one byte more than the
workspace's ``styles/theme.css`` and the packaged style sheets give. ::

    apparence:
      modele:   {style: sobre, colonnes: 1}                  # moderne | sobre | professionnel ; 1 | 2
      banniere: {type: unie, couleur: "#0b6e99"}             # modele | aucune | unie | degrade | image (+ filet, decorations, textes, voile)
      photo:    {afficher: true, forme: rond}                # rond | arrondi | carre (the picture is in profil.yaml)
      couleurs: {navy: "#123abc"}                            # the seven colours of `COLORS`
      police:   {titres: georgia, texte: calibri}            # ids of `FONTS`
      echelle:  {graphique: 1.1, ats: 1.0}                   # text size, 0.75 to 1.6
      marges:   {graphique: larges, ats: etroites}           # etroites | normales | larges
      espacement: {interligne: aere, rubriques: serre}       # the settings of `CHOICES`, each one a choice of a few words
      tailles / decor / disposition / entete                 # (the graphic format only, but espacement); photo has more
      densite:  {mode: aere}                                 # the density of the page (`density.py`), 17 settings
      pagination: {sauts: [projets]}                         # a page break before these sections (several pages only)
      theme:    {id: bubble}                                 # the theme this look was given: a mark, nothing prints from it

Only the graphic format takes the template, banner, photo and colours. The ATS format stays plain, in one column,
without any image: it only follows the fonts, the text size, the page margins and the spacing. See
docs/decisions/0007-apparence-e5.md and 0019-personnalisation-modulaire.md (the settings of `CHOICES`, the looks).
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, TypeGuard

from . import density, images, typography

HEX = re.compile(r"#[0-9a-fA-F]{6}")
SCALE_MIN, SCALE_MAX = 0.75, 1.6
MIN_CONTRAST = 4.5  # WCAG AA for normal text

STYLES = {"moderne": "Moderne", "sobre": "Sobre", "professionnel": "Professionnel"}
STYLE_NOTES = {
    "moderne": "Titres soulignés de cuivre, colonne de droite teintée : le style d’origine.",
    "sobre": "Peu de couleur : filets gris fins, colonne de droite sans fond. Discret et classique.",
    "professionnel": "Titres sur bandeau clair avec un trait de couleur, colonne bordée : structuré et net.",
}
DEFAULT_STYLE, DEFAULT_COLUMNS = "moderne", 2
COLUMNS = (1, 2)

BANNER_TYPES = {"modele": "Modèle", "aucune": "Aucune", "unie": "Couleur unie", "degrade": "Dégradé", "image": "Image"}
DEFAULT_BANNER = {"type": "aucune"}  # a clean header; the dark band stays available as the "classique" model
SOLID_DEFAULT = "#0b6e99"
GRADIENT_DEFAULT = ("#00192d", "#021426", 135)  # the original band: start, end, angle in degrees
VEIL_DEFAULT, VEIL_MAX = 50, 90  # the scrim over a banner picture, in % (the text must read on it)
RULE_DEFAULT = (2.5, "#1bc5eb")  # the top rule of the original band: thickness in mm, colour
RULE_MIN, RULE_MAX = 0.5, 6.0
ORNAMENT_SIZES = {"petite": ("Petite", 0.7), "normale": ("Normale", 1.0), "grande": ("Grande", 1.5)}
ORNAMENT_SIDES = {"droite": "À droite", "gauche": "À gauche"}
ORNAMENT_DEFAULT = "#27e0ff"
# What the banner may set on top of its type (all sparse, nothing written = what the type gives): the top rule, the
# ornaments (bubbles and rings) and the colours of the header texts.
BANNER_RULE = ("actif", "epaisseur", "couleur")
BANNER_ORNAMENTS = ("actif", "couleur", "taille", "position", "opacite")
BANNER_TEXTS = {
    "nom": "le nom",
    "poste": "l’intitulé du poste",
    "contact": "les coordonnées",
    "liens": "les liens",
    "soulignement": "le soulignement des liens",
    "surtitre": "le surtitre",
}
BANNER_NESTED = {"filet": BANNER_RULE, "decorations": BANNER_ORNAMENTS, "textes": tuple(BANNER_TEXTS)}
SHAPES = {"rond": "Rond", "arrondi": "Carré arrondi", "carre": "Carré"}
DEFAULT_SHAPE = "rond"
SHAPE_CSS = {"rond": "50%", "arrondi": "5mm", "carre": "0"}

MARGINS = {"etroites": "Étroites", "normales": "Normales", "larges": "Larges"}
DEFAULT_MARGIN = "normales"
# The ATS sheet's `@page` margins (top/bottom, left/right in mm) and the width the text then has.
ATS_MARGINS = {"etroites": (5, 10), "normales": (7, 13), "larges": (10, 18)}
# The graphic sheet's inner margin: the change (in mm) of the left and right paddings of the header, the columns, the footer.
GRAPHIC_MARGINS = {"etroites": -3, "normales": 0, "larges": 3}

COLORS = {  # key in the file -> (CSS variable, name shown, where it shows)
    "paper": ("--paper", "Fond de la page", "fond de la page graphique (blanc par défaut)"),
    "navy": ("--navy", "Titres et en-tête", "titres des compétences, début du dégradé de l’en-tête classique"),
    "turquoise": ("--turquoise", "Liens et soulignements", "poste, liens et soulignements"),
    "copper": ("--copper", "Traits sous les titres", "traits sous les titres et puces"),
    "ice": ("--ice", "Fond de la colonne de droite", "fond de la colonne de droite"),
    "ink": ("--ink", "Texte principal", "texte courant"),
    "muted": ("--muted", "Texte discret", "dates et petits détails"),
    "border": ("--border", "Traits fins", "traits fins et séparations"),
}

FONTS = {  # id -> (name shown, CSS stack, what the printout needs)
    "chakra": ("Chakra Petch (titres d’origine)", '"Chakra Petch", Consolas, sans-serif', "incluse dans l’application"),
    "segoe": ("Segoe UI", '"Segoe UI", Arial, sans-serif', "présente sur Windows"),
    "arial": ("Arial", "Arial, Helvetica, sans-serif", "présente sur presque tous les ordinateurs"),
    "calibri": ("Calibri", 'Calibri, "Segoe UI", Arial, sans-serif', "présente avec Microsoft Office"),
    "georgia": ("Georgia (avec empattements)", 'Georgia, "Times New Roman", serif', "présente sur Windows et Mac"),
    "times": ("Times New Roman (avec empattements)", '"Times New Roman", Times, serif', "présente sur Windows"),
    "verdana": ("Verdana (large)", 'Verdana, "Segoe UI", sans-serif', "présente sur Windows et Mac"),
    "consolas": (
        "Consolas (à chasse fixe, style code)",
        'Consolas, "Cascadia Mono", "Courier New", monospace',
        "présente sur Windows",
    ),
}
TITLE_FONTS = tuple(FONTS)
BODY_FONTS = tuple(font for font in FONTS if font != "chakra")  # the embedded face is bold only: not for paragraphs
FONT_NOTE = (
    "Les polices, sauf Chakra Petch qui est incluse, viennent de l’ordinateur qui fabrique le PDF : si elle manque, "
    "une police voisine la remplace. Le PDF, lui, contient les polices utilisées et se lit partout."
)

PRESETS: dict[
    str, dict[str, Any]
] = {  # id -> label, header paint (graphic format), text colour, accent colour, the stops the text must read on
    "classique": {
        "label": "Classique",
        "note": "Bleu nuit et liseré turquoise : le style d’origine.",
        "text": "#ffffff",
        "accent": "#1bc5eb",
        "stops": ("#00192d", "#021426"),
    },
    "lagon": {
        "label": "Lagon",
        "note": "Turquoise clair et bulles blanches.",
        "text": "#062a33",
        "accent": "#06323f",
        "stops": ("#0fb8c9", "#38d6c0", "#8ae8c8"),
        "paint": "linear-gradient(120deg, #0fb8c9 0%, #38d6c0 55%, #8ae8c8 100%)",
        "deco": ("255,255,255", "255,255,255,.4", ""),
    },
    "corail": {
        "label": "Corail",
        "note": "Corail et orange doux, bulles et anneaux clairs.",
        "text": "#2b0d06",
        "accent": "#4a1608",
        "stops": ("#ff6f61", "#ff9a6c", "#ffc48a"),
        "paint": "linear-gradient(120deg, #ff6f61 0%, #ff9a6c 60%, #ffc48a 100%)",
        "deco": ("255,255,255", "", "255,255,255"),
    },
    "recif": {
        "label": "Récif",
        "note": "Bleu profond vers vert d’eau, bulles et anneaux lumineux.",
        "text": "#ffffff",
        "accent": "#c2f4ff",
        "stops": ("#0a3d62", "#0f5f78", "#13727a"),
        "paint": "linear-gradient(135deg, #0a3d62 0%, #0f5f78 60%, #13727a 100%)",
        "deco": ("169,240,255", "", "169,240,255"),
    },
    "algues": {
        "label": "Algues",
        "note": "Verts de forêt marine, bulles claires.",
        "text": "#ffffff",
        "accent": "#c6f7d9",
        "stops": ("#0b4a3a", "#10614a", "#14705a"),
        "paint": "linear-gradient(135deg, #0b4a3a 0%, #10614a 55%, #14705a 100%)",
        "deco": ("198,247,217", "198,247,217,.3", "198,247,217"),
    },
    "sable": {
        "label": "Sable",
        "note": "Sable doré et rose pâle, très lisible à l’impression.",
        "text": "#1d2b3a",
        "accent": "#7a2f0c",
        "stops": ("#fff1d0", "#ffd9a0", "#ffc9a8"),
        "paint": "linear-gradient(120deg, #fff1d0 0%, #ffd9a0 60%, #ffc9a8 100%)",
        "deco": ("122,47,12", "255,255,255,.6", "255,255,255"),
    },
}
DEFAULT_PRESET = "classique"
BANNER_ASPECT = 210 / 50  # width over height of the header band (the whole width of the A4 page)
PHOTO_ASPECT = 1.0
DARK_TEXT = "#0b1620"
SCRIM = VEIL_DEFAULT / 100  # share of the scrim laid over a banner picture so that the text reads on it

LEVELS = {"serre": "Serré", "normal": "Normal", "aere": "Aéré"}
SIZES = {"petit": "Petit", "normal": "Normal", "grand": "Grand", "tres_grand": "Très grand"}
# The settings that are one choice among a few words (the panel, the API and the checks are all built from this table):
# part -> key -> (label, {value: label}, default, graphic format only). The default is never written to a file.
CHOICES: dict[str, dict[str, tuple[str, dict[str, str], str, bool]]] = {
    "espacement": {
        "interligne": ("Interligne", LEVELS, "normal", False),
        "rubriques": ("Espace entre les rubriques", LEVELS, "normal", False),
        "elements": ("Espace entre les éléments", LEVELS, "normal", False),
    },
    "tailles": {
        "nom": ("Taille du nom", SIZES, "normal", True),
        "poste": ("Taille de l’intitulé du poste", SIZES, "normal", True),
        "rubriques": ("Taille des titres de rubriques", SIZES, "normal", True),
    },
    "decor": {
        "separateurs": (
            "Trait sous les titres (Moderne et Sobre)",
            {"filet": "Filet", "pointille": "Pointillé", "double": "Double", "aucun": "Aucun"},
            "filet",
            True,
        ),
        "puces": ("Puces des listes", {"rond": "Rondes", "carre": "Carrées", "tiret": "Tirets"}, "rond", True),
        "competences": (
            "Présentation des compétences",
            {"texte": "Texte", "pastilles": "Pastilles", "liste": "Liste"},
            "texte",
            True,
        ),
        "fond_colonne": (
            "Fond de la colonne latérale",
            {"modele": "Selon le modèle", "teinte": "Teinté", "aucun": "Aucun"},
            "modele",
            True,
        ),
        "bordure_colonne": (
            "Bordure de la colonne latérale",
            {"modele": "Selon le modèle", "aucune": "Aucune", "fine": "Fine", "marquee": "Marquée"},
            "modele",
            True,
        ),
    },
    "disposition": {
        "largeur": (
            "Largeur de la colonne latérale",
            {"etroite": "Étroite", "normale": "Normale", "large": "Large"},
            "normale",
            True,
        ),
        "colonne": ("Place de la colonne latérale", {"droite": "À droite", "gauche": "À gauche"}, "droite", True),
    },
    "entete": {
        "hauteur": (
            "Hauteur de l’en-tête",
            {"compacte": "Compacte", "normale": "Normale", "haute": "Haute"},
            "normale",
            True,
        ),
        "alignement": (
            "Alignement de l’en-tête",
            {"gauche": "À gauche", "centre": "Centré", "droite": "À droite"},
            "gauche",
            True,
        ),
        "surtitre": (
            "Surtitre au-dessus du nom",
            {"oui": "Affiché (s’il est écrit dans le CV)", "non": "Masqué"},
            "oui",
            True,
        ),
    },
    "photo": {
        "taille": (
            "Taille de la photo",
            {"petite": "Petite", "normale": "Normale", "grande": "Grande"},
            "normale",
            True,
        ),
        "position": ("Place de la photo", {"droite": "À droite", "gauche": "À gauche"}, "droite", True),
    },
}
# The sections the graphic page can set in the side column, with the ones it holds by default (the others: the main one).
PLACEABLE = {
    "profil": "Profil",
    "experiences": "Expériences",
    "projets": "Projets",
    "competences": "Compétences",
    "formation": "Formation",
    "langues": "Langues",
    "certifications": "Certifications",
    "centres_interet": "Centres d’intérêt",
    "competences_transversales": "Compétences transversales",
    "complements": "Informations complémentaires",
}
ASIDE_DEFAULT = (
    "competences",
    "formation",
    "langues",
    "certifications",
    "centres_interet",
    "competences_transversales",
    "complements",
)

# Ready-made looks: id -> (name, what it does, the block it sets). Applying one replaces the look of the CV; the
# user's own looks (`recovery.look_templates`) work the same way.
LOOKS: dict[str, tuple[str, str, dict[str, Any]]] = {
    "aere": (
        "Aéré",
        "Beaucoup d’air : interligne et espaces larges, trait en pointillé, marges larges. Remplit la page plus vite.",
        {
            "espacement": {"interligne": "aere", "rubriques": "aere", "elements": "aere"},
            "decor": {"separateurs": "pointille"},
            "marges": {"graphique": "larges", "ats": "larges"},
        },
    ),
    "compact": (
        "Compact",
        "Plus de contenu sur la page : espaces, titres, en-tête et marges resserrés.",
        {
            "espacement": {"interligne": "serre", "rubriques": "serre", "elements": "serre"},
            "tailles": {"nom": "petit", "rubriques": "petit"},
            "entete": {"hauteur": "compacte"},
            "marges": {"graphique": "etroites", "ats": "etroites"},
        },
    ),
    "centre": (
        "En-tête centré",
        "Nom et coordonnées au centre, double trait sous les titres, compétences en pastilles.",
        {
            "entete": {"alignement": "centre"},
            "decor": {"separateurs": "double", "competences": "pastilles"},
            "tailles": {"nom": "grand"},
        },
    ),
    "gauche": (
        "Colonne à gauche",
        "La colonne latérale passe à gauche, plus étroite, avec une bordure marquée ; puces en tirets.",
        {
            "disposition": {"colonne": "gauche", "largeur": "etroite"},
            "decor": {"bordure_colonne": "marquee", "puces": "tiret"},
        },
    ),
}

KEYS = (
    "modele",
    "banniere",
    "photo",
    "couleurs",
    "police",
    "echelle",
    "marges",
    "espacement",
    "tailles",
    "decor",
    "disposition",
    "entete",
    "densite",
    "pagination",
    "theme",
)
SUB_KEYS = {
    "modele": ("style", "colonnes"),
    "banniere": ("type", "modele", "couleur", "couleur2", "angle", "image", "moyenne", "voile", *BANNER_NESTED),
    "photo": ("afficher", "forme", *CHOICES["photo"]),
    "couleurs": tuple(COLORS),
    "police": ("titres", "texte"),
    "echelle": ("graphique", "ats"),
    "marges": ("graphique", "ats"),
    **{part: tuple(keys) for part, keys in CHOICES.items() if part != "photo"},
}
SUB_KEYS["disposition"] += ("colonne_droite",)
SUB_KEYS["densite"] = ("mode", "objectif", "niveau", "niveau_ats", "colonne", "cible", "perso")
SUB_KEYS["pagination"] = ("sauts",)
SUB_KEYS["theme"] = ("id",)  # the theme this look was given (a mark: nothing is printed from it, see themes.py)


def apply_look(block: Any, look_block: Mapping[str, Any]) -> dict[str, Any]:
    """`block` with the parts that `look_block` sets replaced by it (the other parts of `block` stay)."""
    return normalise({**normalise(block or {}), **copy.deepcopy(dict(look_block))})


def template_block(block: Any) -> dict[str, Any]:
    """What a saved look keeps of a block: everything but the banner picture (it belongs to this workspace)."""
    block = normalise(block or {})
    banner = block.get("banniere")
    if isinstance(banner, Mapping) and (banner.get("type") == "image" or "image" in banner):
        block.pop("banniere")
    return block


# ------------------------------------------------------------------------------------------------ colours


def _rgb(colour: str) -> tuple[int, int, int]:
    return int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16)


def _hex(red: float, green: float, blue: float) -> str:
    return "#{:02x}{:02x}{:02x}".format(*(max(0, min(255, round(c))) for c in (red, green, blue)))


def luminance(colour: str) -> float:
    """The WCAG relative luminance of `#rrggbb` (0 black, 1 white)."""

    def channel(value: int) -> float:
        value_ = value / 255
        return value_ / 12.92 if value_ <= 0.03928 else ((value_ + 0.055) / 1.055) ** 2.4

    red, green, blue = (channel(c) for c in _rgb(colour))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first: str, second: str) -> float:
    """The WCAG contrast ratio between two `#rrggbb` colours (1 to 21)."""
    bright, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (bright + 0.05) / (dark + 0.05)


def blend(base: str, over: str, alpha: float) -> str:
    """`over` laid on `base` with the opacity `alpha`."""
    return _hex(*(b * (1 - alpha) + o * alpha for b, o in zip(_rgb(base), _rgb(over), strict=True)))


def readable_text(background: str) -> str:
    """White or a near-black text, whichever reads better on `background`; pure black or white as a last resort so
    that the ratio is always at least `MIN_CONTRAST` (the best of black and white never falls under 4.58)."""
    candidates = ("#ffffff", DARK_TEXT)
    best = max(candidates, key=lambda text: contrast(text, background))
    if contrast(best, background) >= MIN_CONTRAST:
        return best
    return max(("#ffffff", "#000000"), key=lambda text: contrast(text, background))


def readable_accent(
    backgrounds: tuple[str, ...], text: str, preferred: tuple[str, ...] = ("#1bc5eb", "#27e0ff")
) -> str:
    """The first of the lively `preferred` colours that reads on every background, else the text colour itself."""
    for candidate in preferred:
        if all(contrast(candidate, background) >= MIN_CONTRAST for background in backgrounds):
            return candidate
    return text


def veil_share(banner: Mapping[str, Any]) -> float:
    """The share of the veil over a banner picture (0 to 0.9): the banner's `voile` in %, else `SCRIM`."""
    value = banner.get("voile")
    return max(0, min(VEIL_MAX, value)) / 100 if _is_number(value) else SCRIM


def picture_text(average: str, scrim: float = SCRIM) -> tuple[str, str]:
    """(text colour, scrim colour) for a banner picture whose average colour is `average`: white text on a dark veil
    over a dark picture, dark text on a light veil over a light one, whichever reads better."""
    options = []
    for text, veil in (("#ffffff", "#000000"), (DARK_TEXT, "#ffffff")):
        options.append((contrast(text, blend(average, veil, scrim)), text, veil))
    _, text, veil = max(options)
    return text, veil


# ------------------------------------------------------------------------------------- normalise, validate


def _hex_or_none(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and HEX.fullmatch(value.strip()) else None


def normalise(block: Any) -> Any:
    """The canonical form of an ``apparence`` block: known keys in a fixed order, texts trimmed, numbers rounded,
    empty parts dropped; keys it does not know are kept after the others. A value of the wrong kind is left as it
    is for `problems` to report. An empty result is ``{}``."""
    if not isinstance(block, Mapping):
        return block
    result: dict[str, Any] = {}
    for key in KEYS:
        value = block.get(key)
        if value is None:
            continue
        if not isinstance(value, Mapping):
            result[key] = copy.deepcopy(value)
            continue
        if key in ("densite", "pagination"):
            if special := (density.normalise(value) if key == "densite" else _pagination(value)):
                result[key] = special
            continue
        part: dict[str, Any] = {}
        for sub in SUB_KEYS[key]:
            item = value.get(sub)
            if item is None or item == "":
                continue
            if isinstance(item, str):
                item = item.strip()
            if key == "echelle" and isinstance(item, (int, float)) and not isinstance(item, bool):
                item = round(float(item), 2)
            part[sub] = item
        part.update({k: copy.deepcopy(v) for k, v in value.items() if k not in SUB_KEYS[key] and v is not None})
        if key == "banniere":
            _clean_banner_parts(part)
        if part:
            result[key] = part
    result.update({k: copy.deepcopy(v) for k, v in block.items() if k not in KEYS and v is not None})
    return result


def _clean_banner_parts(banner: dict[str, Any]) -> None:
    """Trim the small sub-parts of a banner (top rule, ornaments, text colours) and drop the empty ones."""
    for name in BANNER_NESTED:
        value = banner.get(name)
        if not isinstance(value, Mapping):
            continue
        kept = {
            k: (round(float(v), 2) if k == "epaisseur" and _is_number(v) else v.strip() if isinstance(v, str) else v)
            for k, v in value.items()
            if v is not None and v != ""
        }
        if kept:
            banner[name] = kept
        else:
            del banner[name]


def _pagination(value: Mapping[str, Any]) -> dict[str, Any]:
    """The canonical ``pagination`` part: the sections that start a page, once each (a wrong kind is left for `problems`)."""
    breaks = value.get("sauts")
    if isinstance(breaks, list):
        breaks = [item.strip() if isinstance(item, str) else item for item in breaks if item]
        if all(isinstance(item, str) for item in breaks):
            breaks = list(dict.fromkeys(breaks))
    return {"sauts": breaks} if breaks else {}


def _part(block: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    """One section of a block, `{}` when it is missing or not a section (`problems` reports that)."""
    value = block.get(key)
    return value if isinstance(value, Mapping) else {}


def _is_number(value: Any) -> TypeGuard[int | float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _banner_problems(banner: Mapping[str, Any], where: str) -> list[str]:
    """The problems of the settings a banner adds to its type: angle, veil, top rule, ornaments and text colours."""
    found: list[str] = []
    angle, veil = banner.get("angle"), banner.get("voile")
    if angle is not None and not (_is_number(angle) and 0 <= angle <= 360):
        found.append(f"{where} : l’angle du dégradé va de 0 à 360 degrés.")
    if veil is not None and not (_is_number(veil) and 0 <= veil <= VEIL_MAX):
        found.append(f"{where} : le voile de l’image va de 0 à {VEIL_MAX} %.")
    for name, keys in BANNER_NESTED.items():
        value = banner.get(name)
        if value is None:
            continue
        if not isinstance(value, Mapping):
            found.append(f"{where} : « bannière / {name} » n’a pas le bon format.")
            continue
        unknown = sorted(set(value) - set(keys))
        if unknown:
            found.append(f"{where} : « bannière / {name} » ne connaît pas {', '.join(unknown)}.")
        for key, item in value.items():
            if key == "actif" and not isinstance(item, bool):
                found.append(f"{where} : « bannière / {name} / actif » doit être oui ou non.")
            elif key == "couleur" or name == "textes":
                if key in keys and _hex_or_none(item) is None:
                    found.append(f"{where} : la couleur « bannière / {name} / {key} » doit s’écrire #123ABC.")
            elif key == "epaisseur" and not (_is_number(item) and RULE_MIN <= item <= RULE_MAX):
                found.append(f"{where} : l’épaisseur du liseré va de {RULE_MIN:g} à {RULE_MAX:g} mm.")
            elif key == "opacite" and not (_is_number(item) and 0 <= item <= 100):
                found.append(f"{where} : l’opacité des décorations va de 0 à 100 %.")
            elif key == "taille" and item not in ORNAMENT_SIZES:
                found.append(f"{where} : la taille des décorations est {', '.join(ORNAMENT_SIZES)}.")
            elif key == "position" and item not in ORNAMENT_SIDES:
                found.append(f"{where} : la place des décorations est {', '.join(ORNAMENT_SIDES)}.")
    return found


def problems(block: Any, where: str) -> list[str]:
    """Every problem of a normalised ``apparence`` block, as French sentences that start with `where`."""
    if block is None:
        return []
    if not isinstance(block, Mapping):
        return [f"{where} : « apparence » n’a pas le bon format."]
    found: list[str] = []

    def choice(part: str, key: str, allowed: Any, label: str) -> None:
        value = block.get(part, {}).get(key) if isinstance(block.get(part), Mapping) else None
        # a list or a mapping typed by hand is not hashable, and `true` is not the number 1: neither is a known choice
        known = isinstance(value, (str, int, float)) and not isinstance(value, bool) and value in allowed
        if value is not None and not known:
            found.append(f"{where} : {label} « {value} » est inconnu (au choix : {', '.join(map(str, allowed))}).")

    for key in KEYS:
        if key in block and not isinstance(block[key], Mapping):
            found.append(f"{where} : « apparence / {key} » n’a pas le bon format.")
    choice("modele", "style", STYLES, "le modèle")
    choice("modele", "colonnes", COLUMNS, "le nombre de colonnes")
    choice("banniere", "type", BANNER_TYPES, "le type de bannière")
    choice("banniere", "modele", PRESETS, "le modèle de bannière")
    found += _banner_problems(_part(block, "banniere"), where)
    choice("photo", "forme", SHAPES, "la forme de la photo")
    choice("police", "titres", TITLE_FONTS, "la police des titres")
    choice("police", "texte", BODY_FONTS, "la police du texte")
    for layout in ("graphique", "ats"):
        choice("marges", layout, MARGINS, f"la marge du CV {layout}")
    for part, keys in CHOICES.items():
        for key, (label, options, _default, _graphic) in keys.items():
            choice(part, key, options, label[0].lower() + label[1:])
    aside = _part(block, "disposition").get("colonne_droite")
    if aside is not None and not (
        isinstance(aside, list) and all(isinstance(i, str) and i in PLACEABLE for i in aside)
    ):
        found.append(f"{where} : la colonne latérale ne peut contenir que {', '.join(PLACEABLE)}.")
    found += density.problems(block.get("densite"), where)
    mark = _part(block, "theme").get("id")
    if mark is not None and not (isinstance(mark, str) and 0 < len(mark) <= 40):
        found.append(f"{where} : le thème d’origine doit être un identifiant de 40 caractères au plus.")
    breaks = _part(block, "pagination").get("sauts")
    if breaks is not None and not (
        isinstance(breaks, list) and all(isinstance(i, str) and i in PLACEABLE for i in breaks)
    ):
        found.append(f"{where} : un saut de page ne peut précéder que {', '.join(PLACEABLE)}.")
    banner = _part(block, "banniere")
    for key in ("couleur", "couleur2", "moyenne"):
        if key in banner and _hex_or_none(banner[key]) is None:
            found.append(f"{where} : la couleur de la bannière doit s’écrire #123ABC.")
    if banner.get("type") == "unie" and "couleur" not in banner:
        found.append(f"{where} : une bannière unie demande une couleur.")
    if banner.get("type") == "degrade" and not ("couleur" in banner and "couleur2" in banner):
        found.append(f"{where} : un dégradé demande deux couleurs.")
    if "image" in banner and not images.valid_id(banner["image"]):
        found.append(f"{where} : la référence de l’image de la bannière n’est pas valide.")
    if banner.get("type") == "image" and "image" not in banner:
        found.append(f"{where} : une bannière image demande une image.")
    colours = _part(block, "couleurs")
    for key, value in colours.items():
        if key in COLORS and _hex_or_none(value) is None:
            found.append(f"{where} : la couleur « {COLORS[key][1]} » doit s’écrire #123ABC.")
    photo = _part(block, "photo")
    if "afficher" in photo and not isinstance(photo["afficher"], bool):
        found.append(f"{where} : « afficher la photo » doit être oui ou non.")
    scales = _part(block, "echelle")
    for layout, value in scales.items():
        if layout in ("graphique", "ats") and not (_is_number(value) and SCALE_MIN <= value <= SCALE_MAX):
            found.append(
                f"{where} : la taille du texte du CV {layout} doit être entre {SCALE_MIN:.0%} et {SCALE_MAX:.0%}."
            )
    return found


# ------------------------------------------------------------------------------------------------ effective


def effective(block: Mapping[str, Any] | None, fmt: str | None = None) -> dict[str, Any]:
    """The whole appearance with the defaults filled in (what the user sees when nothing was changed). Pure. `fmt`
    "ats": the density of the ATS format (`density.effective`).

    Colours and text sizes are not here when the CV does not set them: they come from the workspace's theme.css.
    """
    block = normalise(block or {})
    modele = block.get("modele", {})
    banner = block.get("banniere", {})
    photo = block.get("photo", {})
    choices = {part: {key: spec[2] for key, spec in keys.items()} for part, keys in CHOICES.items()}
    choices["disposition"]["colonne_droite"] = list(ASIDE_DEFAULT)  # type: ignore[assignment]
    for part, values in choices.items():
        values.update(_part(block, part))
    breaks = _part(block, "pagination").get("sauts")
    return {
        "densite": density.effective(block.get("densite"), fmt),
        "pagination": {"sauts": list(breaks) if isinstance(breaks, list) else []},
        "style": modele.get("style", DEFAULT_STYLE),
        "colonnes": modele.get("colonnes", DEFAULT_COLUMNS),
        "banniere": {**DEFAULT_BANNER, "couleur": SOLID_DEFAULT, **banner},
        **choices,
        "photo": {"afficher": False, "forme": DEFAULT_SHAPE, **choices["photo"], **photo},
        "couleurs": {key: value for key, value in block.get("couleurs", {}).items() if key in COLORS},
        "police": dict(block.get("police", {})),
        "echelle": dict(block.get("echelle", {})),
        "marges": {"graphique": DEFAULT_MARGIN, "ats": DEFAULT_MARGIN, **block.get("marges", {})},
    }


def banner_colours(banner: Mapping[str, Any]) -> tuple[str, str, tuple[str, ...]]:
    """(text colour, accent colour, the colours behind the text) of a banner of the graphic format.

    For no banner the text is on the page itself, so this is only meaningful for the others."""
    kind = banner.get("type", "modele")
    if kind == "modele":
        preset = PRESETS[banner.get("modele", DEFAULT_PRESET)]
        return preset["text"], preset["accent"], tuple(preset["stops"])
    if kind in ("unie", "degrade"):
        stops = gradient_stops(banner)
        text = max(("#ffffff", DARK_TEXT), key=lambda candidate: min(contrast(candidate, stop) for stop in stops))
        if min(contrast(text, stop) for stop in stops) < MIN_CONTRAST:
            text = max(("#ffffff", "#000000"), key=lambda c: min(contrast(c, stop) for stop in stops))
        return text, readable_accent(stops, text), stops
    if kind == "image":
        average = _hex_or_none(banner.get("moyenne")) or "#808080"
        scrim = veil_share(banner)
        text, veil = picture_text(average, scrim)
        behind = blend(average, veil, scrim)
        return text, readable_accent((behind,), text), (behind,)
    return "", "", ()


def gradient_stops(banner: Mapping[str, Any]) -> tuple[str, ...]:
    """The colours a solid or gradient banner is painted with: one for `unie`, two for `degrade`."""
    first = _hex_or_none(banner.get("couleur")) or (
        GRADIENT_DEFAULT[0] if banner.get("type") == "degrade" else SOLID_DEFAULT
    )
    if banner.get("type") == "degrade":
        return first, _hex_or_none(banner.get("couleur2")) or GRADIENT_DEFAULT[1]
    return (first,)


def _base_colours(look: Mapping[str, Any], theme_colours: Mapping[str, str] | None) -> dict[str, str]:
    """The colours the CV prints with: the style sheets' defaults, the theme's, then the CV's own."""
    base = {
        "paper": "#ffffff",
        "white": "#ffffff",
        "ink": "#102b48",
        "muted": "#526a7b",
        "navy": "#00192d",
        "turquoise": "#1bc5eb",
        "ice": "#eef7fb",
    }
    base.update({k: v for k, v in (theme_colours or {}).items() if _hex_or_none(v)})
    base.update(look["couleurs"])
    return base


def warnings(block: Mapping[str, Any] | None, theme_colours: Mapping[str, str] | None = None) -> list[str]:
    """Readability warnings (French), none of which blocks anything: low contrast of the colours the CV prints with."""
    look = effective(block)
    base = _base_colours(look, theme_colours)
    found = []

    def check(foreground: str, background: str, what: str) -> None:
        ratio = contrast(base[foreground], base[background])
        if ratio < MIN_CONTRAST:
            found.append(f"{what} : contraste de {ratio:.1f} pour 1, {MIN_CONTRAST:g} pour 1 recommandé.")

    check("ink", "paper", "Le texte principal est peu lisible sur le fond de la page")
    check("muted", "paper", "Le texte discret est peu lisible sur le fond de la page")
    check("ink", "ice", "Le texte principal est peu lisible sur le fond de la colonne de droite")
    check("muted", "ice", "Le texte discret est peu lisible sur le fond de la colonne de droite")
    check("navy", "paper", "Les titres sont peu lisibles sur le fond de la page")
    banner = look["banniere"]
    if (
        banner["type"] == "modele" and banner.get("modele", DEFAULT_PRESET) == DEFAULT_PRESET
    ):  # the original band is painted from `navy`
        check("white", "navy", "Le texte de l’en-tête est peu lisible sur le fond de l’en-tête")
        check("turquoise", "navy", "Le poste, dans l’en-tête, est peu lisible sur le fond de l’en-tête")
    found += _banner_warnings(look, base)
    if look["photo"]["afficher"] and 8.5 + PHOTO_MM[look["photo"]["taille"]] + 1.2 > header_mm(look) - (
        2.5 if banner["type"] == "modele" and banner.get("modele", DEFAULT_PRESET) == DEFAULT_PRESET else 0
    ):
        found.append(
            "La photo est trop grande pour cet en-tête : prenez une photo plus petite ou un en-tête plus haut."
        )
    if banner["type"] == "image":
        text, _accent, behind = banner_colours(banner)
        ratio = contrast(text, behind[0])
        if ratio < MIN_CONTRAST:
            found.append(
                f"Le texte de l’en-tête sera difficile à lire sur cette image (contraste de {ratio:.1f} pour 1 "
                "sur sa couleur moyenne) : choisissez une image plus uniforme."
            )
    return found


def _behind_header(banner: Mapping[str, Any], base: Mapping[str, str]) -> tuple[str, ...]:
    """The colours the header texts are printed on."""
    if banner["type"] == "aucune":
        return (base["paper"],)
    if banner["type"] == "modele" and banner.get("modele", DEFAULT_PRESET) == DEFAULT_PRESET:
        return (base["navy"], "#021426")
    return banner_colours(banner)[2]


def _banner_warnings(look: Mapping[str, Any], base: Mapping[str, str]) -> list[str]:
    """Contrast of the header texts the banner paints itself or the CV set by hand, and a right-aligned text under a
    right-hand photo. None of them blocks anything."""
    banner, found = look["banniere"], []
    texts = _part(banner, "textes")
    behind = _behind_header(banner, base)
    auto_text = banner_colours(banner)[0] if banner["type"] not in ("aucune",) else ""
    if (
        banner["type"] in ("degrade", "unie")
        and auto_text
        and min(contrast(auto_text, c) for c in behind) < MIN_CONTRAST
    ):
        found.append(
            "Le texte de l’en-tête sera difficile à lire sur ces couleurs : choisissez des couleurs plus franches."
        )
    for key, what in BANNER_TEXTS.items():
        colour = _hex_or_none(texts.get(key))
        if key == "soulignement" or colour is None or not behind:
            continue
        worst = min(contrast(colour, c) for c in behind)
        if worst < MIN_CONTRAST:
            found.append(
                f"La couleur choisie pour {what} est peu lisible sur la bannière : contraste de {worst:.1f} pour 1, "
                f"{MIN_CONTRAST:g} pour 1 recommandé."
            )
    if look["entete"]["alignement"] == "droite" and look["photo"]["afficher"] and look["photo"]["position"] == "droite":
        found.append(
            "Le texte aligné à droite passe sous la photo : placez la photo à gauche ou alignez le texte à gauche."
        )
    return found


def _nudge(
    colours: tuple[str, ...], worst: Callable[[tuple[str, ...]], float]
) -> tuple[tuple[str, ...], float, float] | None:
    """`colours` moved together toward black or white by the smallest step after which `worst` (the lowest contrast
    they cause) reaches `MIN_CONTRAST`: (new colours, ratio before, ratio after). None when nothing is wrong or no
    step is enough."""
    before = worst(colours)
    if before >= MIN_CONTRAST:
        return None
    for step in range(1, 21):
        for end in ("#000000", "#ffffff"):
            moved = tuple(blend(colour, end, step / 20) for colour in colours)
            if (after := worst(moved)) >= MIN_CONTRAST:
                return moved, before, after
    return None


def contrast_fix(
    block: Mapping[str, Any] | None, theme_colours: Mapping[str, str] | None = None
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """`block` with the low contrasts that `warnings` reports mended by the smallest change, and what changed
    (`part`, `key`, `what`, `before`, `after`, `ratio_before`, `ratio_after`). A colour is nudged toward black or white
    (its hue stays), the veil of a banner picture is raised; the style, the banner model, the layout and every colour
    that already reads stay as they are. What no step can mend (an unreadable picture) stays in `warnings`."""
    new = copy.deepcopy(dict(block or {}))
    changes: list[dict[str, Any]] = []

    def record(part: str, key: str, what: str, before: str, after: str, ratios: tuple[float, float]) -> None:
        changes.append(
            {
                "part": part,
                "key": key,
                "what": what,
                "before": before,
                "after": after,
                "ratio_before": round(ratios[0], 1),
                "ratio_after": round(ratios[1], 1),
            }
        )

    look = effective(new)
    base = _base_colours(look, theme_colours)
    banner = look["banniere"]
    original = banner["type"] == "modele" and banner.get("modele", DEFAULT_PRESET) == DEFAULT_PRESET

    def on_pages(colour: str) -> float:
        return min(contrast(colour, base["paper"]), contrast(colour, base["ice"]))

    def navy(colour: str) -> float:  # the titles on the page, and the original band painted with it
        return min(contrast(colour, base["paper"]), contrast("#ffffff", colour) if original else 21)

    def turquoise(colour: str) -> float:
        return contrast(colour, base["navy"]) if original else 21

    def mend(key: str, worst: Callable[[str], float]) -> None:
        if (moved := _nudge((base[key],), lambda colours: worst(colours[0]))) is not None:
            new.setdefault("couleurs", {})[key] = moved[0][0]
            record("couleurs", key, COLORS[key][1], base[key], moved[0][0], (moved[1], moved[2]))
            base[key] = moved[0][0]

    for key, worst in (("ink", on_pages), ("muted", on_pages), ("navy", navy), ("turquoise", turquoise)):
        mend(key, worst)

    if banner["type"] in ("unie", "degrade"):
        stops = gradient_stops(banner)
        keys = ("couleur", "couleur2")[: len(stops)]

        def text_on(colours: tuple[str, ...]) -> float:
            text, _accent, behind = banner_colours({**banner, **dict(zip(keys, colours, strict=True))})
            return min(contrast(text, colour) for colour in behind)

        if (moved := _nudge(stops, text_on)) is not None:
            for key, before, after in zip(keys, stops, moved[0], strict=True):
                new.setdefault("banniere", {})[key] = after
                record("banniere", key, "Couleur de la bannière", before, after, (moved[1], moved[2]))
    elif banner["type"] == "image":
        text, _accent, behind = banner_colours(banner)
        ratio = contrast(text, behind[0])
        for veil in range(round(veil_share(banner) * 100) + 5, VEIL_MAX + 1, 5) if ratio < MIN_CONTRAST else ():
            text, _accent, behind = banner_colours({**banner, "voile": veil})
            if (reading := contrast(text, behind[0])) >= MIN_CONTRAST:
                new.setdefault("banniere", {})["voile"] = veil
                record(
                    "banniere",
                    "voile",
                    "Voile de l’image",
                    f"{veil_share(banner) * 100:g} %",
                    f"{veil} %",
                    (ratio, reading),
                )
                break

    banner = effective(new)["banniere"]  # the texts are judged on the banner as it now is
    behind = _behind_header(banner, base)
    for key, what in BANNER_TEXTS.items():
        colour = _hex_or_none(_part(banner, "textes").get(key))
        if key == "soulignement" or colour is None or not behind:
            continue
        if (moved := _nudge((colour,), lambda colours: min(contrast(colours[0], c) for c in behind))) is not None:
            new.setdefault("banniere", {}).setdefault("textes", {})[key] = moved[0][0]
            record(
                "banniere", f"textes.{key}", f"Texte de l’en-tête : {what}", colour, moved[0][0], (moved[1], moved[2])
            )
    return new, changes


# ---------------------------------------------------------------------------------------------------- CSS


# What the settings of `CHOICES` turn into (the base values are the ones of visuel.css and ats.css).
FACTOR = {"serre": 0.6, "aere": 1.6}  # of the gaps between sections and between items
LINE = {"visuel": (1.25, {"serre": 1.12, "aere": 1.42}), "ats": (1.22, {"serre": 1.1, "aere": 1.38})}
GAPS = {  # layout -> (section gap, {selector: gap}) in mm, in the order of the style sheet
    "visuel": (
        2.4,
        {".entry": 1.6, ".main-role": 2, ".skill": 1.65, ".project": 1.45, ".formation": 1.7, ".complement": 1.5},
    ),
    "ats": (1.15, {".entry": 1, ".skill": 0.55, ".formation": 0.8, ".complement": 0.8}),
}
ZOOM = {"petit": 0.88, "grand": 1.15, "tres_grand": 1.3}  # `zoom` follows the text scale: it multiplies what is there
HEADER_MM = {
    "compacte": -6,
    "normale": 0,
    "haute": 8,
}  # the change of the header, in mm: header + columns = 288 of 297 mm
PHOTO_MM = {"petite": 24, "normale": 30, "grande": 36}
GRID = {"etroite": (138, 72), "normale": (126, 84), "large": (114, 96)}  # main column, side column, in mm
ASIDE_BORDER = {
    "moderne": ".3mm solid var(--border)",
    "sobre": ".3mm solid var(--border)",
    "professionnel": ".5mm solid var(--navy)",
}
BORDER = {"aucune": "0", "fine": ".3mm solid var(--border)", "marquee": ".8mm solid var(--navy)"}
BULLETS = {"carre": "square", "tiret": '"– "'}
RULES = {
    "pointille": "border-bottom-style: dotted;",
    "double": "border-bottom-style: double; border-bottom-width: .9mm;",
    "aucun": "border-bottom: 0; padding-bottom: 0;",
}


@dataclass
class Plan:
    """What the appearance changes in one printed page (everything empty or None = the page as it always was)."""

    body_classes: str = ""  # " tpl-sobre cols-1 has-photo": added to the body class, with its leading space
    models_css: bool = False  # join styles/visuel-modeles.css (before the text scale is applied)
    css: str = ""  # generated rules, appended after the style sheet
    single_column: bool = False  # the graphic page in one column (the template writes a single `main`)
    skills_style: str = "texte"  # how the template writes the skills of the graphic page: texte | pastilles | liste
    aside: tuple[str, ...] = ASIDE_DEFAULT  # the sections of the side column of the graphic page
    text_scale: float | None = None
    text_factor: float = 1.0  # the density's text setting: multiplies the text scale
    warnings: list[str] = field(default_factory=list)


def _front(layout: str) -> str:
    return "body.visuel" if layout == "visuel" else "body.ats"


def _banner_css(banner: Mapping[str, Any], image_uri: Callable[[str], str] | None) -> str:
    """The rules that repaint the header band of the graphic format ("" for the original band with nothing added)."""
    kind = banner["type"]
    original = kind == "modele" and banner.get("modele", DEFAULT_PRESET) == DEFAULT_PRESET
    front = "body.visuel"
    if kind == "aucune":
        css = (
            f"{front} header {{ background: none; border-top: 0; border-bottom: .3mm solid var(--border); "
            "color: var(--ink); height: 44mm; padding-top: 8.5mm; }\n"
            f"{front} header::after, {front} .bubble {{ display: none; }}\n"
            f"{front} .job {{ color: var(--navy); }}\n"
            f"{front} .contacts {{ color: var(--ink); }}\n"
            f"{front} nav a {{ color: var(--ink); border-bottom-color: var(--copper); }}\n"
            f"{front} .columns {{ height: 244mm; }}\n"
        )
        return css + _banner_extras(banner, "var(--navy)", False)
    if original:
        return _banner_extras(banner, "var(--turquoise)", True)  # the original band is already in visuel.css
    text, accent, _ = banner_colours(banner)
    paint, deco, veil = "", ("", "", ""), ""
    if kind == "modele":
        preset = PRESETS[banner.get("modele", DEFAULT_PRESET)]
        paint, deco = preset["paint"], preset["deco"]
    elif kind == "unie":
        paint = banner["couleur"]
    elif kind == "degrade":
        first, last = gradient_stops(banner)
        angle = banner.get("angle", GRADIENT_DEFAULT[2])
        paint = f"linear-gradient({angle:g}deg, {first}, {last})"
    else:
        if image_uri is None:
            raise ValueError("Une bannière image demande l’image elle-même.")
        scrim = veil_share(banner)
        red, green, blue = _rgb(picture_text(_hex_or_none(banner.get("moyenne")) or "#808080", scrim)[1])
        shade = f"rgba({red},{green},{blue},{scrim:g})"
        paint = f'url("{image_uri(banner["image"])}") center / cover no-repeat'
        # The veil is a flat translucent layer, not `linear-gradient(shade, shade)`: Skia prints a white one as mid-grey.
        veil = (
            f'{front} header::before {{ content: ""; position: absolute; left: 0; top: 0; right: 0; bottom: 0; '
            f"background: {shade}; }}"
        )
    line, fill, ring = deco
    rules = [f"{front} header {{ background: {paint}; border-top: 0; color: {text}; padding-top: 8.5mm; }}"]
    if veil:
        rules.append(veil)
    if ring:
        rules.append(
            f"{front} header::after {{ border-color: rgba({ring},.3); "
            f"box-shadow: 0 0 0 8mm rgba({ring},.07), 0 0 0 20mm rgba({ring},.05); }}"
        )
    else:
        rules.append(f"{front} header::after {{ display: none; }}")
    if line:
        rules.append(
            f"{front} .bubble {{ border-color: rgba({line},.8); opacity: 1; "
            f"{'background: rgba(' + fill + '); ' if fill else ''}}}"
        )
    else:
        rules.append(f"{front} .bubble {{ display: none; }}")
    rules += [
        f"{front} header > h1, {front} header > p, {front} header > nav {{ position: relative; z-index: 1; }}",
        f"{front} .job {{ color: {accent}; }}",
        f"{front} .contacts {{ color: {text}; }}",
        f"{front} nav a {{ color: {text}; border-bottom-color: {accent}; }}",
    ]
    return "\n".join(rules) + "\n" + _banner_extras(banner, accent, False)


def share(value: Any, default: float = 1.0) -> float:
    """A percentage (0 to 100) as a share between 0 and 1."""
    return max(0, min(100, value)) / 100 if _is_number(value) else default


# The ornaments of the original band (bubbles: size, distance from the side, from the top, in mm; the ring).
BUBBLES = ((7, 27, 9), (3.5, 20, 6), (2, 18, 15))
RING = (75, 23, 37)  # size, and how far it goes out of the band on the side and at the bottom, in mm


def _banner_extras(banner: Mapping[str, Any], accent: str, original: bool) -> str:
    """What a banner sets on top of its type: the top rule, the ornaments and the colours of the header texts."""
    front, css = "body.visuel", ""
    rule = banner.get("filet")
    if isinstance(rule, Mapping):
        if rule.get("actif", True):
            thickness = rule.get("epaisseur", RULE_DEFAULT[0])
            colour = rule.get("couleur") or ("var(--turquoise)" if original else accent)
            css += (
                f"{front} header {{ border-top: {thickness:g}mm solid {colour}; "
                f"padding-top: {max(0, 8.5 - thickness):g}mm; }}\n"
            )
        else:  # the band keeps its geometry: what the rule took is given back as padding
            css += f"{front} header {{ border-top: 0; padding-top: 8.5mm; }}\n"
    ornaments = banner.get("decorations")
    if isinstance(ornaments, Mapping):
        css += _ornaments_css(ornaments)
    texts = banner.get("textes")
    if isinstance(texts, Mapping):
        for key, selector, prop in (
            ("nom", "h1", "color"),
            ("poste", ".job", "color"),
            ("contact", ".contacts", "color"),
            ("liens", "nav a", "color"),
            ("soulignement", "nav a", "border-bottom-color"),
        ):
            if key in texts:
                css += f"{front} header {selector} {{ {prop}: {texts[key]}; }}\n"
    return css


def _ornaments_css(ornaments: Mapping[str, Any]) -> str:
    """The bubbles and the big ring of the header, repainted: colour, opacity, size and side (or hidden)."""
    front = "body.visuel"
    if not ornaments.get("actif", True):
        return f"{front} header::after, {front} .bubble {{ display: none; }}\n"
    red, green, blue = _rgb(ornaments.get("couleur", ORNAMENT_DEFAULT))
    opacity = share(ornaments.get("opacite"))
    scale = ORNAMENT_SIZES[ornaments.get("taille", "normale")][1]
    side, other = ("left", "right") if ornaments.get("position") == "gauche" else ("right", "left")
    css = f"{front} header > h1, {front} header > p, {front} header > nav {{ position: relative; z-index: 1; }}\n"
    for number, (size, across, down) in zip(("one", "two", "three"), BUBBLES, strict=True):
        css += (
            f"{front} .bubble-{number} {{ display: block; width: {size * scale:g}mm; height: {size * scale:g}mm; "
            f"{side}: {across}mm; {other}: auto; top: {down}mm; opacity: 1; background: none; "
            f"border-color: rgba({red},{green},{blue},{round(0.8 * opacity, 3):g}); }}\n"
        )
    ring, out_side, out_down = RING
    css += (
        f"{front} header::after {{ display: block; width: {ring * scale:g}mm; height: {ring * scale:g}mm; "
        f"{side}: -{out_side * scale:g}mm; {other}: auto; bottom: -{out_down * scale:g}mm; "
        f"border-color: rgba({red},{green},{blue},{round(0.3 * opacity, 3):g}); "
        f"box-shadow: 0 0 0 {8 * scale:g}mm rgba({red},{green},{blue},{round(0.07 * opacity, 3):g}), "
        f"0 0 0 {20 * scale:g}mm rgba({red},{green},{blue},{round(0.05 * opacity, 3):g}); }}\n"
    )
    return css


def _kicker_css(look: Mapping[str, Any]) -> str:
    """The surtitre above the name (only for a CV that has one): its look, or nothing when it is hidden."""
    front = "body.visuel"
    if look["entete"]["surtitre"] == "non":
        return f"{front} .kicker {{ display: none; }}\n"
    banner = look["banniere"]
    kind, original = (
        banner["type"],
        banner["type"] == "modele" and banner.get("modele", DEFAULT_PRESET) == DEFAULT_PRESET,
    )
    accent = "var(--turquoise)" if original else "var(--navy)" if kind == "aucune" else banner_colours(banner)[1]
    colour = _part(banner, "textes").get("surtitre", accent)
    return (
        f"{front} .kicker {{ margin: 0 0 1.4mm; font-size: {typography.KICKER_PT:g}pt; line-height: 1.1; letter-spacing: .16em; "
        f"text-transform: uppercase; font-weight: 600; color: {colour}; position: relative; z-index: 1; }}\n"
    )


def _side_delta(look: Mapping[str, Any]) -> float:
    """The change of the graphic sheet's side margins in mm: the level of « Marges » plus the density's setting."""
    return GRAPHIC_MARGINS[look["marges"]["graphique"]] + look["densite"]["marge_h"]


def _margin_css(look: Mapping[str, Any], layout: str) -> str:
    level = look["marges"][layout if layout == "ats" else "graphique"]
    across, down = look["densite"]["marge_h"], look["densite"]["marge_v"]
    if level == DEFAULT_MARGIN and not across and not down:
        return ""
    if layout == "ats":
        vertical, side = ATS_MARGINS[level]
        vertical, side = max(0, vertical + down), max(0, side + across)
        return (
            f"@page {{ size: A4; margin: {vertical:g}mm {side:g}mm; }}\n.page {{ max-width: {210 - 2 * side:g}mm; }}\n"
        )
    delta = _side_delta(look)
    css = ""
    if level != DEFAULT_MARGIN or across:
        sides = f"{13 + delta:g}mm"
        css = (
            f"body.visuel header {{ padding-left: {sides}; padding-right: {sides}; }}\n"
            f"body.visuel main {{ padding-left: {12 + delta:g}mm; }}\n"
            f"body.visuel .single main {{ padding-right: {12 + delta:g}mm; }}\n"
            f"body.visuel aside {{ padding-right: {7 + delta:g}mm; }}\n"
            f"body.visuel footer {{ left: {12 + delta:g}mm; right: {12 + delta:g}mm; }}\n"
            f"body.visuel.flux footer {{ margin: 0 {12 + delta:g}mm; }}\n"
        )
    return css


def _photo_css(look: Mapping[str, Any]) -> str:
    banner = look["banniere"]
    _, accent, _ = banner_colours(banner) if banner["type"] != "aucune" else ("", "var(--navy)", ())
    radius = SHAPE_CSS[look["photo"]["forme"]]
    size = PHOTO_MM[look["photo"]["taille"]]
    left = look["photo"]["position"] == "gauche"
    delta = _side_delta(look)
    side = f"left: {13 + delta:g}mm" if left else "right: 13mm"
    css = (
        f"body.visuel .photo {{ position: absolute; {side}; top: 8.5mm; width: {size}mm; height: {size}mm; "
        f"object-fit: cover; border-radius: {radius}; border: .6mm solid {accent}; background: var(--paper); z-index: 1; }}\n"
        f"body.visuel.has-photo header > h1, body.visuel.has-photo header > p, body.visuel.has-photo header > nav "
        f"{{ max-width: {150 - (size - 30)}mm; flex-wrap: wrap; }}\n"
        "body.visuel.has-photo .bubble { display: none; }\n"
    )
    if left:  # the texts start after the picture
        css += f"body.visuel.has-photo header {{ padding-left: {13 + delta + size + 5:g}mm; }}\n"
    return css


def _font_css(look: Mapping[str, Any]) -> str:
    fonts = look["police"]
    css = ""
    if "texte" in fonts:
        css += f"body {{ font-family: {FONTS[fonts['texte']][1]}; }}\n"
    if "titres" in fonts:
        css += f"h1, h2, .job {{ font-family: {FONTS[fonts['titres']][1]}; }}\n"
    return css


def header_mm(look: Mapping[str, Any]) -> float:
    """The height of the header band of the graphic page (50 mm; 44 mm without a banner) with the chosen change."""
    return (
        (44 if look["banniere"]["type"] == "aucune" else 50)
        + HEADER_MM[look["entete"]["hauteur"]]
        + look["densite"]["entete"]
    )


PLAIN_LISTS = ":not(.languages):not(.tags):not(.plain):not(.chips)"  # the bulleted lists of missions and details
TEXT_GAPS = {"visuel": (0.7, 0.65, (1.0, 0.0)), "ats": (0.4, 0.5, (0.65, 1.0))}  # paragraph, bullet, list (top, bottom)
ITEM_SETTING = {".entry": "experiences", ".main-role": "experiences", ".project": "projets", ".skill": "competences"}


def _spacing_css(look: Mapping[str, Any], layout: str) -> str:
    """Line height and the gaps between sections and items (both formats): the level of « Espacement » times the
    density's settings; nothing at all when both are at their base."""
    front, space, dens = _front(layout), look["espacement"], look["densite"]
    css = ""
    base_line, lines = LINE[layout]
    if space["interligne"] in lines or dens["interligne"] != 100:
        css += f"{front} {{ line-height: {round(lines.get(space['interligne'], base_line) * dens['interligne'] / 100, 3):g}; }}\n"
    if layout == "visuel" and dens["interligne"] > 100:  # the header is a band of fixed height: it keeps its lines
        css += f"{front} header {{ line-height: {lines.get(space['interligne'], base_line):g}; }}\n"
    section_gap, gaps = GAPS[layout]
    factor = round(FACTOR.get(space["rubriques"], 1) * dens["rubriques"] / 100, 4)
    if factor != 1:
        css += f"{front} section:not(.projects) {{ margin-bottom: {section_gap * factor:.2f}mm; }}\n"
    gaps = dict(gaps)
    if layout == "ats" and dens["projets"] != 100:
        gaps[".project"] = gaps[".entry"]  # the ATS sheet gives projects the gap of any entry: now they have their own
    level = FACTOR.get(space["elements"], 1)
    factors = {sel: round(level * dens[ITEM_SETTING[sel]] / 100 if sel in ITEM_SETTING else level, 4) for sel in gaps}
    if any(f != 1 for f in factors.values()):
        css += "".join(f"{front} {sel} {{ margin-bottom: {gap * factors[sel]:.2f}mm; }}\n" for sel, gap in gaps.items())
    paragraph, bullet, (top, bottom) = TEXT_GAPS[layout]
    for setting, rule in (
        ("paragraphes", f"section p {{ margin-bottom: {paragraph * dens['paragraphes'] / 100:.2f}mm; }}"),
        ("missions", f"section ul{PLAIN_LISTS} li {{ margin-bottom: {bullet * dens['missions'] / 100:.2f}mm; }}"),
        (
            "listes",
            f"section ul{PLAIN_LISTS} {{ margin-top: {top * dens['listes'] / 100:.2f}mm; "
            f"margin-bottom: {bottom * dens['listes'] / 100:.2f}mm; }}",
        ),
    ):
        if dens[setting] != 100:
            css += f"{front} {rule}\n"
    for key, selector in (("nom", "h1"), ("poste", ".job"), ("titres", "h2")):
        if layout == "ats" and dens[key] != 100:  # the graphic format's own sizes are written with its titles
            css += f"{front} {selector} {{ zoom: {dens[key] / 100:g}; }}\n"
    return css


def _breaks_css(look: Mapping[str, Any], layout: str) -> str:
    """A page break before each section the CV asked one for (only for a CV that may have several pages)."""
    return "".join(
        f'{_front(layout)} section[data-section="{section}"] {{ break-before: page; }}\n'
        for section in look["pagination"]["sauts"]
    )


def _vertical_css(look: Mapping[str, Any]) -> str:
    """The graphic sheet's top and bottom margins inside the columns (the density's setting; ATS: the `@page` margin)."""
    down = look["densite"]["marge_v"]
    if not down:
        return ""
    return f"body.visuel main, body.visuel aside {{ padding-top: {max(0, 4 + down):g}mm; padding-bottom: {max(0, 3 + down):g}mm; }}\n"


def _decor_css(look: Mapping[str, Any]) -> str:
    """Titles, rules, bullets, skills and the side column of the graphic page (what differs from the style's own)."""
    front, sizes, decor = "body.visuel", look["tailles"], look["decor"]
    css = ""
    for key, setting, selector in (("nom", "nom", "h1"), ("poste", "poste", ".job"), ("rubriques", "titres", "h2")):
        zoom = round(ZOOM.get(sizes[key], 1) * look["densite"][setting] / 100, 4)
        if zoom != 1:
            css += f"{front} {selector} {{ zoom: {zoom:g}; }}\n"
    if decor["separateurs"] in RULES:
        css += f"{front}:not(.tpl-pro) h2 {{ {RULES[decor['separateurs']]} }}\n"
    if decor["puces"] in BULLETS:
        css += f"{front} ul:not(.languages):not(.tags):not(.plain):not(.chips) {{ list-style-type: {BULLETS[decor['puces']]}; }}\n"
    if decor["competences"] == "pastilles":
        css += (
            f"{front} .skill .chips {{ display: flex; flex-wrap: wrap; gap: .9mm 1.2mm; list-style: none; padding: 0; margin: .6mm 0 0; }}\n"
            f"{front} .skill .chips li {{ margin: 0; padding: .3mm 1.6mm; border: .25mm solid var(--border); border-radius: 2mm; "
            "background: var(--paper); font-size: .94em; line-height: 1.2; }\n"
            f"{front} .skill .chips li::marker {{ content: ''; }}\n"
        )
    elif decor["competences"] == "liste":
        css += f"{front} .skill ul {{ margin: .3mm 0 0; }}\n{front} .skill li {{ margin-bottom: .3mm; }}\n"
    if decor["fond_colonne"] != "modele":
        css += (
            f"{front} aside {{ background: {'var(--ice)' if decor['fond_colonne'] == 'teinte' else 'transparent'}; }}\n"
        )
    return css


def _layout_css(look: Mapping[str, Any]) -> str:
    """Columns, header and photo of the two-column graphic page: the width, the side of the column, the header."""
    front, place, header = "body.visuel", look["disposition"], look["entete"]
    delta = _side_delta(look)
    left = place["colonne"] == "gauche"
    css = ""
    if look["colonnes"] != 1:
        main_mm, aside_mm = GRID[place["largeur"]]
        custom = look["densite"]["col_principale"]
        if custom:
            main_mm, aside_mm = custom, 210 - custom
        if place["largeur"] != "normale" or left or custom:
            css += f"{front} .columns {{ grid-template-columns: {f'{aside_mm}mm {main_mm}mm' if left else f'{main_mm}mm {aside_mm}mm'}; }}\n"
        border = BORDER.get(look["decor"]["bordure_colonne"], ASIDE_BORDER[look["style"]])
        if left:
            outer, inner = 12 + delta, 6 + look["densite"]["col_gap"]  # the page edge side keeps the outer margin
            css += (
                f"{front} aside {{ order: -1; padding: 4mm {inner}mm 3mm {outer}mm; border-left: 0; border-right: {border}; }}\n"
                f"{front} main {{ padding: 4mm {outer}mm 3mm {inner}mm; }}\n"
            )
        elif look["decor"]["bordure_colonne"] != "modele":
            css += f"{front} aside {{ border-left: {border}; }}\n"
        if look["densite"]["col_gap"] and not left:
            gutter = f"{6 + look['densite']['col_gap']:g}mm"
            css += f"{front} main {{ padding-right: {gutter}; }}\n{front} aside {{ padding-left: {gutter}; }}\n"
        if left and look["decor"]["bordure_colonne"] == "aucune":
            css += f"{front} aside {{ border-right: 0; }}\n"
    if header["hauteur"] != "normale" or look["densite"]["entete"]:
        height = header_mm(look)
        css += f"{front} header {{ height: {height:g}mm; }}\n{front} .columns {{ height: {288 - height:g}mm; }}\n"
    if header["alignement"] in ("centre", "droite"):
        align, flow = ("center", "center") if header["alignement"] == "centre" else ("right", "flex-end")
        css += f"{front} header {{ text-align: {align}; }}\n{front} nav {{ justify-content: {flow}; }}\n"
    return css


def plan(
    block: Mapping[str, Any] | None,
    layout: str,
    *,
    photo: bool = False,
    image_uri: Callable[[str], str] | None = None,
    multipage: bool = False,
    kicker: bool = False,
) -> Plan:
    """What the appearance `block` of a CV changes in a page of `layout` ("visuel" or "ats"); `photo` says that the
    picture of the profile is printed (the template then writes the ``<img class="photo">``); `multipage`: the CV may
    have several pages (the page breaks it asked for count); `kicker`: the CV has a surtitre to print (graphic format
    only). Pure but for `image_uri`."""
    block = normalise(block or {})
    result = Plan()
    if not block and layout != "visuel":
        return result
    look = effective(block, None if layout == "visuel" else "ats")
    classes: list[str] = []
    css = _font_css(look) + _margin_css(look, layout) + _spacing_css(look, "visuel" if layout == "visuel" else "ats")
    scale = look["echelle"].get("graphique" if layout == "visuel" else "ats")
    result.text_scale = float(scale) if scale is not None else None
    result.text_factor = look["densite"]["texte"] / 100
    if layout == "visuel":
        if look["style"] != DEFAULT_STYLE:
            classes.append({"sobre": "tpl-sobre", "professionnel": "tpl-pro"}[look["style"]])
        if look["colonnes"] != DEFAULT_COLUMNS:
            classes.append("cols-1")
            result.single_column = True
        result.models_css = bool(classes)
        colours = "".join(f"{COLORS[key][0]}: {value}; " for key, value in look["couleurs"].items())
        if colours:
            css += f"body.visuel {{ {colours}}}\n"
        css += _banner_css(look["banniere"], image_uri)
        css += _decor_css(look) + _layout_css(look) + _vertical_css(look)
        if kicker:
            css += _kicker_css(look)
        result.skills_style = look["decor"]["competences"]
        result.aside = tuple(look["disposition"]["colonne_droite"])
        if photo:
            classes.append("has-photo")
            css += _photo_css(look)
        result.warnings = warnings(block)
    if multipage:
        css += _breaks_css(look, layout)
    result.body_classes = "".join(f" {name}" for name in classes)
    result.css = css
    return result
