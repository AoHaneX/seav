"""The data model of the workspace (format 3): common data, one library per language, one file per CV (pure, no Qt).

Layout under the workspace root::

    profil.yaml              the COMMON data (name, contacts, photo, shared links) and the registry of the libraries
    bibliotheques/<code>.yaml  everything written in one language (experiences, formations, skills, projects...)
    cvs/<cv_id>.yaml         one file per CV; it has a `langue` and *selects* items of that library by id

Every file starts with ``format_version: 3``. A file written by a newer format is refused (nothing is written), an older
one is converted by `migration.py` before the model is ever read. Items of a library have stable ids (unique inside
the library); a CV only holds ids, so editing an item in the library changes every CV of that language that shows it.
A missing id in a selection means "hidden". See docs/decisions/0004-modele-v2.md and 0013-modele-multilingue.md.

Two shapes live side by side. The **workspace** (`Workspace`: common, libraries, cvs) is what is stored. The **composed
profile** (`compose(common, library)`) is the V2-shaped dict that the editors, the checks, the import and the preview
still use: a TRANSITIONAL compatibility facade until the library switcher (E3), documented in ADR 0013. `load_model`,
`save_model`, `resolve_composed`, `check` and `validate` work on that shape for ONE library (the default one).

Typical use::

    ws = model.load_workspace(root)                       # validated; raises ModelError (French message)
    context = model.resolve(ws.common, ws.libraries["fr"], ws.cvs["web"], "ats")  # exactly what the templates need
    model.save_workspace(root, ws)                        # validates, adds missing ids, writes atomically
"""

from __future__ import annotations

import copy
import os
import re
import secrets
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml

from . import appearance_model, content_languages, images

FORMAT_VERSION = 3
PROFILE_FILE = "profil.yaml"
CVS_DIR = "cvs"
LIBRARIES_DIR = "bibliotheques"

BASE_SECTION_IDS = ("profil", "competences", "experiences", "projets", "formation", "langues")
# Sections of E3: they list items of the profile (see `OPTIONAL_REFERENCES`) and are in no CV's default sections.
EXTRA_SECTION_IDS = ("certifications", "centres_interet", "competences_transversales", "complements")
SECTION_IDS = (*BASE_SECTION_IDS, *EXTRA_SECTION_IDS)
DEFAULT_GRAPHIC_SECTIONS = ("profil", "experiences", "projets", "competences", "formation", "langues")
DEFAULT_ATS_SECTIONS = ("profil", "competences", "experiences", "projets", "formation", "langues")
SECTION_LABELS = {
    "profil": "Profil",
    "competences": "Compétences",
    "experiences": "Expériences professionnelles",
    "projets": "Projets",
    "formation": "Formation",
    "langues": "Langues",
    "certifications": "Certifications",
    "centres_interet": "Centres d’intérêt",
    "competences_transversales": "Compétences transversales",
    "complements": "Informations complémentaires",
}
# The standard section titles of the other content languages (`content_languages`): a CV prints the ones of its own
# language unless it sets a title itself. A language that is not here prints the French ones. The graphic CV calls
# its skills "techniques" (`TECHNICAL_SKILLS`); the ATS and the checks use the plain title.
DEFAULT_TITLES: dict[str, dict[str, str]] = {
    "en": {
        "profil": "Profile",
        "competences": "Skills",
        "experiences": "Professional experience",
        "projets": "Projects",
        "formation": "Education",
        "langues": "Languages",
        "certifications": "Certifications",
        "centres_interet": "Interests",
        "competences_transversales": "Soft skills",
        "complements": "Additional information",
    },
    "de": {
        "profil": "Profil",
        "competences": "Kompetenzen",
        "experiences": "Berufserfahrung",
        "projets": "Projekte",
        "formation": "Ausbildung",
        "langues": "Sprachen",
        "certifications": "Zertifizierungen",
        "centres_interet": "Interessen",
        "competences_transversales": "Überfachliche Kompetenzen",
        "complements": "Weitere Angaben",
    },
    "es": {
        "profil": "Perfil",
        "competences": "Competencias",
        "experiences": "Experiencia profesional",
        "projets": "Proyectos",
        "formation": "Formación",
        "langues": "Idiomas",
        "certifications": "Certificaciones",
        "centres_interet": "Intereses",
        "competences_transversales": "Competencias transversales",
        "complements": "Información adicional",
    },
    "it": {
        "profil": "Profilo",
        "competences": "Competenze",
        "experiences": "Esperienza professionale",
        "projets": "Progetti",
        "formation": "Formazione",
        "langues": "Lingue",
        "certifications": "Certificazioni",
        "centres_interet": "Interessi",
        "competences_transversales": "Competenze trasversali",
        "complements": "Informazioni aggiuntive",
    },
}
TECHNICAL_SKILLS = {
    "fr": "Compétences techniques",
    "en": "Technical skills",
    "de": "Technische Kompetenzen",
    "es": "Competencias técnicas",
    "it": "Competenze tecniche",
}
# Suggested levels of a language (the field stays free text): CEFR, then the words people use.
LANGUAGE_LEVELS = (
    "A1",
    "A2",
    "B1",
    "B2",
    "C1",
    "C2",
    "langue maternelle",
    "bilingue",
    "courant",
    "avancé",
    "intermédiaire",
    "débutant",
    "notions",
)
FORMATS = ("graphique", "ats")  # the keys of a CV's `formats`; the engine calls the first one "visuel"
LAYOUT_ALIASES = {"visuel": "graphique", "graphique": "graphique", "ats": "ats"}
CV_TEMPLATES = ("visuel.html", "ats.html")
DISPLAYS = ("missions", "description")  # how an experience is printed (see `resolve`)
MAX_PAGES_LIMIT = 5
CV_ID_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
CV_ID_MAX_LENGTH = 64
WINDOWS_DEVICE_NAMES = frozenset(
    {"con", "prn", "aux", "nul", *(f"{kind}{n}" for kind in ("com", "lpt") for n in range(10))}
)

# Id prefix of each kind of item. New ids are "<prefix>-<8 hex>"; the migration makes "<prefix>-<n>".
ID_PREFIXES = {
    "lien": "lie",
    "langue": "lan",
    "formation": "for",
    "experience": "exp",
    "recommandation": "rec",
    "mission": "mis",
    "competence": "com",
    "projet": "pro",
    "certification": "cer",
    "interet": "cen",
    "transversale": "tra",
    "complement": "cpl",
    "element": "ele",  # a skill chip
    "sous": "sou",  # an item of a sub-list (see SUBLISTS)
}
# Profile lists whose items carry an `id` field, and the kind of those ids.
LIST_KINDS = {
    "liens": "lien",
    "langues": "langue",
    "formations": "formation",
    "experiences": "experience",
    "recommandations": "recommandation",
    "certifications": "certification",
    "centres_interet": "interet",
    "competences_transversales": "transversale",
    "complements": "complement",
}

# Key order and defaults of each shape; the default's type is the expected type. Unknown keys are kept after these.
LINK_SPEC: dict[str, Any] = {"id": "", "label": "", "url": "", "masquer_ats": False, "masquer_graphique": False}
LANGUAGE_SPEC: dict[str, Any] = {"id": "", "nom": "", "niveau": ""}
EDUCATION_SPEC: dict[str, Any] = {"id": "", "titre": "", "organisme": "", "periode": "", "detail": ""}
EXPERIENCE_SPEC: dict[str, Any] = {
    "id": "",
    "poste": "",
    "entreprise": "",
    "contrat": "",
    "periode": "",
    "affichage": "missions",
    "description": "",
    "missions": {},
}
RECOMMENDATION_SPEC: dict[str, Any] = {"id": "", "citation": "", "auteur": ""}
CHIP_SPEC: dict[str, Any] = {"id": "", "texte": ""}  # one chip of a skill group; ids are unique in the whole profile
SKILL_GROUP_SPEC: dict[str, Any] = {"titre": "", "elements": []}
CERTIFICATION_SPEC: dict[str, Any] = {"id": "", "titre": "", "organisme": "", "date": "", "url": ""}
INTEREST_SPEC: dict[str, Any] = {"id": "", "texte": ""}
TRANSVERSAL_SPEC: dict[str, Any] = {"id": "", "texte": ""}
COMPLEMENT_SPEC: dict[str, Any] = {"id": "", "titre": "", "texte": ""}
PROJECT_SPEC: dict[str, Any] = {
    "nom": "",
    "type": "",
    "description": "",
    "stack": "",
    "url": "",
    "masquer_ats": False,
    "masquer_graphique": False,
}
# The items an item owns that a CV chooses one by one, besides the missions of an experience and the chips of a skill
# group: profile list -> {field: label of the list}. They are written in the file only when they have items (a file
# without them is a valid file and an older SeaV carries them through untouched: no format bump).
SUBLISTS: dict[str, dict[str, str]] = {
    "experiences": {"realisations": "Réalisations", "resultats": "Résultats", "technologies": "Technologies"},
    "formations": {
        "acquis": "Acquis",
        "competences": "Compétences développées",
        "travaux": "Projets et travaux",
        "technologies": "Technologies et outils",
    },
    "projets": {
        "realisations": "Réalisations et fonctionnalités",
        "responsabilites": "Responsabilités",
        "resultats": "Résultats",
        "technologies": "Technologies",
        "liens": "Liens",
    },
    "certifications": {"competences": "Compétences associées"},
}
SUB_SPEC: dict[str, Any] = {"id": "", "texte": ""}  # one item of a sub-list; ids are unique in the whole profile
SUB_LINK_SPEC: dict[str, Any] = {"id": "", "texte": "", "url": ""}  # a link of a project: its label and its address
SUBLIST_SELECTIONS = {  # profile list -> the CV selection {parent id: [sub-item ids]} that chooses its sub-items
    "experiences": "sous_experiences",
    "formations": "sous_formations",
    "projets": "sous_projets",
    "certifications": "sous_certifications",
}
DICT_SELECTIONS = ("pastilles", *SUBLIST_SELECTIONS.values())  # selections that are {parent id: [ids]}, not a list
PROFILE_SPEC: dict[str, Any] = {
    "format_version": FORMAT_VERSION,
    "nom": "",
    "localisation": "",
    "email": "",
    "telephone": "",
    "disponibilite": "",
    "github": "",
    "liens": [],
    "langues": [],
    "formations": [],
    "experiences": [],
    "competences": {},
    "projets": {},
    "certifications": [],
    "centres_interet": [],
    "competences_transversales": [],
    "complements": [],
    "recommandations": [],
    "methode": "",
    "a_confirmer": [],
}
# V3 ownership of the keys of the composed (V2-shaped) profile: common data in profil.yaml, the rest in a library.
COMMON_PROFILE_KEYS = ("nom", "email", "telephone", "github", "photo", "liens")
LIBRARY_PROFILE_KEYS = tuple(key for key in PROFILE_SPEC if key != "format_version" and key not in COMMON_PROFILE_KEYS)
COMMON_ONLY_KEYS = ("bibliotheques", "interface_langue")  # in profil.yaml only, never in the composed profile
LIBRARY_ONLY_KEYS = ("code",)  # in a library file only
REGISTRY_SPEC: dict[str, Any] = {"code": "", "libelle": "", "defaut": False, "archivee": False}
COMMON_SPEC: dict[str, Any] = {
    "format_version": FORMAT_VERSION,
    "nom": "",
    "email": "",
    "telephone": "",
    "github": "",
    "liens": [],
    "bibliotheques": [],
    "interface_langue": content_languages.DEFAULT_CODE,
}  # `photo` (optional) and unknown keys follow
LIBRARY_SPEC: dict[str, Any] = {
    "format_version": FORMAT_VERSION,
    "code": "",
    **{key: PROFILE_SPEC[key] for key in LIBRARY_PROFILE_KEYS},
}
CV_SPEC: dict[str, Any] = {
    "format_version": FORMAT_VERSION,
    "id": "",
    "nom": "",
    "langue": "",
    "ordre": 0,
    "titre": "",
    "accroche": "",
    "template": "visuel.html",
    "max_pages": 1,
    "experiences": [],
    "competences": [],
    "projets": [],
    "formations": [],
    "langues": [],
    "formats": {},
}
ITEM_SPECS: dict[str, dict[str, Any]] = {
    "liens": LINK_SPEC,
    "langues": LANGUAGE_SPEC,
    "formations": EDUCATION_SPEC,
    "experiences": EXPERIENCE_SPEC,
    "recommandations": RECOMMENDATION_SPEC,
    "certifications": CERTIFICATION_SPEC,
    "centres_interet": INTEREST_SPEC,
    "competences_transversales": TRANSVERSAL_SPEC,
    "complements": COMPLEMENT_SPEC,
}
CV_REFERENCES = {  # CV selection key -> (profile list or dict, what the French message calls an item)
    "competences": ("competences", "le groupe de compétences"),
    "projets": ("projets", "le projet"),
    "formations": ("formations", "la formation"),
    "langues": ("langues", "la langue"),
}
# Selections a CV file may leave out: an absent key means "every item of the profile, in profile order".
OPTIONAL_REFERENCES = {
    "certifications": "la certification",
    "centres_interet": "le centre d’intérêt",
    "competences_transversales": "la compétence transversale",
    "complements": "l’information complémentaire",
}
# E4: the selections a format may override with its own list under `formats.<format>.<key>` (absent = the CV's
# shared list). `pastilles` is a dict {skill group id: [chip ids]}: a group left out of it shows all of its chips.
# `liens` (the links of the header, in the COMMON document) is optional too: absent = every link, new ones included.
FORMAT_SELECTIONS = (
    "experiences",
    "competences",
    "pastilles",
    "projets",
    "formations",
    "langues",
    *OPTIONAL_REFERENCES,
    "liens",
    *SUBLIST_SELECTIONS.values(),  # {parent id: [sub-item ids]}: a parent left out of it shows none of its sub-items
)
# What a section of the CV prints, as the selection keys that choose it (one switch per section in the editor).
SECTION_SELECTIONS = {
    "experiences": ("experiences", "sous_experiences"),
    "competences": ("competences", "pastilles"),
    "projets": ("projets", "sous_projets"),
    "formation": ("formations", "sous_formations"),
    "langues": ("langues",),
    **{section: (section,) for section in OPTIONAL_REFERENCES},
    "liens": ("liens",),  # not a printed section: the editor's switch of the links card
}
SECTION_SELECTIONS["certifications"] = ("certifications", "sous_certifications")
EXTRA_CV_KEYS = (
    *OPTIONAL_REFERENCES,
    "liens",
    "pastilles",
    *SUBLIST_SELECTIONS.values(),
)  # keys of a CV file that CV_SPEC does not have, in file order
# Optional dicts of a CV file: local overrides, local items, section titles (E4, `titres_rubriques`), labels. They are
# validated as dicts and carried through every operation; only `titres_rubriques` is read so far (see `section_title`).
RESERVED_CV_KEYS = ("surcharges", "elements_locaux", "titres_rubriques", "libelles")
# What the library of CVs knows about a CV, all optional: its kind (absent = a reference CV, kept and reused; "unique" =
# made for one application), whether an assistant made it (absent = not known to be, never guessed) and when it was
# made (an ISO date; absent for the CVs of before). They are independent of each other. No format bump: a file without
# them is a valid file, and an older SeaV carries them through untouched (unknown keys are kept).
CV_TYPES = ("reference", "unique")
CV_PROVENANCES = ("assistant",)
CV_META_KEYS = ("type", "provenance", "cree", "surtitre")
SURTITRE_MAX = 80  # the small line above the name of the graphic header (its look belongs to the appearance)
TITLE_MAX_LENGTH = 60  # a custom section title (`titres_rubriques`), in characters


def custom_titles(cv: Mapping[str, Any]) -> dict[str, str]:
    """The section titles a CV sets itself ({section id: text}, trimmed); blank ones and unknown sections are ignored."""
    titles = cv.get("titres_rubriques")
    if not isinstance(titles, Mapping):
        return {}
    return {
        section: " ".join(text.split())
        for section, text in titles.items()
        if section in SECTION_IDS and isinstance(text, str) and text.strip()
    }


def default_title(section: str, language: str = "fr", layout: str = "ats") -> str:
    """The standard title of a section in a language (French for one without a table); `layout` "visuel" gives the
    graphic CV's "technical skills"."""
    if section == "competences" and layout in ("visuel", "graphique"):
        return TECHNICAL_SKILLS.get(language, TECHNICAL_SKILLS["fr"])
    return DEFAULT_TITLES.get(language, SECTION_LABELS)[section]


def section_title(cv: Mapping[str, Any], section: str) -> str:
    """The title a CV prints for a section: its own (`titres_rubriques`) or the standard one of its language."""
    return custom_titles(cv).get(section) or default_title(section, str(cv.get("langue") or "fr"))


def heading_titles(cv: Mapping[str, Any]) -> dict[str, str]:
    """{section id: title} of every section as the CV prints it: what the PDF checks look for."""
    return {section: section_title(cv, section) for section in SECTION_IDS}


def title_problem(text: Any) -> str | None:
    """Why `text` cannot be a section title (French), or None. A title is plain text: it is always escaped when printed."""
    if not isinstance(text, str):
        return "le titre n’est pas un texte."
    if len(" ".join(text.split())) > TITLE_MAX_LENGTH:
        return f"le titre est trop long ({TITLE_MAX_LENGTH} caractères au plus)."
    if any(unicodedata.category(character).startswith("C") and character not in "\t\n" for character in text):
        return "le titre contient un caractère que l’on ne peut pas imprimer."
    return None


URL_SCHEMES = ("https://", "http://")


def valid_cv_id(cv_id: Any) -> bool:
    """A CV id is a file name: lowercase slug, at most 64 characters, never a Windows device name (con, nul...)."""
    return (
        isinstance(cv_id, str)
        and len(cv_id) <= CV_ID_MAX_LENGTH
        and bool(CV_ID_PATTERN.fullmatch(cv_id))
        and cv_id not in WINDOWS_DEVICE_NAMES
    )


CV_ID_RULE = "lettres minuscules, chiffres et tirets, 64 caractères au plus, ni nom réservé de Windows comme con ou nul"


def valid_library_code(code: Any) -> bool:
    """A library code is a file name AND a language tag: the safety rules of a CV id plus a BCP 47 shape (fr, en, pt-br)."""
    return valid_cv_id(code) and content_languages.well_formed(code)


LIBRARY_CODE_RULE = (
    "un code de langue en minuscules comme fr, en ou pt-br, sans nom réservé de Windows comme con ou nul"
)
REF_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")  # a translation key: never derived from a text


class ModelError(ValueError):
    """A workspace file is unreadable or inconsistent; the message is French and names the file."""


class FormatVersionError(ModelError):
    """A file was written by a newer format than this application understands."""


class OldFormatError(ModelError):
    """A file is in an older format: `migration.py` converts it, the model never reads it as it is."""

    def __init__(self, message: str, version: int) -> None:
        super().__init__(message)
        self.version = version


# ---------------------------------------------------------------------------------------------- ids


def new_id(kind: str, existing: Iterable[str] = ()) -> str:
    """A fresh id ``<prefix>-<8 hex>`` of this kind, never equal to one of `existing`.

    Pass every id of the kind that is or was in use (the caller may add the ids it just deleted). The random part
    makes a clash with a deleted id practically impossible (2**-32) and never with a migration id ("exp-1").
    """
    if kind not in ID_PREFIXES:
        raise ValueError(f"Genre d’identifiant inconnu : {kind}")
    taken = {str(item) for item in existing}
    while True:
        candidate = f"{ID_PREFIXES[kind]}-{secrets.token_hex(4)}"
        if candidate not in taken:
            return candidate


def _chips(profile: Mapping[str, Any]) -> list[dict]:
    """Every chip (skill element) of the profile, group after group."""
    groups = profile.get("competences")
    return [
        chip
        for group in (groups.values() if isinstance(groups, dict) else ())
        if isinstance(group, dict) and isinstance(group.get("elements"), list)
        for chip in group["elements"]
        if isinstance(chip, dict)
    ]


def sublist_spec(key: str, field: str) -> dict[str, Any]:
    """The shape of one item of the sub-list `field` of the profile list `key`."""
    return SUB_LINK_SPEC if (key, field) == ("projets", "liens") else SUB_SPEC


def _holders(profile: Mapping[str, Any], key: str) -> list[dict]:
    """The dicts that own sub-lists in the profile list or dict `key` (experiences, formations, projets...)."""
    entries = profile.get(key)
    found = entries.values() if isinstance(entries, dict) else entries if isinstance(entries, list) else ()
    return [holder for holder in found if isinstance(holder, dict)]


def parent_items(profile: Mapping[str, Any], key: str) -> list[tuple[str, dict]]:
    """[(id, dict)] of the items of `key` that own sub-lists: the items of a list, the entries of a dict."""
    entries = profile.get(key)
    if isinstance(entries, dict):
        return [(str(identifier), holder) for identifier, holder in entries.items() if isinstance(holder, dict)]
    return [(str(holder["id"]), holder) for holder in _holders(profile, key) if holder.get("id")]


def sub_items(holder: Mapping[str, Any], key: str) -> list[tuple[str, dict]]:
    """[(field, item)] of every sub-item of one parent of the list `key`, list after list in SUBLISTS order."""
    return [
        (field, item)
        for field in SUBLISTS[key]
        if isinstance(listed := holder.get(field), list)
        for item in listed
        if isinstance(item, dict)
    ]


def _give_missing_ids(items: Iterable[Any], kind: str) -> None:
    items = [item for item in items if isinstance(item, dict)]
    taken = {str(item["id"]) for item in items if item.get("id")}
    for item in items:
        if not item.get("id"):
            identifier = new_id(kind, taken)
            taken.add(identifier)
            rest = {name: value for name, value in item.items() if name != "id"}
            item.clear()
            item.update({"id": identifier, **rest})


def ensure_ids(profile: dict) -> dict:
    """Give a random id to every list item and chip of the profile that lacks one (in place); ids never change."""
    for key, kind in LIST_KINDS.items():
        if isinstance(profile.get(key), list):
            _give_missing_ids(profile[key], kind)
    _give_missing_ids(_chips(profile), "element")
    _give_missing_ids(
        [item for key in SUBLISTS for holder in _holders(profile, key) for _, item in sub_items(holder, key)], "sous"
    )
    return profile


def used_ids(profile: Mapping[str, Any]) -> dict[str, set[str]]:
    """Every id in use in a profile, by kind (the keys of `ID_PREFIXES`): the `existing` of `new_id`.

    Missions are listed from every experience (a new mission id is then unique profile-wide), skill groups are the
    keys of `competences` ("competence"), projects the keys of `projets` ("projet") and chips the ids of the
    elements ("element"). An editor adds the ids it deleted since the last save before asking for a new one.
    """
    found: dict[str, set[str]] = {kind: set() for kind in ID_PREFIXES}
    for key, kind in LIST_KINDS.items():
        items = profile.get(key)
        if isinstance(items, list):
            found[kind] |= {str(item["id"]) for item in items if isinstance(item, Mapping) and item.get("id")}
    for experience in profile.get("experiences") or ():
        if isinstance(experience, Mapping) and isinstance(experience.get("missions"), Mapping):
            found["mission"] |= {str(mission) for mission in experience["missions"]}
    for key, kind in (("competences", "competence"), ("projets", "projet")):
        if isinstance(profile.get(key), Mapping):
            found[kind] |= {str(identifier) for identifier in profile[key]}
    found["element"] |= {str(chip["id"]) for chip in _chips(profile) if chip.get("id")}
    for key in SUBLISTS:
        for holder in _holders(profile, key):
            found["sous"] |= {str(item["id"]) for _, item in sub_items(holder, key) if item.get("id")}
    return found


def blank_item(key: str, identifier: str) -> dict:
    """A new empty item of the profile list `key` (default values of its shape) with the given id."""
    return {**copy.deepcopy(ITEM_SPECS[key]), "id": identifier}


def url_problem(url: Any) -> str | None:
    """None when `url` is empty or an http(s) address; otherwise the French reason (the one rule for printed links)."""
    if isinstance(url, str) and (not url.strip() or url.strip().casefold().startswith(URL_SCHEMES)):
        return None
    return "l’adresse doit commencer par https:// ou http://."


_ODD_CHARACTERS = re.compile(r"[\x00-\x20\x7f]")  # browsers ignore them inside an address ("java\tscript:")
_SCHEME = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*):")


def address_problem(url: Any) -> str | None:
    """None unless `url` starts with a scheme other than http(s) (javascript:, data:, file:, C:\\...).

    The softer rule of the addresses that existed before the V2 format (links, GitHub, projects): an address with no
    scheme at all stays accepted, so that no existing workspace becomes unreadable. `url_problem` is the strict one.
    """
    match = _SCHEME.match(_ODD_CHARACTERS.sub("", url)) if isinstance(url, str) else None
    if match and match.group(1).casefold() not in ("http", "https"):
        return (
            "l’adresse ne peut pas commencer par « " + match.group(1) + " : » (seules les adresses web sont permises)."
        )
    return None


def printable_address(url: str) -> str:
    """The address as the templates print it: unchanged, or empty when it is not a web address (see above)."""
    return "" if address_problem(url) else url


# ------------------------------------------------------------------------------------- normalisation


def _coerce(value: Any, default: Any) -> Any:
    """`value` in the type of `default` when that is unambiguous; anything odd is left for the validation to report."""
    if isinstance(default, bool):
        return value if isinstance(value, (dict, list)) else bool(value)
    if isinstance(default, int):
        try:
            return int(str(value).strip())
        except ValueError:
            return value
    if isinstance(default, str):
        if value is None:
            return ""
        return str(value) if isinstance(value, (int, float, date)) else value  # a bare YAML date prints as in v1
    if value is None:
        return copy.deepcopy(default)
    return copy.deepcopy(value)


def _shape(item: Any, spec: Mapping[str, Any]) -> Any:
    """A new dict with the keys of `spec` first (defaults filled, values coerced), then the unknown keys unchanged."""
    if not isinstance(item, Mapping):
        return item
    shaped = {
        key: _coerce(item[key], default) if key in item else copy.deepcopy(default) for key, default in spec.items()
    }
    shaped.update({key: copy.deepcopy(value) for key, value in item.items() if key not in spec})
    return shaped


def _id_list(value: Any) -> Any:
    return [item if isinstance(item, str) else str(item) for item in value] if isinstance(value, list) else value


def _normalise_photo(result: dict) -> None:
    if "photo" in result:  # E5: the id of the picture of the profile; absent = no photo (a bare `photo:` too)
        if result["photo"] is None or result["photo"] == "":
            del result["photo"]
        elif isinstance(result["photo"], str):
            result["photo"] = result["photo"].strip()


def _normalise_content(result: dict) -> None:
    """The shapes of the lists and dicts that a document has (the common one has only `liens`), in place."""
    for key, spec in ITEM_SPECS.items():
        if isinstance(result.get(key), list):
            result[key] = [_shape(item, spec) for item in result[key]]
    experiences = result.get("experiences")
    for item in experiences if isinstance(experiences, list) else ():
        if isinstance(item, dict) and isinstance(item["missions"], dict):
            item["missions"] = {str(mission): _coerce(text, "") for mission, text in item["missions"].items()}
    if isinstance(result.get("competences"), dict):
        groups = {str(key): _shape(group, SKILL_GROUP_SPEC) for key, group in result["competences"].items()}
        for group in groups.values():
            if isinstance(group, dict):
                elements = group["elements"]
                if isinstance(elements, str):  # a hand-edited block of lines
                    elements = [line.strip() for line in elements.splitlines() if line.strip()]
                if isinstance(elements, list):  # a bare text is a chip without id yet (`ensure_ids` gives it one)
                    elements = [
                        _shape(item, CHIP_SPEC)
                        if isinstance(item, Mapping)
                        else {"id": "", "texte": item if isinstance(item, str) else str(item)}
                        for item in elements
                        if item is not None
                    ]
                group["elements"] = elements
        result["competences"] = groups
    if isinstance(result.get("projets"), dict):
        result["projets"] = {str(key): _shape(project, PROJECT_SPEC) for key, project in result["projets"].items()}
    for key, fields in SUBLISTS.items():
        for holder in _holders(result, key):
            for field in fields:
                _normalise_sublist(holder, field, sublist_spec(key, field))


def _normalise_sublist(holder: dict, field: str, spec: Mapping[str, Any]) -> None:
    """One sub-list in canonical shape; an empty one is not written (the file stays as it was without sub-lists)."""
    value = holder.get(field)
    if isinstance(value, str):  # a hand-edited block of lines
        value = [line.strip() for line in value.splitlines() if line.strip()]
    if not isinstance(value, list):
        if field in holder and not value:  # a bare `field:` is no list
            del holder[field]
        return
    items = [
        _shape(item, spec)
        if isinstance(item, Mapping)
        else {**spec, "texte": item if isinstance(item, str) else str(item)}
        for item in value
        if item is not None
    ]
    if items:
        holder[field] = items
    else:
        del holder[field]


def normalise_profile(profile: Mapping[str, Any]) -> dict:
    """A new COMPOSED profile in canonical shape: defaults filled, texts/bools coerced, key order fixed, unknown kept."""
    result = _shape(profile, PROFILE_SPEC)
    result["format_version"] = FORMAT_VERSION
    _normalise_photo(result)
    _normalise_content(result)
    return result


def normalise_common(common: Mapping[str, Any]) -> dict:
    """A new common document (profil.yaml) in canonical shape: contacts, links, the registry of libraries."""
    result = _shape(common, COMMON_SPEC)
    result["format_version"] = FORMAT_VERSION
    _normalise_photo(result)
    _normalise_content(result)
    if isinstance(result["bibliotheques"], list):
        result["bibliotheques"] = [_shape(entry, REGISTRY_SPEC) for entry in result["bibliotheques"]]
    return result


def normalise_library(library: Mapping[str, Any], code: str | None = None) -> dict:
    """A new library document (bibliotheques/<code>.yaml) in canonical shape; `code` (the file name) is stamped."""
    result = _shape(library, LIBRARY_SPEC)
    result["format_version"] = FORMAT_VERSION
    if code is not None:
        result["code"] = code
    _normalise_content(result)
    return result


def _normalise_selection(key: str, value: Any) -> Any:
    """One selection of a CV (or of a format's override) in canonical shape; an odd value is left for `check`."""
    if key == "experiences":
        if not isinstance(value, list):
            return value
        entries = [_shape(item, {"id": "", "missions": []}) if isinstance(item, Mapping) else item for item in value]
        for item in entries:
            if isinstance(item, dict):
                item["id"] = _coerce(item["id"], "")
                item["missions"] = _id_list(item["missions"])
        return entries
    if key in DICT_SELECTIONS:
        if not isinstance(value, dict):
            return value
        return {str(group): _id_list(chips) for group, chips in value.items()}
    return _id_list(value)


def _present(key: str, value: Any) -> Any:
    """An optional selection that is in the file: a bare `key:` (None) is an empty list, or an empty dict."""
    return _normalise_selection(key, ({} if key in DICT_SELECTIONS else []) if value is None else value)


def normalise_cv(cv: Mapping[str, Any]) -> dict:
    """A new CV in canonical shape (same rules as `normalise_profile`); both formats always have their sections."""
    result = _shape(cv, CV_SPEC)
    result["format_version"] = FORMAT_VERSION
    result["experiences"] = _normalise_selection("experiences", result["experiences"])
    for key in CV_REFERENCES:
        result[key] = _id_list(result[key])
    for key in EXTRA_CV_KEYS:  # absent = every item of the profile
        if key in result:
            result[key] = _present(key, result[key])
    formats = result["formats"] if isinstance(result["formats"], dict) else {}
    defaults = {"graphique": DEFAULT_GRAPHIC_SECTIONS, "ats": DEFAULT_ATS_SECTIONS}
    shaped = {}
    for name in FORMATS:
        own = _shape(formats.get(name) or {}, {"rubriques": list(defaults[name])})
        own["rubriques"] = _id_list(own["rubriques"])
        for key in FORMAT_SELECTIONS:
            if key in own:
                own[key] = _present(key, own[key])
        known = ("rubriques", *FORMAT_SELECTIONS)  # canonical order: sections, overrides, then whatever else is there
        shaped[name] = {k: own[k] for k in known if k in own} | {k: v for k, v in own.items() if k not in known}
    result["formats"] = {**shaped, **{name: value for name, value in formats.items() if name not in FORMATS}}
    ordered = {key: result[key] for key in CV_SPEC if key in result}  # the optional selections follow CV_SPEC's keys
    ordered.update({key: result[key] for key in (*EXTRA_CV_KEYS, *RESERVED_CV_KEYS) if key in result})
    if isinstance(result.get("surtitre"), str):
        result["surtitre"] = " ".join(result["surtitre"].split())
    for key in CV_META_KEYS:  # the default is written as nothing: a CV that never chose has the file it always had
        if result.get(key) not in (None, "", "reference" if key == "type" else None):
            ordered[key] = result[key]
    if "apparence" in result:  # E5: a sparse block; an empty one is the same as none
        look = appearance_model.normalise(result["apparence"])
        if look != {} and look is not None:
            ordered["apparence"] = look
    ordered.update(
        {key: value for key, value in result.items() if key not in ordered and key not in ("apparence", *CV_META_KEYS)}
    )
    return ordered


# ------------------------------------------------------------------------------------------ validation


def _type_problems(item: Mapping[str, Any], spec: Mapping[str, Any], where: str) -> list[str]:
    problems = []
    for key, default in spec.items():
        value = item.get(key)
        kind = type(default)
        valid = (
            isinstance(value, bool)
            if kind is bool
            else isinstance(value, int) and not isinstance(value, bool)
            if kind is int
            else isinstance(value, kind)
        )
        if not valid:
            problems.append(f"{where} : « {key} » n’a pas le bon format.")
    return problems


def _section_problems(sections: Any, where: str) -> list[str]:
    if not isinstance(sections, list):
        return [f"{where} : la liste des rubriques est invalide."]
    problems = []
    unknown = sorted({str(section) for section in sections if section not in SECTION_IDS})
    duplicates = sorted({section for section in sections if sections.count(section) > 1 and section in SECTION_IDS})
    if unknown:
        problems.append(f"{where} : rubriques inconnues {unknown}.")
    if duplicates:
        problems.append(f"{where} : rubriques dupliquées {duplicates}.")
    return problems


def _ref_problem(item: Any, where: str) -> list[str]:
    """`ref` is optional on every item: a translation key shared by the libraries (never derived from a text)."""
    if isinstance(item, Mapping) and "ref" in item:
        ref = item["ref"]
        if not isinstance(ref, str) or not REF_PATTERN.fullmatch(ref):
            return [f"{where} : « ref » n’est pas une clé de correspondance valide (lettres, chiffres, . _ -)."]
    return []


def _own_file(key: str) -> str:
    return PROFILE_FILE


def _profile_problems(profile: Mapping[str, Any], file_of: Any = _own_file) -> list[str]:
    """The problems of a composed profile; `file_of(key)` names the file a key lives in (one file in the V2 shape)."""
    specs: dict[str, dict[str, Any]] = {}
    for key, value in PROFILE_SPEC.items():
        if key != "format_version":
            specs.setdefault(file_of(key), {})[key] = value
    problems: list[str] = []
    for file, spec in specs.items():
        problems += _type_problems(profile, spec, file)
    if reason := address_problem(profile.get("github")):
        problems.append(f"{file_of('github')} : « github » : {reason}")
    if "photo" in profile and not images.valid_id(profile["photo"]):
        problems.append(f"{file_of('photo')} : la référence de la photo n’est pas valide.")
    for key, spec in ITEM_SPECS.items():
        items = profile.get(key)
        if not isinstance(items, list):
            continue
        name = file_of(key)
        for position, item in enumerate(items, start=1):
            if not isinstance(item, Mapping):
                problems.append(f"{name} : « {key} » n°{position} n’est pas une fiche valide.")
                continue
            where = f"{name} : « {key} » {item.get('id') or f'n°{position}'}"
            problems += _type_problems(item, spec, where)
            problems += _ref_problem(item, where)
            if key == "certifications" and (reason := url_problem(item.get("url"))):
                problems.append(f"{where} : {reason}")
            elif key == "liens" and (reason := address_problem(item.get("url"))):
                problems.append(f"{where} : {reason}")
            if key == "experiences":
                if item.get("affichage") not in DISPLAYS:
                    problems.append(f"{where} : « affichage » doit être {' ou '.join(DISPLAYS)}.")
                missions = item.get("missions")
                if isinstance(missions, dict) and not all(isinstance(text, str) for text in missions.values()):
                    problems.append(f"{where} : le texte d’une mission n’est pas valide.")
    for key in LIST_KINDS:
        items = profile.get(key)
        if not isinstance(items, list):
            continue
        name = file_of(key)
        seen: set[str] = set()
        for position, item in enumerate(items, start=1):
            if key not in ITEM_SPECS and not isinstance(item, Mapping):
                problems.append(f"{name} : « {key} » n°{position} n’est pas une fiche valide.")
                continue
            if not isinstance(item, Mapping):
                continue
            identifier = item.get("id")
            if not isinstance(identifier, str) or not identifier.strip():
                problems.append(f"{name} : « {key} » n°{position} n’a pas d’identifiant.")
            elif identifier in seen:
                problems.append(f"{name} : « {key} » : l’identifiant « {identifier} » est utilisé deux fois.")
            else:
                seen.add(identifier)
    for key, spec in (("competences", SKILL_GROUP_SPEC), ("projets", PROJECT_SPEC)):
        entries = profile.get(key)
        if not isinstance(entries, dict):
            continue
        name = file_of(key)
        for identifier, entry in entries.items():
            where = f"{name} : « {key} » {identifier}"
            if not isinstance(identifier, str) or not identifier.strip():
                problems.append(f"{where} : identifiant invalide.")
            elif not isinstance(entry, Mapping):
                problems.append(f"{where} n’est pas une fiche valide.")
            else:
                problems += _type_problems(entry, spec, where)
                problems += _ref_problem(entry, where)
                if key == "projets" and (reason := address_problem(entry.get("url"))):
                    problems.append(f"{where} : {reason}")
                if key == "competences" and isinstance(entry.get("elements"), list):
                    for position, chip in enumerate(entry["elements"], start=1):
                        if not isinstance(chip, Mapping):
                            problems.append(f"{where} : l’élément n°{position} n’est pas valide.")
                        else:
                            problems += _type_problems(chip, CHIP_SPEC, f"{where} / élément n°{position}")
                            problems += _ref_problem(chip, f"{where} / élément n°{position}")
    chip_ids: set[str] = set()
    for chip in _chips(profile):
        identifier = chip.get("id")
        if not isinstance(identifier, str):
            continue  # already reported by the type check above
        if not identifier.strip():
            problems.append(f"{file_of('competences')} : « competences » : un élément n’a pas d’identifiant.")
        elif identifier in chip_ids:
            problems.append(
                f"{file_of('competences')} : « competences » : l’identifiant « {identifier} » est utilisé deux fois."
            )
        chip_ids.add(identifier)
    problems += _sublist_problems(profile, file_of)
    return problems


def _sublist_problems(profile: Mapping[str, Any], file_of: Any) -> list[str]:
    """The sub-lists of the items (SUBLISTS): lists of items with a text and an id unique in the whole profile."""
    problems: list[str] = []
    seen: set[str] = set()
    for key, fields in SUBLISTS.items():
        for parent, holder in (
            (identifier, entry)
            for identifier, entry in (
                profile[key].items()
                if isinstance(profile.get(key), dict)
                else ((entry.get("id", "?"), entry) for entry in _holders(profile, key))
            )
            if isinstance(entry, Mapping)
        ):
            for field, label in fields.items():
                value = holder.get(field)
                where = f"{file_of(key)} : « {key} » {parent} / {label.lower()}"
                if value is None:
                    continue
                if not isinstance(value, list):
                    problems.append(f"{where} : la liste n’a pas le bon format.")
                    continue
                for position, item in enumerate(value, start=1):
                    here = f"{where} n°{position}"
                    if not isinstance(item, Mapping):
                        problems.append(f"{here} n’est pas valide.")
                        continue
                    problems += _type_problems(item, sublist_spec(key, field), here)
                    identifier = item.get("id")
                    if not isinstance(identifier, str) or not identifier.strip():
                        problems.append(f"{here} n’a pas d’identifiant.")
                    elif identifier in seen:
                        problems.append(f"{here} : l’identifiant « {identifier} » est utilisé deux fois.")
                    else:
                        seen.add(identifier)
                    if (key, field) == ("projets", "liens") and (reason := address_problem(item.get("url"))):
                        problems.append(f"{here} : {reason}")
    return problems


def _selection_problems(
    selection: Any, known: Iterable[Any], where: str, label: str, home: str = "le profil"
) -> list[str]:
    if not isinstance(selection, list) or not all(isinstance(item, str) for item in selection):
        return [f"{where} : la liste est invalide."]
    known_ids = set(known)
    problems = []
    for identifier in selection:
        if identifier not in known_ids:
            problems.append(f"{where} : {label} « {identifier} » n’existe pas dans {home}.")
    duplicates = sorted({str(item) for item in selection if selection.count(item) > 1})
    if duplicates:
        problems.append(f"{where} : {label} en double {duplicates}.")
    return problems


def _cv_problems(cv_id: str, cv: Mapping[str, Any], profile: Mapping[str, Any], home: str = "le profil") -> list[str]:
    name = f"{CVS_DIR}/{cv_id}.yaml"
    problems = []
    if not valid_cv_id(cv_id):
        return [f"{name} : l’identifiant du CV n’est pas valide ({CV_ID_RULE})."]
    if cv.get("id") != cv_id:
        problems.append(f"{name} : « id » ({cv.get('id')!r}) doit être le nom du fichier ({cv_id}).")
    problems += _type_problems(cv, {key: value for key, value in CV_SPEC.items() if key != "format_version"}, name)
    if cv.get("template") not in CV_TEMPLATES:
        problems.append(f"{name} : « template » doit être {' ou '.join(CV_TEMPLATES)}.")
    pages = cv.get("max_pages")
    if isinstance(pages, int) and not isinstance(pages, bool) and not 1 <= pages <= MAX_PAGES_LIMIT:
        problems.append(f"{name} : le nombre de pages maximum est un entier de 1 à {MAX_PAGES_LIMIT}.")
    formats = cv.get("formats")
    for layout in FORMATS:
        sections = formats.get(layout, {}).get("rubriques") if isinstance(formats, Mapping) else None
        problems += _section_problems(sections, f"{name} / format {layout}")
    problems += _scope_problems(
        cv, profile, name, ("experiences", *CV_REFERENCES, *EXTRA_CV_KEYS), strict=True, home=home
    )
    problems += appearance_model.problems(cv.get("apparence"), name)
    problems += _meta_problems(cv, name)
    for key in RESERVED_CV_KEYS:
        if key in cv and not isinstance(cv[key], Mapping):
            problems.append(f"{name} : « {key} » n’a pas le bon format.")
    from . import overrides  # here: `overrides` needs `itemkinds`, which needs this module

    problems += overrides.problems(cv, name)
    titles = cv.get("titres_rubriques")
    if isinstance(titles, Mapping):
        for section, text in titles.items():
            if section not in SECTION_IDS:
                problems.append(f"{name} : « titres_rubriques » : la rubrique « {section} » n’existe pas.")
            elif reason := title_problem(text):
                problems.append(f"{name} : titre de la rubrique « {section} » : {reason}")
    if isinstance(formats, Mapping):
        for layout in FORMATS:
            own = formats.get(layout)
            if isinstance(own, Mapping):
                where = f"{name} / format {layout}"
                problems += _scope_problems(own, profile, where, FORMAT_SELECTIONS, strict=False, home=home)
    return problems


def _meta_problems(cv: Mapping[str, Any], name: str) -> list[str]:
    """The optional `type`, `provenance`, `cree` and `surtitre` of a CV (see CV_META_KEYS)."""
    problems = []
    if "surtitre" in cv and not (isinstance(cv["surtitre"], str) and len(cv["surtitre"]) <= SURTITRE_MAX):
        problems.append(f"{name} : « surtitre » est un texte de {SURTITRE_MAX} caractères au plus.")
    if cv.get("type", "reference") not in CV_TYPES:
        problems.append(f"{name} : « type » doit être {' ou '.join(CV_TYPES)}.")
    if cv.get("provenance", CV_PROVENANCES[0]) not in CV_PROVENANCES:
        problems.append(f"{name} : « provenance » doit être {' ou '.join(CV_PROVENANCES)} (ou absente).")
    if "cree" in cv:
        try:
            datetime.fromisoformat(str(cv["cree"]))
        except ValueError:
            problems.append(f"{name} : « cree » doit être une date au format AAAA-MM-JJTHH:MM:SS.")
    return problems


def _scope_problems(
    scope: Mapping[str, Any],
    profile: Mapping[str, Any],
    where: str,
    keys: Iterable[str],
    strict: bool,
    home: str = "le profil",
) -> list[str]:
    """The selections of a CV (`strict`: the required ones must exist) or of one of its formats against the profile."""
    problems: list[str] = []
    experiences = {
        item["id"]: item
        for item in profile.get("experiences", [])
        if isinstance(item, Mapping) and isinstance(item.get("id"), str)
    }
    selection = scope.get("experiences")
    if isinstance(selection, list):
        problems += _selection_problems(
            [entry.get("id") if isinstance(entry, Mapping) else entry for entry in selection],
            experiences,
            where,
            "l’expérience",
            home,
        )
        for entry in selection:
            if isinstance(entry, Mapping) and entry.get("id") in experiences:
                missions = experiences[entry["id"]].get("missions")
                problems += _selection_problems(
                    entry.get("missions"),
                    missions if isinstance(missions, dict) else (),
                    f"{where} / expérience {entry['id']}",
                    "la mission",
                    home,
                )
    elif selection is not None:
        problems.append(f"{where} : « experiences » est invalide.")
    for key, (source, label) in CV_REFERENCES.items():
        if key in keys and (strict or key in scope):
            entries = profile.get(source, ())
            known = entries if isinstance(entries, dict) else [e.get("id") for e in entries if isinstance(e, Mapping)]
            problems += _selection_problems(scope.get(key), known, where, label, home)
    for key, label in OPTIONAL_REFERENCES.items():
        if key in keys and key in scope:
            known = [e.get("id") for e in profile.get(key, ()) if isinstance(e, Mapping)]
            problems += _selection_problems(scope[key], known, where, label, home)
    if (
        "liens" in keys and "liens" in scope
    ):  # no dangling check: the links are common to every language (see `selected_links`)
        chosen = scope["liens"]
        problems += _selection_problems(chosen, chosen if isinstance(chosen, list) else (), where, "le lien", home)
    if "pastilles" in keys and "pastilles" in scope:
        problems += _chip_problems(scope["pastilles"], profile, where, home)
    for key, selection_key in SUBLIST_SELECTIONS.items():
        if selection_key in keys and selection_key in scope:
            problems += _sub_selection_problems(scope[selection_key], profile, key, selection_key, where, home)
    return problems


def _sub_selection_problems(
    chosen: Any, profile: Mapping[str, Any], key: str, selection_key: str, where: str, home: str
) -> list[str]:
    if not isinstance(chosen, dict):
        return [f"{where} : « {selection_key} » est invalide."]
    parents = dict(parent_items(profile, key))
    problems = []
    for parent, selection in chosen.items():
        if parent not in parents:
            problems.append(f"{where} : « {selection_key} » : « {parent} » n’existe pas dans {home}.")
            continue
        known = [item.get("id") for _, item in sub_items(parents[parent], key)]
        problems += _selection_problems(selection, known, f"{where} / {selection_key} de {parent}", "l’élément", home)
    return problems


def _chip_problems(chips: Any, profile: Mapping[str, Any], where: str, home: str = "le profil") -> list[str]:
    if not isinstance(chips, dict):
        return [f"{where} : « pastilles » est invalide."]
    groups = profile.get("competences")
    groups = groups if isinstance(groups, dict) else {}
    problems = []
    for group, selection in chips.items():
        if group not in groups:
            problems.append(f"{where} : le groupe de compétences « {group} » n’existe pas dans {home}.")
            continue
        entry = groups[group]
        elements = entry.get("elements") if isinstance(entry, Mapping) else None
        known = [chip.get("id") for chip in elements or () if isinstance(chip, Mapping)]
        problems += _selection_problems(selection, known, f"{where} / pastilles de {group}", "la pastille", home)
    return problems


def check(profile: Mapping[str, Any], cvs: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Every problem of a normalised model, as French sentences that name the file and the item (empty = valid)."""
    found = _profile_problems(profile)
    for cv_id, cv in cvs.items():
        found += _cv_problems(cv_id, cv, profile)
    return found


def validate(profile: Mapping[str, Any], cvs: Mapping[str, Mapping[str, Any]]) -> None:
    """Raise ModelError listing every problem of the (normalised) model: duplicate ids, dangling references..."""
    found = check(profile, cvs)
    if found:
        raise ModelError("\n".join(found))


# --------------------------------------------------------------------------------------------- files


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data: Any) -> bool:  # never write &anchors: the files stay plain and editable
        return True


def dumps(document: Mapping[str, Any]) -> str:
    """The YAML text of a document (deterministic: the same document always gives the same bytes)."""
    return yaml.dump(document, Dumper=_Dumper, allow_unicode=True, sort_keys=False, width=100)


def write_text(path: Path, text: str) -> None:
    """Write bytes (UTF-8, LF whatever the platform) to a temporary file next to `path`, then replace it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_bytes(text.encode("utf-8"))
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def yaml_problem(error: yaml.YAMLError) -> str:
    """A French sentence end for a YAML syntax error: where it is, without the parser's English."""
    mark = getattr(error, "problem_mark", None)
    where = f" (ligne {mark.line + 1}, colonne {mark.column + 1})" if mark else ""
    return f"n’est pas un YAML valide{where} : vérifiez les crochets, les guillemets et l’indentation."


def _write_all(documents: Mapping[Path, str | bytes], deletions: Iterable[Path] = ()) -> None:
    """Replace several files (and delete some) as a unit: every temporary is written first, then the files are
    replaced in a tight loop and the deleted ones removed; if one step fails, the files already replaced or deleted get
    their previous bytes back (best effort)."""
    temporaries: dict[Path, Path] = {}
    done: list[tuple[Path, bytes | None]] = []
    try:
        for path, text in documents.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            temporaries[path] = path.with_name(path.name + ".tmp")
            temporaries[path].write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        for path, temporary in temporaries.items():
            old = path.read_bytes() if path.exists() else None
            os.replace(temporary, path)
            done.append((path, old))
        for path in deletions:
            if path.exists():
                old = path.read_bytes()
                path.unlink()
                done.append((path, old))
    except BaseException:
        for path, old in reversed(done):
            try:
                if old is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(old)
            except OSError:
                pass  # the pre-save backup the caller made holds it
        raise
    finally:
        for temporary in temporaries.values():
            temporary.unlink(missing_ok=True)


def _read(path: Path, label: str) -> dict:
    """Parse a file of the current format; refuse one written by a newer format and say when one is older (an older
    file is converted by `migration.py`, never read here). Nothing is ever written here."""
    try:
        document = yaml.safe_load(path.read_bytes())
    except FileNotFoundError:
        raise ModelError(f"Le fichier {label} est introuvable.") from None
    except OSError as error:
        raise ModelError(f"Le fichier {label} ne peut pas être lu : {error}") from error
    except yaml.YAMLError as error:
        raise ModelError(f"Le fichier {label} {yaml_problem(error)}") from error
    if not isinstance(document, dict):
        raise ModelError(f"Le fichier {label} doit contenir une liste de champs.")
    version = document.get("format_version")
    if not isinstance(version, int) or isinstance(version, bool):
        raise ModelError(f"Le fichier {label} n’indique pas son format (« format_version » manque ou est invalide).")
    if version > FORMAT_VERSION:
        raise FormatVersionError(
            f"Le fichier {label} a été écrit par une version plus récente de l’application (format {version} ; "
            f"cette version comprend le format {FORMAT_VERSION}). Mettez l’application à jour : "
            "le fichier n’a pas été modifié."
        )
    if version < FORMAT_VERSION:
        raise OldFormatError(
            f"Le fichier {label} est dans un ancien format ({version}) que cette version ne lit plus : "
            "il doit d’abord être converti.",
            version,
        )
    return document


read_document = _read  # public name: the migration reads `profil.yaml` the same way


def _check_cv_id(cv_id: str) -> None:
    if not valid_cv_id(cv_id):
        raise ModelError(f"Identifiant de CV invalide : {cv_id!r} ({CV_ID_RULE}).")


def _check_library_code(code: str) -> None:
    if not valid_library_code(code):
        raise ModelError(f"Code de bibliothèque invalide : {code!r} ({LIBRARY_CODE_RULE}).")


# ----------------------------------------------------------------------------------------- the workspace


@dataclass
class Workspace:
    """What is stored: the common document, the libraries by code (registry order) and the CVs by id (list order)."""

    common: dict
    libraries: dict[str, dict]
    cvs: dict[str, dict]


def registry(common: Mapping[str, Any]) -> list[dict]:
    """The entries of the registry of libraries (`bibliotheques` of profil.yaml), as written."""
    entries = common.get("bibliotheques")
    return [entry for entry in entries if isinstance(entry, dict)] if isinstance(entries, list) else []


def default_library(common: Mapping[str, Any]) -> str | None:
    """The code of the default library, None when the registry has none."""
    return next((entry["code"] for entry in registry(common) if entry.get("defaut") is True), None)


def new_common(code: str = content_languages.DEFAULT_CODE) -> dict:
    """An empty common document whose registry has one library, `code`, the default one."""
    entry = {"code": code, "libelle": content_languages.display_name(code), "defaut": True, "archivee": False}
    return normalise_common({"bibliotheques": [entry]})


def _common_problems(common: Mapping[str, Any]) -> list[str]:
    name = PROFILE_FILE
    entries = common.get("bibliotheques")
    if not isinstance(entries, list):
        return [f"{name} : « bibliotheques » n’a pas le bon format."]
    problems: list[str] = []
    if not entries:
        problems.append(f"{name} : il faut au moins une bibliothèque (une langue pour vos textes).")
    seen: set[str] = set()
    defaults: list[str] = []
    for position, entry in enumerate(entries, start=1):
        if not isinstance(entry, Mapping):
            problems.append(f"{name} : « bibliotheques » n°{position} n’est pas une fiche valide.")
            continue
        code = entry.get("code")
        where = f"{name} : bibliothèque {code if code else f'n°{position}'}"
        problems += _type_problems(entry, REGISTRY_SPEC, where)
        if not isinstance(code, str) or not valid_library_code(code):
            problems.append(f"{where} : le code n’est pas valide ({LIBRARY_CODE_RULE}).")
            continue
        if code in seen:
            problems.append(f"{where} : le code est utilisé deux fois.")
        seen.add(code)
        if isinstance(entry.get("libelle"), str) and not entry["libelle"].strip():
            problems.append(f"{where} : le nom de la bibliothèque est vide.")
        if entry.get("defaut") is True:
            defaults.append(code)
            if entry.get("archivee") is True:
                problems.append(f"{where} : la bibliothèque par défaut ne peut pas être archivée.")
    if entries and not defaults:
        problems.append(f"{name} : aucune bibliothèque n’est la bibliothèque par défaut.")
    if len(defaults) > 1:
        problems.append(
            f"{name} : plusieurs bibliothèques par défaut ({', '.join(sorted(defaults))}) : une seule est permise."
        )
    language = common.get("interface_langue")
    if isinstance(language, str) and not content_languages.well_formed(language):
        problems.append(f"{name} : « interface_langue » n’est pas un code de langue valide.")
    elif not isinstance(language, str):
        problems.append(f"{name} : « interface_langue » n’a pas le bon format.")
    return problems


def _reserved_extras(common: Mapping[str, Any], library: Mapping[str, Any]) -> tuple[dict, dict]:
    """The keys the model does not know, of the common document and of a library (both are kept, never dropped)."""
    common_extra = {k: v for k, v in common.items() if k not in COMMON_SPEC and k != "photo"}
    library_extra = {k: v for k, v in library.items() if k not in LIBRARY_SPEC}
    return common_extra, library_extra


def compose(common: Mapping[str, Any], library: Mapping[str, Any]) -> dict:
    """The V2-shaped profile of one library: the compatibility facade of the editors (transitional until E3).

    Ownership of the keys (ADR 0013): `nom`, `email`, `telephone`, `github`, `photo` and `liens` come from the common
    document; `localisation`, `disponibilite`, the lists and dicts of items (`langues`, `formations`, `experiences`,
    `competences`, `projets`, `certifications`, `centres_interet`, `competences_transversales`, `complements`,
    `recommandations`), `methode` and `a_confirmer` come from the library. The registry (`bibliotheques`,
    `interface_langue`) and the library's `code` are not part of it. Unknown keys of either document are carried
    along; a key unknown to both with the same name, or one that the model reserves, raises ModelError. Ids untouched.
    """
    common, library = normalise_common(common), normalise_library(library)
    common_extra, library_extra = _reserved_extras(common, library)
    clash = sorted(set(common_extra) & set(library_extra))
    if clash:
        raise ModelError(
            f"{PROFILE_FILE} et {LIBRARIES_DIR}/{library['code']}.yaml : la clé « {clash[0]} » existe dans les deux fichiers."
        )
    for key in sorted(
        set(library_extra) & set(COMMON_PROFILE_KEYS)
    ):  # `nom` here would silently win over the common one
        raise ModelError(
            f"{LIBRARIES_DIR}/{library['code']}.yaml : la clé « {key} » appartient aux données communes ({PROFILE_FILE}) : "
            "elle ne peut pas être ici."
        )
    for key in sorted(set(common_extra) & set(LIBRARY_PROFILE_KEYS)):
        raise ModelError(
            f"{PROFILE_FILE} : la clé « {key} » appartient à une bibliothèque : elle ne peut pas être ici."
        )
    for key in sorted(set(common_extra) & set(LIBRARY_ONLY_KEYS)):
        raise ModelError(f"{PROFILE_FILE} : la clé « {key} » est réservée par le modèle : elle ne peut pas être ici.")
    for key in sorted(set(library_extra) & set(COMMON_ONLY_KEYS)):
        raise ModelError(
            f"{LIBRARIES_DIR}/{library['code']}.yaml : la clé « {key} » est réservée par le modèle : elle ne peut pas être ici."
        )
    merged = {key: common[key] for key in COMMON_PROFILE_KEYS if key in common}
    merged.update({key: library[key] for key in LIBRARY_PROFILE_KEYS})
    merged.update(common_extra)
    merged.update(library_extra)
    return normalise_profile(merged)


def decompose(profile: Mapping[str, Any], common: Mapping[str, Any], library: Mapping[str, Any]) -> tuple[dict, dict]:
    """The inverse of `compose`: (common, library) after an edit of the composed `profile`.

    `common` and `library` are the documents the profile was composed from: they provide what the profile never
    shows (the registry, `interface_langue`, the library's `code`) and tell which side owns an unknown key (the side
    that had it; a new one goes to the library). A key removed from the profile is removed from its document. Pure:
    `decompose(*compose(c, l), c, l) == (c, l)` for normalised documents (see the field table in ADR 0013).
    """
    profile = normalise_profile(profile)
    common, library = normalise_common(common), normalise_library(library)
    reserved = sorted(set(profile) & (set(COMMON_ONLY_KEYS) | set(LIBRARY_ONLY_KEYS)))
    if reserved:
        raise ModelError(f"La clé « {reserved[0]} » est réservée par le modèle : elle ne peut pas être dans le profil.")
    common_extra, _ = _reserved_extras(common, library)
    new_common: dict[str, Any] = {"format_version": FORMAT_VERSION}
    for key in COMMON_SPEC:
        if key in COMMON_ONLY_KEYS:
            new_common[key] = copy.deepcopy(common[key])
        elif key in COMMON_PROFILE_KEYS:
            new_common[key] = copy.deepcopy(profile[key])
    if "photo" in profile:
        new_common["photo"] = profile["photo"]
    new_library: dict[str, Any] = {"format_version": FORMAT_VERSION, "code": library["code"]}
    new_library.update({key: copy.deepcopy(profile[key]) for key in LIBRARY_PROFILE_KEYS})
    for key, value in profile.items():
        if key in PROFILE_SPEC or key in COMMON_PROFILE_KEYS:
            continue
        (new_common if key in common_extra else new_library)[key] = copy.deepcopy(value)
    return normalise_common(new_common), normalise_library(new_library)


def check_workspace(ws: Workspace, only: Iterable[str] | None = None) -> list[str]:
    """Every problem of a normalised workspace, as French sentences that name the file and the item (empty = valid).

    With `only` (library codes) the check is partial: just those libraries, the CVs of those languages, and the
    registry; the other libraries are not loaded and not judged (the facade edits one library at a time).
    """
    common = ws.common
    problems = _common_problems(common)
    registered = [entry["code"] for entry in registry(common) if valid_library_code(entry.get("code"))]
    scope = set(ws.libraries) if only is None else set(only)
    composed: dict[str, dict] = {}
    for code in scope:
        library = ws.libraries.get(code)
        file = f"{LIBRARIES_DIR}/{code}.yaml"
        if library is None:
            continue
        if not valid_library_code(code):
            problems.append(f"{file} : le code de la bibliothèque n’est pas valide ({LIBRARY_CODE_RULE}).")
            continue
        if code not in registered:
            problems.append(f"{file} : cette bibliothèque n’est pas déclarée dans {PROFILE_FILE}.")
        if library.get("code") != code:
            problems.append(f"{file} : « code » ({library.get('code')!r}) doit être le nom du fichier ({code}).")
        try:
            profile = compose(common, library)
        except ModelError as error:
            problems.append(str(error))
            continue

        def file_of(key: str, file: str = file) -> str:
            return PROFILE_FILE if key in COMMON_PROFILE_KEYS else file

        problems += _profile_problems(profile, file_of)
        composed[code] = profile
    if only is None:
        problems += [
            f"{PROFILE_FILE} : la bibliothèque « {code} » est déclarée mais {LIBRARIES_DIR}/{code}.yaml est absent."
            for code in registered
            if code not in ws.libraries
        ]
    for cv_id, cv in ws.cvs.items():
        language = cv.get("langue")
        if only is not None and language not in scope:
            continue
        name = f"{CVS_DIR}/{cv_id}.yaml"
        if not valid_library_code(language):
            problems.append(f"{name} : « langue » ({language!r}) n’est pas un code de langue valide.")
            problems += [p for p in _cv_problems(cv_id, cv, {}) if "n’existe pas dans" not in p]
        elif language not in registered:
            problems.append(f"{name} : la langue « {language} » n’a pas de bibliothèque (voir {PROFILE_FILE}).")
            problems += [p for p in _cv_problems(cv_id, cv, {}) if "n’existe pas dans" not in p]
        elif language in composed:
            problems += _cv_problems(cv_id, cv, composed[language], f"la bibliothèque « {language} »")
        else:  # the library is not loaded (partial check) or its own problems were reported above
            problems += [p for p in _cv_problems(cv_id, cv, {}) if "n’existe pas dans" not in p]
    return problems


def validate_workspace(ws: Workspace, only: Iterable[str] | None = None) -> None:
    found = check_workspace(ws, only)
    if found:
        raise ModelError("\n".join(found))


# ---------------------------------------------------------------------------------------- reading files


def load_common(root: Path) -> dict:
    """Read and normalise `<root>/profil.yaml` (the common document; no cross-validation)."""
    return normalise_common(_read(Path(root) / PROFILE_FILE, PROFILE_FILE))


def load_library(root: Path, code: str) -> dict:
    """Read and normalise `<root>/bibliotheques/<code>.yaml`; its `code` is the file name (a missing one is filled in)."""
    _check_library_code(code)
    label = f"{LIBRARIES_DIR}/{code}.yaml"
    document = _read(Path(root) / LIBRARIES_DIR / f"{code}.yaml", label)
    document.setdefault("code", code)
    library = normalise_library(document)
    if library["code"] != code:
        raise ModelError(f"{label} : « code » ({library['code']!r}) doit être le nom du fichier ({code}).")
    return library


def load_cv(root: Path, cv_id: str) -> dict:
    """Read and normalise `<root>/cvs/<cv_id>.yaml`; its `id` is the file name (a missing one is filled in)."""
    _check_cv_id(cv_id)
    label = f"{CVS_DIR}/{cv_id}.yaml"
    document = _read(Path(root) / CVS_DIR / f"{cv_id}.yaml", label)
    document.setdefault("id", cv_id)
    cv = normalise_cv(document)
    if cv["id"] != cv_id:
        raise ModelError(f"{label} : « id » ({cv['id']!r}) doit être le nom du fichier ({cv_id}).")
    return cv


def _stems(root: Path, folder: str, valid: Any, rule: str) -> list[str]:
    path = Path(root) / folder
    stems = sorted(item.stem for item in path.glob("*.yaml")) if path.is_dir() else []
    for stem in stems:
        if not valid(stem):  # a copy made by Windows ("web - Copie.yaml") must be named, not just refused
            raise ModelError(
                f"{folder}/{stem}.yaml : le nom du fichier est invalide ({rule}) ; renommez-le ou déplacez-le."
            )
    return stems


def _cv_stems(root: Path) -> list[str]:
    return _stems(root, CVS_DIR, valid_cv_id, CV_ID_RULE)


def _library_stems(root: Path) -> list[str]:
    return _stems(root, LIBRARIES_DIR, valid_library_code, LIBRARY_CODE_RULE)


def cv_ids(root: Path) -> list[str]:
    """The ids of the CVs of the workspace, sorted by (`ordre`, id)."""
    loaded = [load_cv(root, stem) for stem in _cv_stems(root)]
    return [cv["id"] for cv in sorted(loaded, key=lambda cv: (cv["ordre"], cv["id"]))]


def load_workspace(root: Path, only: Iterable[str] | None = None) -> Workspace:
    """The validated workspace (common, libraries, CVs in (`ordre`, id) order). Raises ModelError (French).

    With `only` (library codes) just those libraries are read and judged, with the CVs of those languages (the draft
    of the editor holds one library; see `check_workspace`).
    """
    common = load_common(root)
    stems = _library_stems(root)
    codes = [e["code"] for e in registry(common) if e.get("code") in stems]
    codes += [stem for stem in stems if stem not in codes]  # undeclared files are loaded too, to be named
    wanted = None if only is None else set(only)
    if wanted is not None:
        absent = sorted(wanted - set(codes))
        if absent:
            raise ModelError(f"Le fichier {LIBRARIES_DIR}/{absent[0]}.yaml est introuvable.")
        codes = [code for code in codes if code in wanted]
    libraries = {code: load_library(root, code) for code in codes}
    loaded = [load_cv(root, stem) for stem in _cv_stems(root)]
    ordered = sorted(loaded, key=lambda cv: (cv["ordre"], cv["id"]))
    cvs = {cv["id"]: cv for cv in ordered if wanted is None or cv["langue"] in wanted}
    workspace = Workspace(common, libraries, cvs)
    validate_workspace(workspace, wanted)
    return workspace


# ---------------------------------------------------------------------------------------- writing files


def _refuse_newer(path: Path, label: str) -> None:
    """Raise FormatVersionError when the file on disk comes from a newer format (it is never overwritten)."""
    if path.exists():
        try:
            _read(path, label)
        except FormatVersionError:
            raise
        except ModelError:
            pass  # an unreadable or old file is the very thing a save may replace


def library_dumps(library: Mapping[str, Any]) -> str:
    return dumps(library)


def save_workspace(
    root: Path,
    ws: Workspace,
    previous: Workspace | None = None,
    extra_files: Mapping[Path, str | bytes] | None = None,
    removed: Iterable[str] = (),
    extra_deletions: Iterable[Path] = (),
    removed_libraries: Iterable[str] = (),
    only: Iterable[str] | None = None,
) -> Workspace:
    """Validate the whole workspace, then write `profil.yaml`, every `bibliotheques/<code>.yaml` and `cvs/<id>.yaml`
    in ONE all-or-nothing write; return the saved workspace (missing ids of new items are generated first).

    Nothing is written when the model is invalid or when a file on disk comes from a newer format. Every file is
    replaced atomically and a failure part-way puts the files already replaced back (see `_write_all`); files of CVs
    that are not in `ws.cvs` are left alone unless their id is in `removed` (a `removed` id still in `ws.cvs` is an
    error), likewise the libraries in `removed_libraries` (which must be in no registry entry and no CV). The caller
    backed the files up first. With `previous` (the normalised workspace that was loaded) a file whose content did not
    change is not written, but a missing file always is. `extra_files` (the theme, pictures as bytes) join the same
    write when their content changed, `extra_deletions` are deleted in it. With `only` the check is partial (see
    `check_workspace`): the libraries not in `ws` stay on disk untouched.
    """
    saved = Workspace(
        ensure_ids(normalise_common(ws.common)),
        {code: ensure_ids(normalise_library(library, code)) for code, library in ws.libraries.items()},
        {key: normalise_cv(cv) for key, cv in ws.cvs.items()},
    )
    validate_workspace(saved, only)
    root = Path(root)
    removed, removed_libraries = list(removed), list(removed_libraries)
    for cv_id in removed:
        _check_cv_id(cv_id)
        if cv_id in saved.cvs:
            raise ModelError(f"Le CV « {cv_id} » ne peut pas être à la fois enregistré et supprimé.")
    registered = {entry.get("code") for entry in registry(saved.common)}
    for code in removed_libraries:
        _check_library_code(code)
        if code in saved.libraries or code in registered:
            raise ModelError(f"La bibliothèque « {code} » ne peut pas être à la fois conservée et supprimée.")
        if any(cv.get("langue") == code for cv in saved.cvs.values()):
            raise ModelError(f"La bibliothèque « {code} » est encore utilisée par un CV : elle n’est pas supprimée.")
    targets: dict[Path, tuple[str, Any]] = {root / PROFILE_FILE: (PROFILE_FILE, saved.common)}
    targets.update(
        {root / LIBRARIES_DIR / f"{c}.yaml": (f"{LIBRARIES_DIR}/{c}.yaml", lib) for c, lib in saved.libraries.items()}
    )
    targets.update({root / CVS_DIR / f"{k}.yaml": (f"{CVS_DIR}/{k}.yaml", cv) for k, cv in saved.cvs.items()})
    for path, (label, _) in targets.items():  # one newer file refuses the whole save, even if it would not be written
        _refuse_newer(path, label)
    for cv_id in removed:  # ... and a newer file is never deleted either
        _refuse_newer(root / CVS_DIR / f"{cv_id}.yaml", f"{CVS_DIR}/{cv_id}.yaml")
    for code in removed_libraries:
        _refuse_newer(root / LIBRARIES_DIR / f"{code}.yaml", f"{LIBRARIES_DIR}/{code}.yaml")
    if previous is not None:
        before: dict[Path, Any] = {root / PROFILE_FILE: previous.common}
        before.update({root / LIBRARIES_DIR / f"{c}.yaml": lib for c, lib in previous.libraries.items()})
        before.update({root / CVS_DIR / f"{k}.yaml": cv for k, cv in previous.cvs.items()})
        targets = {p: e for p, e in targets.items() if before.get(p) != e[1] or not p.exists()}
    documents: dict[Path, str | bytes] = {path: dumps(document) for path, (_, document) in targets.items()}
    for path, text in (extra_files or {}).items():
        unchanged = path.exists() and (
            path.read_bytes() == text if isinstance(text, bytes) else path.read_text(encoding="utf-8") == text
        )
        if not unchanged:
            documents[path] = text
    _write_all(
        documents,
        [
            *(root / CVS_DIR / f"{cv_id}.yaml" for cv_id in removed),
            *(root / LIBRARIES_DIR / f"{code}.yaml" for code in removed_libraries),
            *extra_deletions,
        ],
    )
    return saved


def workspace_documents(ws: Workspace) -> dict[str, str]:
    """The files of a normalised workspace as {relative POSIX path: YAML text} (staging areas, drafts, packages)."""
    files = {PROFILE_FILE: dumps(ws.common)}
    files.update({f"{LIBRARIES_DIR}/{code}.yaml": dumps(lib) for code, lib in ws.libraries.items()})
    files.update({f"{CVS_DIR}/{cv_id}.yaml": dumps(cv) for cv_id, cv in ws.cvs.items()})
    return files


# ------------------------------------------------------------------------- the compatibility facade (V2 shape)
# Transitional until the library switcher (E3): the window edits ONE library as a composed, V2-shaped profile.


def context(root: Path, library: str | None = None) -> tuple[dict, dict]:
    """(common, library document) of the library being edited, read from disk with no cross-validation.

    A missing `profil.yaml` gives an empty common document (the library is `library` or fr); a missing library file
    gives an empty library. A `profil.yaml` that cannot be read, is older or newer is an error: it is never replaced
    by a guess (the registry of the libraries would be lost).
    """
    root = Path(root)
    if (root / PROFILE_FILE).exists():
        common = load_common(root)
        code = library or default_library(common)
        if code is None:
            raise ModelError(f"{PROFILE_FILE} : aucune bibliothèque n’est la bibliothèque par défaut.")
        if code not in {entry.get("code") for entry in registry(common)}:
            raise ModelError(f"La bibliothèque « {code} » n’existe pas dans {PROFILE_FILE}.")
    else:
        code = library or content_languages.DEFAULT_CODE
        _check_library_code(code)
        common = new_common(code)
    path = root / LIBRARIES_DIR / f"{code}.yaml"
    return common, load_library(root, code) if path.exists() else normalise_library({}, code)


def load_model(root: Path, library: str | None = None) -> tuple[dict, dict[str, dict]]:
    """FACADE: the validated workspace as (composed profile of one library, {cv_id: cv} of that language).

    The whole workspace is read and validated; the library is the default one unless `library` is given. The CVs of
    other languages are left out (and untouched by `save_model`). Raises ModelError.
    """
    ws = load_workspace(root)
    code = library or default_library(ws.common)
    if code is None or code not in ws.libraries:
        raise ModelError(f"La bibliothèque « {code} » n’existe pas.")
    return compose(ws.common, ws.libraries[code]), {k: cv for k, cv in ws.cvs.items() if cv["langue"] == code}


def load_profile(root: Path, library: str | None = None) -> dict:
    """FACADE: the composed profile of one library read from disk (no cross-validation: see `load_model`)."""
    common = load_common(root)
    code = library or default_library(common)
    if code is None:
        raise ModelError(f"{PROFILE_FILE} : aucune bibliothèque n’est la bibliothèque par défaut.")
    return compose(common, load_library(root, code))


def load_cv_documents(root: Path, cv_id: str) -> tuple[dict, dict]:
    """(composed profile of the CV's own library, CV): what the engine renders. No cross-validation."""
    cv = load_cv(root, cv_id)
    common = load_common(root)
    code = cv["langue"] or default_library(common)
    if not isinstance(code, str) or not valid_library_code(code):
        raise ModelError(f"{CVS_DIR}/{cv_id}.yaml : « langue » n’est pas un code de langue valide.")
    return compose(common, load_library(root, code)), cv


def save_profile(root: Path, profile: Mapping[str, Any], library: str | None = None) -> dict:
    """FACADE: normalise, give ids to the new items and write the composed profile alone, as `profil.yaml` (common
    part) and `bibliotheques/<code>.yaml` (library part) in one all-or-nothing write; no reference check (see
    `save_model`). Returns the saved composed profile."""
    root = Path(root)
    common, library_document = context(root, library)
    code = library_document["code"]
    new_common_document, new_library = decompose(ensure_ids(normalise_profile(profile)), common, library_document)
    composed = compose(new_common_document, new_library)
    found = _profile_problems(
        composed, lambda key: PROFILE_FILE if key in COMMON_PROFILE_KEYS else f"{LIBRARIES_DIR}/{code}.yaml"
    )
    if found:
        raise ModelError("\n".join(found))
    path = root / LIBRARIES_DIR / f"{code}.yaml"
    _refuse_newer(root / PROFILE_FILE, PROFILE_FILE)
    _refuse_newer(path, f"{LIBRARIES_DIR}/{code}.yaml")
    _write_all({root / PROFILE_FILE: dumps(new_common_document), path: dumps(new_library)})
    return composed


def save_cv(root: Path, cv: Mapping[str, Any]) -> dict:
    """Normalise and write one CV alone (no reference check: see `save_model`). A CV without a language gets the one of
    the default library (the V2 facade: the CV belongs to the library being edited)."""
    cv = normalise_cv(cv)
    if not cv["langue"]:
        cv = normalise_cv({**cv, "langue": context(root)[1]["code"]})
    _check_cv_id(cv["id"])
    path = Path(root) / CVS_DIR / f"{cv['id']}.yaml"
    label = f"{CVS_DIR}/{cv['id']}.yaml"
    found = [line for line in _cv_problems(cv["id"], cv, {}) if "n’existe pas dans" not in line]
    if found:
        raise ModelError("\n".join(found))
    _refuse_newer(path, label)
    write_text(path, dumps(cv))
    return cv


def _stamped(cv_id: str, cv: Mapping[str, Any], code: str) -> dict:
    """The CV in canonical shape, in the language `code` (a CV without one gets it; another language is an error)."""
    shaped = normalise_cv(cv)
    if not shaped["langue"]:
        shaped = normalise_cv({**shaped, "langue": code})
    if shaped["langue"] != code:
        raise ModelError(
            f"{CVS_DIR}/{cv_id}.yaml : la langue du CV ({shaped['langue']}) n’est pas celle de la bibliothèque "
            f"modifiée ({code})."
        )
    return shaped


def compose_state(
    profile: Mapping[str, Any],
    cvs: Mapping[str, Mapping[str, Any]],
    common: Mapping[str, Any],
    library: Mapping[str, Any],
) -> tuple[Workspace, dict]:
    """FACADE: split the edited composed `profile` (and its `cvs`) back into a validated workspace of ONE library.

    Returns (workspace holding that library and its CVs, the composed profile as saved: missing ids given). Pure;
    raises ModelError. The registry and the unknown keys come from `common` and `library`.
    """
    new_common_document, new_library = decompose(ensure_ids(normalise_profile(profile)), common, library)
    code = new_library["code"]
    stamped = {cv_id: _stamped(cv_id, cv, code) for cv_id, cv in cvs.items()}
    workspace = Workspace(new_common_document, {code: new_library}, stamped)
    validate_workspace(workspace, only={code})
    return workspace, compose(workspace.common, workspace.libraries[code])


def save_composed(
    root: Path,
    profile: Mapping[str, Any],
    cvs: Mapping[str, Mapping[str, Any]],
    previous: tuple[Mapping[str, Any], Mapping[str, Mapping[str, Any]]] | None = None,
    extra_files: Mapping[Path, str | bytes] | None = None,
    removed: Iterable[str] = (),
    extra_deletions: Iterable[Path] = (),
    library: str | None = None,
    base: tuple[Mapping[str, Any], Mapping[str, Any]] | None = None,
) -> tuple[Workspace, dict]:
    """FACADE: `save_workspace` for one library edited as a composed profile; returns (the saved workspace of that
    library: common, {code: library}, its CVs; the saved composed profile).

    `base` = (common, library document) the profile was composed from (else read from disk, see `context`). The CVs
    must be the CVs of that library: a CV without `langue` gets it, a CV of another language is an error. The other
    libraries and the CVs of other languages stay on disk untouched. `previous` is the composed (profile, cvs) that
    were loaded, so that an unchanged file is not rewritten.
    """
    common, library_document = (
        (copy.deepcopy(dict(base[0])), copy.deepcopy(dict(base[1]))) if base else context(root, library)
    )
    code = library_document["code"]
    workspace, composed = compose_state(profile, cvs, common, library_document)
    before = None
    if previous is not None:
        before_common, before_library = decompose(previous[0], common, library_document)
        before = Workspace(
            before_common, {code: before_library}, {k: _stamped(k, cv, code) for k, cv in previous[1].items()}
        )
    saved = save_workspace(root, workspace, before, extra_files, removed, extra_deletions, only={code})
    return saved, composed


def save_model(
    root: Path,
    profile: Mapping[str, Any],
    cvs: Mapping[str, Mapping[str, Any]],
    previous: tuple[Mapping[str, Any], Mapping[str, Mapping[str, Any]]] | None = None,
    extra_files: Mapping[Path, str | bytes] | None = None,
    removed: Iterable[str] = (),
    extra_deletions: Iterable[Path] = (),
    library: str | None = None,
) -> tuple[dict, dict[str, dict]]:
    """FACADE: validate and write one library edited as a composed profile; return the saved (profile, cvs).

    The V2 contract, over the V3 files: `profil.yaml` (common part), `bibliotheques/<code>.yaml` (library part) and the
    CVs, in one all-or-nothing write (see `save_composed`, `save_workspace`). Backups are the caller's job.
    """
    saved, composed = save_composed(root, profile, cvs, previous, extra_files, removed, extra_deletions, library)
    return composed, saved.cvs


# --------------------------------------------------------------------------------------------- resolve


def default_layout(cv: Mapping[str, Any]) -> str:
    """The engine layout ("visuel" or "ats") a CV uses when none is asked for."""
    return "visuel" if cv["template"] == "visuel.html" else "ats"


def selection(cv: Mapping[str, Any], layout: str, key: str, default: Any = None) -> Any:
    """What `cv` selects under `key` for one format: that format's own list when it has one, else the shared list.

    `layout` is a format name ("graphique", "ats") or an engine layout ("visuel"); `default` is returned when neither
    exists (an optional kind: every item of the profile).
    """
    own = cv["formats"][LAYOUT_ALIASES[layout]]
    if key in own and key in FORMAT_SELECTIONS:
        return own[key]
    return cv.get(key, default)


def is_separate(cv: Mapping[str, Any], section: str) -> bool:
    """True when some format has its own list for `section` (a key of `SECTION_SELECTIONS`)."""
    return any(key in cv["formats"][layout] for layout in FORMATS for key in SECTION_SELECTIONS[section])


def make_separate(profile: Mapping[str, Any], cv: dict[str, Any], section: str, layout: str = "ats") -> None:
    """Give `layout` its own list for `section`, starting as a copy of what it shows now (in place)."""
    own = cv["formats"][LAYOUT_ALIASES[layout]]
    for key in SECTION_SELECTIONS[section]:
        if key in own:
            continue
        shared = cv.get(key)
        if shared is None:  # an optional kind that lists nothing: every item of the profile, in profile order
            shared = {} if key in DICT_SELECTIONS else [item["id"] for item in profile.get(key, ())]
        own[key] = copy.deepcopy(shared)


def make_shared(cv: dict[str, Any], section: str) -> None:
    """Drop every format's own list for `section`: all formats use the shared list again (in place)."""
    for layout in FORMATS:
        for key in SECTION_SELECTIONS[section]:
            cv["formats"][layout].pop(key, None)


def _lookup(index: Mapping[str, Any], identifier: str, cv_id: str, label: str) -> Any:
    if identifier not in index:
        raise ModelError(f"{CVS_DIR}/{cv_id}.yaml : {label} « {identifier} » n’existe pas dans le profil.")
    return index[identifier]


def _listed(profile: Mapping[str, Any], cv: Mapping[str, Any], layout: str, key: str, label: str) -> list:
    """The items of one of the optional kinds that `cv` shows in a format: its explicit list (the format's own, else
    the shared one), or all of them in profile order."""
    items = profile.get(key, [])
    chosen = selection(cv, layout, key)
    if chosen is None:
        return list(items)
    index = {item["id"]: item for item in items}
    return [_lookup(index, identifier, cv["id"], label) for identifier in chosen]


def selected_links(profile: Mapping[str, Any], cv: Mapping[str, Any], layout: str) -> list[Mapping[str, Any]]:
    """The links of the profile that `cv` lists in a format, before the « masquer » flags: all of them in profile order
    when it lists none, else its list in its order. An id that is gone is skipped, not an error: the links belong to the
    common document, so another language's editor may have deleted one (ids are random, never reused)."""
    links = profile.get("liens", ())
    chosen = selection(cv, layout, "liens")
    if chosen is None:
        return list(links)
    index = {link["id"]: link for link in links}
    return [index[identifier] for identifier in chosen if identifier in index]


def _photo_id(profile: Mapping[str, Any], cv: Mapping[str, Any], format_name: str) -> str:
    """The picture of the profile when this CV turns it on and the format is the graphic one, else "" (never in ATS)."""
    look = cv.get("apparence")
    shown = isinstance(look, Mapping) and isinstance(look.get("photo"), Mapping) and look["photo"].get("afficher")
    return str(profile.get("photo", "")) if shown is True and format_name == "graphique" else ""


def chosen_sub_items(
    cv: Mapping[str, Any], layout: str, key: str, parent_id: str, holder: Mapping[str, Any]
) -> dict[str, list[dict]]:
    """The sub-items of one item that `cv` prints in a format, by field, each list in the CV's order: only what the CV
    chose (`sous_<key>`), never anything else of the item. A dangling id raises ModelError."""
    chosen = selection(cv, layout, SUBLIST_SELECTIONS[key], {}).get(parent_id, ())
    index = {item["id"]: (field, item) for field, item in sub_items(holder, key)}
    found: dict[str, list[dict]] = {field: [] for field in SUBLISTS[key]}
    for identifier in chosen:
        field, item = _lookup(index, identifier, cv["id"], f"l’élément de {parent_id}")
        found[field].append(item)
    return found


def _texts(items: Iterable[Mapping[str, Any]]) -> list[str]:
    return [item["texte"] for item in items if str(item["texte"]).strip()]


def prints_sublists(context: Mapping[str, Any]) -> bool:
    """True when a resolved CV prints some sub-list: the engine then joins their styles (no change otherwise)."""
    return any(
        item.get(field)
        for key, section in (("experiences", "experiences"), ("formations", "formations"), ("projets", "projets"))
        for item in context[section]
        for field in SUBLISTS[key]
    ) or any(item["competences"] for item in context["certifications"])


def resolve(common: Mapping[str, Any], library: Mapping[str, Any], cv: Mapping[str, Any], layout: str) -> dict:
    """Everything the templates need to print `cv` in one layout, from the common document and the CV's library.

    Exactly `resolve_composed(compose(common, library), cv, layout)`: the HTML printed for the same content is the
    same bytes as before the multilingual model. Pure; raises ModelError on a dangling reference.
    """
    return resolve_composed(compose(common, library), cv, layout)


def effective_profile(profile: Mapping[str, Any], cv: Mapping[str, Any]) -> Mapping[str, Any]:
    """The profile as `cv` prints it: the library texts with the CV's own rewordings (`surcharges`) in place.

    The very same object when the CV rewords nothing, so that its output is exactly what it was before rewordings.
    """
    from . import overrides  # here: `overrides` needs `itemkinds`, which needs this module

    return overrides.apply(profile, cv)


def resolve_composed(profile: Mapping[str, Any], cv: Mapping[str, Any], layout: str) -> dict:
    """Everything the templates need to print `cv` in one layout ("visuel" or "graphique", or "ats"). Pure.

    Returns a new dict (the arguments are never modified) with: nom, titre, accroche, localisation, disponibilite,
    email, telephone, github, max_pages, template, sections (the layout's section ids, ordered), liens (already
    filtered: [{label, url}]), experiences ([{poste, entreprise, contrat, periode, affichage, description, missions}]
    where missions are the CV's selected mission TEXTS in the CV's order), competences ([{titre, elements}]),
    projets ([{nom, type, description, stack, url, visible}]), formations ([{titre, organisme, periode, detail,
    visible}]) and langues ([{nom, niveau}]), all in the CV's order. The four sections of E3 are always present:
    certifications ([{titre, organisme, date, url}]; url is "" unless http(s)), centres_interet and
    competences_transversales (lists of texts), complements ([{titre, texte}]): the CV's explicit list of ids
    under the same key, or every item of the profile when the key is absent; entirely empty items are left out.
    `titres` is {section id: custom title} for the sections whose title the CV changed (French: {} otherwise; another
    language: the standard title of that language for the others), `langue` the language of the CV and `vides` the
    sections that are switched on but have nothing to print: they have no title in the page (`printed_sections`).
    `apparence` is the CV's own appearance block ({} when it has none) and `photo_id` the id of the profile picture
    when this CV shows it in the graphic format ("" otherwise: never in ATS). Skill elements are plain texts. `visible` is False for a project hidden in this
    layout or empty, and for an empty education: the template skips them (they stay in the list so that the printed
    HTML keeps the exact whitespace of the first version). Raises ModelError on a dangling reference.
    """
    if layout not in LAYOUT_ALIASES:
        raise ValueError(f"Format inconnu : {layout}")
    profile = effective_profile(profile, cv)
    format_name = LAYOUT_ALIASES[layout]
    hide = "masquer_ats" if format_name == "ats" else "masquer_graphique"
    cv_id = cv["id"]
    experiences = []
    index = {item["id"]: item for item in profile["experiences"]}
    for chosen in selection(cv, format_name, "experiences"):
        item = _lookup(index, chosen["id"], cv_id, "l’expérience")
        missions = [
            _lookup(item["missions"], mission, cv_id, f"la mission de {chosen['id']}") for mission in chosen["missions"]
        ]
        subs = chosen_sub_items(cv, format_name, "experiences", chosen["id"], item)
        experiences.append(
            {
                **{key: item[key] for key in ("poste", "entreprise", "contrat", "periode", "affichage", "description")},
                "missions": missions,
                **{field: _texts(subs[field]) for field in SUBLISTS["experiences"]},
            }
        )
    index = {item["id"]: item for item in profile["formations"]}
    formations = []
    for identifier in selection(cv, format_name, "formations"):
        item = _lookup(index, identifier, cv_id, "la formation")
        content = [item[key] for key in ("titre", "organisme", "periode", "detail")]
        subs = chosen_sub_items(cv, format_name, "formations", identifier, item)
        formations.append(
            dict(zip(("titre", "organisme", "periode", "detail"), content, strict=True))
            | {"visible": any(content)}
            | {field: _texts(subs[field]) for field in SUBLISTS["formations"]}
        )
    index = {item["id"]: item for item in profile["langues"]}
    langues = []
    for identifier in selection(cv, format_name, "langues"):
        item = _lookup(index, identifier, cv_id, "la langue")
        langues.append({"nom": item["nom"], "niveau": item["niveau"]})
    projets = []
    for identifier in selection(cv, format_name, "projets"):
        item = _lookup(profile["projets"], identifier, cv_id, "le projet")
        subs = chosen_sub_items(cv, format_name, "projets", identifier, item)
        technologies = _texts(subs["technologies"])
        # a list of technologies, once the project has one, takes the place of the free text (and a CV that chose
        # none of them prints none)
        stack = " · ".join(technologies) if item.get("technologies") else item["stack"]
        content = [item["nom"], item["type"], item["description"], stack]
        projets.append(
            {"nom": item["nom"], "type": item["type"], "description": item["description"], "stack": stack}
            | {"url": printable_address(item["url"]), "visible": not item[hide] and any(content)}
            | {field: _texts(subs[field]) for field in SUBLISTS["projets"] if field != "liens"}
            | {
                "liens": [
                    {"label": link["texte"], "url": printable_address(link["url"])}
                    for link in subs["liens"]
                    if str(link["texte"]).strip() or printable_address(link["url"])
                ]
            }
        )
    competences = []
    chips = selection(cv, format_name, "pastilles", {})
    for identifier in selection(cv, format_name, "competences"):
        item = _lookup(profile["competences"], identifier, cv_id, "le groupe de compétences")
        elements = item["elements"]
        if identifier in chips:  # this CV picked some of the chips of the group (else: all of them, in group order)
            index = {chip["id"]: chip for chip in elements}
            elements = [_lookup(index, chip, cv_id, f"la pastille de {identifier}") for chip in chips[identifier]]
        competences.append({"titre": item["titre"], "elements": [chip["texte"] for chip in elements]})
    listed = {
        key: _listed(profile, cv, format_name, key, label) for key, label in OPTIONAL_REFERENCES.items()
    }  # (the selection of a CV that lists them, otherwise all of them in profile order)
    language = str(cv.get("langue") or "fr")
    context: dict[str, Any] = {
        **{key: profile[key] for key in ("localisation", "disponibilite", "email", "telephone")},
        "github": printable_address(profile["github"]),
        **{key: cv[key] for key in ("titre", "accroche", "max_pages", "template")},
        "surtitre": str(cv.get("surtitre") or "").strip(),
        "nom": profile["nom"],
        "apparence": copy.deepcopy(cv.get("apparence", {})),
        "photo_id": _photo_id(profile, cv, format_name),
        "sections": list(cv["formats"][format_name]["rubriques"]),
        "langue": language,
        # French: only the titles the CV changed (the templates have the standard ones); another language: all of them
        "titres": custom_titles(cv)
        if language == "fr"
        else {**{s: default_title(s, language, layout) for s in SECTION_IDS}, **custom_titles(cv)},
        "liens": [
            {"label": link["label"], "url": printable_address(link["url"])}
            for link in selected_links(profile, cv, format_name)
            if not link[hide]
        ],
        "experiences": experiences,
        "competences": competences,
        "projets": projets,
        "formations": formations,
        "langues": langues,
        "certifications": [
            {key: item[key] for key in ("titre", "organisme", "date")}
            | {"url": item["url"].strip() if url_problem(item["url"]) is None else ""}
            | {
                "competences": _texts(
                    chosen_sub_items(cv, format_name, "certifications", item["id"], item)["competences"]
                )
            }
            for item in listed["certifications"]
            if any(item[key].strip() for key in ("titre", "organisme", "date"))
        ],
        "centres_interet": [item["texte"] for item in listed["centres_interet"] if item["texte"].strip()],
        "competences_transversales": [
            item["texte"] for item in listed["competences_transversales"] if item["texte"].strip()
        ],
        "complements": [
            {key: item[key] for key in ("titre", "texte")}
            for item in listed["complements"]
            if item["titre"].strip() or item["texte"].strip()
        ],
    }
    # a section that is switched on but has nothing to print (all its items hidden here) has no title either
    context["vides"] = [section for section in context["sections"] if section_is_empty(context, section)]
    return context


def section_is_empty(context: Mapping[str, Any], section: str) -> bool:
    """True when a section of a resolved CV (`resolve_composed`) has nothing to print."""
    if section == "profil":
        return not str(context["accroche"]).strip()
    if section == "competences":
        return not any(group["elements"] for group in context["competences"])
    if section == "projets":
        return not any(project["visible"] for project in context["projets"])
    if section == "formation":
        return not any(education["visible"] for education in context["formations"])
    return not context[section]  # experiences, languages and the extra sections: a list


def printed_sections(profile: Mapping[str, Any], cv: Mapping[str, Any], layout: str) -> list[str]:
    """The sections of a format that print something, hence a title: what the PDF checks must find."""
    context = resolve_composed(normalise_profile(profile), normalise_cv(cv), layout)
    return [section for section in context["sections"] if section not in context["vides"]]


# ------------------------------------------------------------------------------------------- propagate


def propagate(
    profile: Mapping[str, Any],
    cvs: Mapping[str, Mapping[str, Any]],
    previous: Mapping[str, Any] | None = None,
    langue: str | None = None,
) -> dict[str, dict]:
    """The CVs after an edit of the profile: a new dict of new dicts, `profile`, `cvs` and `previous` are untouched.

    `profile` is a composed profile or a library document (only the library keys are read). With `langue` only the CVs
    of that language follow it; a CV of another language is returned unchanged (its own library did not change). A CV
    without `langue` (the V2 facade) counts as being of that language.

    Call it after every profile edit (and before `validate`/`save_model`). V3 rule (ADR 0015): a CV only ever follows the
    profile by LOSING what no longer exists; it never gains anything on its own. Every list below is handled in the CV's
    shared lists and in each format's own list (`formats.<format>.<key>`) when the format has one:

    * Ids that are no longer in the profile are removed from every selection: experiences and their missions,
      `competences` (with their `pastilles`), `projets`, `formations`, `langues`, the chips of a group and the
      explicit lists of the optional kinds.
    * Nothing new is ever added to a selection: a new experience, mission, formation, language, skill group, chip,
      project or other item stays hidden until the user chooses it in the CV (the editor flags it as new). The order
      chosen in a CV is the CV's own: a new order of the profile does not reorder it.
    * Where "no list" means "everything" (the optional kinds of a CV, the chips of a group that has no entry in
      `pastilles`), a new item would show up by itself: with `previous` the list is written down first (what the CV
      showed before), so that the new item stays hidden. Without `previous` that case cannot be told apart and is left.
    * A profile that did not change gives CVs equal to the ones given (same bytes once saved).
    """
    result = copy.deepcopy({key: dict(cv) for key, cv in cvs.items()})

    def ids(source: Mapping[str, Any] | None, key: str) -> list[str] | None:
        if source is None:
            return None
        items = source.get(key)
        return list(items) if isinstance(items, dict) else [item["id"] for item in items or ()]

    missions = {item["id"]: list(item["missions"]) for item in profile["experiences"]}
    sub_ids = {
        key: {
            parent: {item["id"] for _, item in sub_items(holder, key)} for parent, holder in parent_items(profile, key)
        }
        for key in SUBLISTS
    }
    chip_ids = {
        group: {chip["id"] for chip in entry["elements"]} for group, entry in profile.get("competences", {}).items()
    }

    def hold_back(scope: dict[str, Any], top: bool) -> None:
        """Write down what a "shows everything" list showed before the profile gained items (see above)."""
        if previous is None:
            return
        for key in OPTIONAL_REFERENCES:
            now, before = ids(profile, key) or [], ids(previous, key) or []
            if top and key not in scope and set(now) - set(before):
                scope[key] = [identifier for identifier in before if identifier in now]
        old_groups = previous.get("competences") or {}
        grown = {
            group: [chip["id"] for chip in old_groups[group]["elements"] if chip["id"] in chip_ids[group]]
            for group in chip_ids
            if group in old_groups and chip_ids[group] - {chip["id"] for chip in old_groups[group]["elements"]}
        }
        if grown and (top or "pastilles" in scope):
            chosen = scope.setdefault("pastilles", {})
            for group, kept in grown.items():
                chosen.setdefault(group, kept)

    def follow(scope: dict[str, Any], top: bool = False) -> None:
        """One selection holder: a CV file (which has every required list) or the format part of it."""
        hold_back(scope, top)
        if "experiences" in scope:
            entries = {entry["id"]: entry for entry in scope["experiences"] if entry["id"] in missions}
            for entry in entries.values():
                entry["missions"] = [mission for mission in entry["missions"] if mission in missions[entry["id"]]]
            scope["experiences"] = list(entries.values())
        for key in ("formations", "langues", "competences", "projets", *OPTIONAL_REFERENCES):
            if key in scope:
                known = set(ids(profile, key) or ())
                scope[key] = [identifier for identifier in scope[key] if identifier in known]
        if "liens" in scope and "liens" in profile:  # (a library document has none; never held back: a new link shows)
            known = set(ids(profile, "liens") or ())
            scope["liens"] = [identifier for identifier in scope["liens"] if identifier in known]
        if "pastilles" in scope:
            scope["pastilles"] = {
                group: [chip for chip in chips if chip in chip_ids[group]]
                for group, chips in scope["pastilles"].items()
                if group in chip_ids
            }
        for key, selection_key in SUBLIST_SELECTIONS.items():  # sub-items that left the library, or their parent
            if isinstance(scope.get(selection_key), dict):
                scope[selection_key] = {
                    parent: [child for child in children if child in sub_ids[key][parent]]
                    for parent, children in scope[selection_key].items()
                    if parent in sub_ids[key]
                }

    from . import overrides  # here: `overrides` needs `itemkinds`, which needs this module

    for cv in result.values():
        if langue is not None and cv.get("langue") not in (None, "", langue):
            continue
        follow(cv, True)
        for layout in FORMATS:
            follow(cv["formats"][layout])
        overrides.prune(cv, profile)  # a reworded item that left the library takes its rewording with it
    return result
