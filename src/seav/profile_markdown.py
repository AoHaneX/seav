"""The Markdown template of the profile: grammar, generator and tolerant parser (pure, no Qt, no network).

The template is filled by the user with any AI chat and read back here (ADR 0011). The *draft* is the shape both
directions share: the profile without ids (lists of plain dicts, skill groups as a list, missions and chips as strings).

Grammar, one rule per line:

* ``## Section`` opens a section, ``### Title`` opens an item (title = the main field of the item);
* ``Label : value`` is a field, one line each; a value goes on with lines indented by four spaces;
* ``- text`` is a list entry (missions, skills, interests); languages may be ``- Anglais : B2``;
* a fenced block ```` ```exemple ```` is skipped; anything before the first section is ignored.

The parser never raises and never guesses silently: what it cannot place is reported with its line number.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import content_languages, model

MAX_BYTES = 1_000_000
SHORT_LIMIT = 200
LONG_LIMIT = 2000
MAX_ITEMS = 200
MAX_NOTES = 100  # lines kept per kind of note in the report; the rest is only counted
DEFAULT_NAME = "Modele-profil-SeaV.md"
CONFIRM = "à confirmer"
BLANK = "[à compléter]"  # what an empty entry of the template says: read back as nothing
INDENT = "    "
IDENTITY = "identite"
IDENTITY_KEYS = ("nom", "localisation", "email", "telephone", "disponibilite", "github")


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    aliases: tuple[str, ...] = ()
    kind: str = "text"  # text | long | url | strict_url | email | list
    example: str = ""


@dataclass(frozen=True)
class Section:
    key: str  # key of the draft (and of the profile)
    title: str  # as the template writes it
    aliases: tuple[str, ...]
    layout: str  # fields (identity) | blocks | bullets | languages (blocks, or one "- Name : level" line each)
    hint: str
    title_field: Field | None = None  # the field the ### heading holds
    fields: tuple[Field, ...] = ()


SECTIONS: tuple[Section, ...] = (
    Section(
        IDENTITY,
        "Identité et contacts",
        ("identite", "contacts", "coordonnees", "informations personnelles", "etat civil", "profil"),
        "fields",
        "Une ligne par champ. Laisse vide ce que tu ne sais pas.",
        fields=(
            Field("nom", "Nom", ("nom et prenom", "nom complet", "prenom nom", "prenom et nom")),
            Field("localisation", "Localisation", ("ville", "lieu", "localite")),
            Field("email", "E-mail", ("email", "mail", "courriel", "adresse e mail", "adresse email"), "email"),
            Field("telephone", "Téléphone", ("tel", "portable", "mobile", "numero de telephone")),
            Field("disponibilite", "Disponibilité", ("disponible", "date de disponibilite")),
            Field("github", "GitHub", ("git hub", "profil github", "lien github"), "url"),
        ),
    ),
    Section(
        "liens",
        "Liens",
        ("lien", "liens web", "sites", "reseaux", "liens utiles"),
        "blocks",
        "Un bloc par lien : le titre du bloc est le nom du lien (Portfolio, LinkedIn…), puis son adresse https://.",
        Field("label", "Nom"),
        (Field("url", "Adresse", ("url", "lien", "site", "adresse web"), "url"),),
    ),
    Section(
        "experiences",
        "Expériences",
        ("experience", "experiences professionnelles", "experience professionnelle", "parcours professionnel"),
        "blocks",
        "Un bloc par expérience : le titre du bloc est le poste. Une puce « - » par mission.",
        Field("poste", "Poste"),
        (
            Field("entreprise", "Entreprise", ("employeur", "societe", "organisation", "structure")),
            Field("contrat", "Contrat", ("type de contrat",)),
            Field("periode", "Période", ("dates", "date", "duree", "periodes")),
            Field("affichage", "Affichage", ("presentation",)),
            Field("description", "Description", ("resume",), "long"),
            Field("missions", "Missions", ("mission", "taches", "realisations"), "list"),
        ),
    ),
    Section(
        "formations",
        "Formations",
        ("formation", "etudes", "parcours scolaire", "diplomes", "formation et diplomes", "education"),
        "blocks",
        "Un bloc par formation : le titre du bloc est le diplôme ou la formation.",
        Field("titre", "Titre"),
        (
            Field("organisme", "Organisme", ("etablissement", "ecole", "universite", "lieu")),
            Field("periode", "Période", ("dates", "date", "annee", "periodes")),
            Field("detail", "Détail", ("details", "description", "mention"), "long"),
        ),
    ),
    Section(
        "competences",
        "Compétences",
        ("competence", "competences techniques", "competences cles", "skills", "technologies"),
        "blocks",
        "Un bloc par catégorie : le titre du bloc est la catégorie, puis une puce « - » par compétence.",
        Field("titre", "Catégorie"),
        (
            Field(
                "elements", "Éléments", ("elements", "competences", "items", "liste", "outils", "technologies"), "list"
            ),
        ),
    ),
    Section(
        "langues",
        "Langues",
        ("langue", "langues parlees", "langues vivantes"),
        "languages",
        "Une ligne par langue : « - Anglais : B2 » (niveau libre : A1 à C2, courant, langue maternelle…).",
        Field("nom", "Langue"),
        (Field("niveau", "Niveau", ("niveaux",)),),
    ),
    Section(
        "projets",
        "Projets",
        ("projet", "realisations personnelles", "projets personnels"),
        "blocks",
        "Un bloc par projet : le titre du bloc est le nom du projet.",
        Field("nom", "Nom"),
        (
            Field("type", "Type", ("genre", "categorie")),
            Field("description", "Description", ("resume", "detail"), "long"),
            Field("stack", "Stack", ("technologies", "outils", "technos")),
            Field("url", "Adresse", ("url", "lien", "site", "adresse web"), "url"),
        ),
    ),
    Section(
        "certifications",
        "Certifications",
        ("certification", "certificats", "certificat", "attestations"),
        "blocks",
        "Un bloc par certification. L’adresse doit commencer par https:// ou http://.",
        Field("titre", "Titre"),
        (
            Field("organisme", "Organisme", ("emetteur", "delivree par", "etablissement")),
            Field("date", "Date", ("annee", "obtenue en", "periode")),
            Field("url", "Adresse", ("url", "lien", "verification"), "strict_url"),
        ),
    ),
    Section(
        "centres_interet",
        "Centres d’intérêt",
        ("centre d interet", "centres d interet", "interets", "interet", "loisirs", "hobbies", "passions"),
        "bullets",
        "Une puce « - » par centre d’intérêt.",
    ),
    Section(
        "competences_transversales",
        "Compétences transversales",
        ("competence transversale", "soft skills", "savoir etre", "qualites", "competences comportementales"),
        "bullets",
        "Une puce « - » par compétence transversale.",
    ),
    Section(
        "complements",
        "Informations complémentaires",
        ("information complementaire", "informations complementaires", "complements", "autres informations", "divers"),
        "blocks",
        "Un bloc par information (permis, mobilité, bénévolat…) : le titre du bloc, puis son texte.",
        Field("titre", "Titre"),
        (Field("texte", "Texte", ("description", "detail", "details", "contenu"), "long"),),
    ),
)
SECTION_BY_KEY = {section.key: section for section in SECTIONS}

_EXAMPLE_DRAFT: dict[str, Any] = {
    "nom": "Camille Exemple",
    "localisation": "Ville Exemple",
    "email": "camille@example.com",
    "telephone": "06 00 00 00 00",
    "disponibilite": "Disponible dès septembre",
    "github": "https://github.com/exemple",
    "liens": [{"label": "Portfolio", "url": "https://example.com/portfolio"}],
    "experiences": [
        {
            "poste": "Assistant développeur",
            "entreprise": "Entreprise Exemple",
            "contrat": "Stage",
            "periode": "Avril – juin 2026",
            "affichage": "missions",
            "description": "",
            "missions": ["Écriture de scripts d’automatisation", "Correction d’anomalies simples"],
        }
    ],
    "formations": [
        {"titre": "BUT Informatique", "organisme": "IUT Exemple", "periode": "2025 – 2028", "detail": "Programmation"}
    ],
    "competences": [{"titre": "Langages", "elements": ["Python", "SQL"]}],
    "langues": [{"nom": "Anglais", "niveau": "B2"}],
    "projets": [
        {
            "nom": "Petit jeu",
            "type": "Projet personnel",
            "description": "Un jeu de cartes en ligne de commande.",
            "stack": "Python",
            "url": "https://example.com/jeu",
        }
    ],
    "certifications": [
        {"titre": "Certificat Exemple", "organisme": "Organisme Exemple", "date": "2026", "url": "https://example.com"}
    ],
    "centres_interet": ["Randonnée"],
    "competences_transversales": ["Travail en équipe"],
    "complements": [{"titre": "Permis", "texte": "Permis B"}],
}

# ----------------------------------------------------------------------------------------------- helpers


def fold(text: str) -> str:
    """Letters and digits only, lowercase, no accents: how labels and headings are compared."""
    text = unicodedata.normalize("NFKD", text.replace("’", "'").replace("œ", "oe").replace("Œ", "oe"))
    text = "".join(char for char in text if not unicodedata.combining(char)).casefold()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def empty_draft() -> dict[str, Any]:
    draft: dict[str, Any] = {key: "" for key in IDENTITY_KEYS}
    for section in SECTIONS[1:]:
        draft[section.key] = []
    return draft


def default_display(item: dict[str, Any]) -> str:
    """What an experience without an explicit « Affichage » line is shown as."""
    return "description" if item.get("description") and not item.get("missions") else "missions"


def draft_of(profile: Any) -> dict[str, Any]:
    """The draft (what the template can hold) of a profile of the model."""
    data = model.normalise_profile(profile)

    def pick(item: Any, keys: tuple[str, ...]) -> dict[str, str]:
        return {key: str(item.get(key) or "").strip() for key in keys}

    draft: dict[str, Any] = {key: str(data[key] or "").strip() for key in IDENTITY_KEYS}
    for section in SECTIONS[1:]:
        key = section.key
        keys = tuple(f.key for f in section.fields if f.kind != "list") if section.title_field else ()
        if section.title_field:
            keys = (section.title_field.key, *keys)
        if key == "experiences":
            draft[key] = [
                {
                    **pick(item, ("poste", "entreprise", "contrat", "periode", "affichage", "description")),
                    "missions": [str(text).strip() for text in item["missions"].values() if str(text).strip()],
                }
                for item in data[key]
            ]
        elif key == "competences":
            draft[key] = [
                {"titre": str(group["titre"]).strip(), "elements": [str(c["texte"]).strip() for c in group["elements"]]}
                for group in data[key].values()
            ]
        elif key == "projets":
            draft[key] = [pick(item, keys) for item in data[key].values()]
        elif section.layout == "bullets":
            draft[key] = [str(item["texte"]).strip() for item in data[key]]
        else:
            draft[key] = [pick(item, keys) for item in data[key]]
    return draft


# ------------------------------------------------------------------------------------------- generator


def _value_lines(label: str, value: str) -> list[str]:
    parts = [part.strip() for part in value.splitlines() if part.strip()] or [""]
    return [f"{label} : {parts[0]}".rstrip(), *(INDENT + part for part in parts[1:])]


def _bullet(text: str) -> list[str]:
    parts = [part.strip() for part in text.splitlines() if part.strip()] or [BLANK]
    return [f"- {parts[0]}", *(INDENT + part for part in parts[1:])]


def _block(section: Section, item: dict[str, Any] | None) -> list[str]:
    """One item of a blocks section; `item` None is an empty block to copy."""
    if section.title_field is None:
        return []
    item = item or {}
    title = " ".join(str(item.get(section.title_field.key) or f"[{section.title_field.label}]").split())
    lines = [f"### {title}"]
    for fld in section.fields:
        if fld.kind == "list":
            lines.append(f"{fld.label} :")
            entries = item.get(fld.key) or [""]
            for entry in entries:
                lines.extend(_bullet(entry))
            continue
        value = str(item.get(fld.key) or "")
        if fld.key == "affichage":
            if not item or value == default_display(item):
                continue
        lines.extend(_value_lines(fld.label, value))
    return lines


def _language_lines(section: Section, items: list[dict[str, Any]], with_empty: bool) -> list[str]:
    lines: list[str] = []
    for item in items:
        name, level = item["nom"], item["niveau"]
        if ":" in name or "\n" in name or "\n" in level:  # not expressible on one line: a block
            lines += ["### " + " ".join(name.split()), *_value_lines("Niveau", level), ""]
        else:
            lines.append(f"- {name} : {level}".rstrip())
    if with_empty:
        lines.append(f"- {BLANK}")
    return lines


def render_section(section: Section, draft: dict[str, Any], *, example: dict[str, Any] | None = None) -> list[str]:
    """Lines of one section; `example` (a draft) adds the fenced example, otherwise an empty block ends the section."""
    lines = [f"## {section.title}", "", f"<!-- {section.hint} -->", ""]
    if example is not None:
        lines += ["```exemple", *_section_body(section, example, with_empty=False), "```", ""]
    lines += _section_body(section, draft, with_empty=True)
    return [*lines, ""]


def _section_body(section: Section, draft: dict[str, Any], with_empty: bool) -> list[str]:
    if section.key == IDENTITY:
        return [line for fld in section.fields for line in _value_lines(fld.label, str(draft.get(fld.key) or ""))]
    items = draft.get(section.key) or []
    if section.layout == "bullets":
        return [line for text in items for line in _bullet(text)] + ([f"- {BLANK}"] if with_empty else [])
    if section.layout == "languages":
        return _language_lines(section, items, with_empty)
    lines: list[str] = []
    for item in items:
        lines += [*_block(section, item), ""]
    if with_empty:
        lines += _block(section, None)
    return lines


INSTRUCTIONS = """\
# Modèle de profil SeaV

## Consignes pour ton assistant IA (à lire d’abord)

Je te donne ci-dessous un fichier à remplir avec les informations de mon CV. Merci de respecter ces règles :

1. Remplis ce fichier UNIQUEMENT avec les informations que je te donne dans cette conversation.
2. N’invente JAMAIS un diplôme, une date, un employeur, un chiffre, un lien ou une compétence.
3. Si une information manque, laisse le champ vide ou écris « à confirmer ».
4. Garde exactement les titres (## et ###), les noms de champs (avant « : ») et leur ordre. N’ajoute aucune section.
5. Un élément = un bloc qui commence par « ### ». Une puce « - » par mission, par compétence ou par intérêt.
6. Les adresses commencent par https:// ou http://. N’écris aucune balise HTML.
7. Réponds avec le fichier complet dans un seul bloc de code, sans texte autour.

Rappel du format : « ## » ouvre une section, « ### » ouvre un élément, « Champ : valeur » tient sur une ligne (la
suite d’une valeur longue est décalée de quatre espaces), « - » ouvre une entrée de liste. Les blocs « exemple » et
les blocs vides entre crochets sont ignorés : tu peux les supprimer ou les laisser.

Mes informations : (colle ici ton CV actuel, tes notes ou réponds aux questions de ton assistant)

"""


def template(profile: Any | None = None) -> str:
    """The template file: empty, or filled with `profile` (the current profile) so that an AI can complete it."""
    draft = draft_of(profile) if profile is not None else empty_draft()
    lines = [INSTRUCTIONS]
    for section in SECTIONS:
        lines += render_section(section, draft, example={**empty_draft(), **_EXAMPLE_DRAFT})
    return "\n".join(lines).rstrip() + "\n"


TRANSLATION_MARK = "seav:traduction"
TRANSLATION_VERSION = 1
LEGACY_TRANSLATION_MARK = "atelier-cv:traduction"  # the mark of files written before the application became SeaV
_TRANSLATION = re.compile(
    r"<!--\s*(?:"
    + re.escape(TRANSLATION_MARK)
    + "|"
    + re.escape(LEGACY_TRANSLATION_MARK)
    + r")\s+(?P<body>[^>]*?)\s*-->",
    re.IGNORECASE,
)
_TRANSLATION_FIELD = re.compile(r"([a-z]+)=([A-Za-z0-9-]*)")


def translation_header(target: tuple[str, str], source: tuple[str, str]) -> str:
    """The header block of a translation template: a one-line mark the reader validates, then the instructions.

    `target` and `source` are (code, name). Minimal on purpose (the multilingual import of E7 will refine it).
    """
    (target_code, target_name), (source_code, source_name) = target, source
    return "\n".join(
        [
            "## Traduction demandée",
            "",
            f"<!-- {TRANSLATION_MARK} version={TRANSLATION_VERSION} cible={target_code} source={source_code} -->",
            "",
            f"Langue cible : {target_name} ({target_code}). Langue source : {source_name} ({source_code}).",
            "",
            f"Ce fichier contient mon profil rédigé en {source_name} ({source_code}). Traduis tous les textes en "
            f"{target_name} ({target_code}), en plus des règles ci-dessus :",
            "",
            "1. Traduis uniquement les textes : ne change ni les titres (## et ###), ni les noms de champs, ni la "
            "structure, ni l’ordre.",
            "2. N’invente rien. Si tu n’es pas sûr d’une traduction, laisse le texte d’origine ou écris « à confirmer ».",
            "3. Ne traduis pas les noms propres (personnes, entreprises, produits, technologies), ni les adresses "
            "(https://…), ni les chiffres et les dates.",
            "4. Garde telle quelle la ligne de commentaire « seav:traduction » ci-dessus : elle sert à vérifier la langue "
            "à l’import.",
            "",
            "",
        ]
    )


def translation_template(profile: Any, target: tuple[str, str], source: tuple[str, str]) -> str:
    """The template filled with `profile` (the SOURCE library, composed) and the header of a translation."""
    instructions = INSTRUCTIONS.split("Mes informations :")[0]
    lines = [instructions, translation_header(target, source)]
    draft = draft_of(profile)
    for section in SECTIONS:
        lines += render_section(section, draft, example={**empty_draft(), **_EXAMPLE_DRAFT})
    return "\n".join(lines).rstrip() + "\n"


def read_translation_header(text: str) -> tuple[str, str, list[str]]:
    """(declared target code, declared source code, problems) of the header mark; ('', '', []) when there is none."""
    marks = _TRANSLATION.findall(text)
    if not marks:
        return "", "", []
    problems: list[str] = []
    parsed = []
    for body in marks:
        fields = dict(_TRANSLATION_FIELD.findall(body))
        valid = (
            fields.get("version") == str(TRANSLATION_VERSION)
            and content_languages.well_formed(fields.get("cible"))
            and content_languages.well_formed(fields.get("source"))
        )
        if valid:
            parsed.append((fields["cible"], fields["source"]))
        else:
            problems.append("l’en-tête de traduction n’est pas lisible (version, cible ou source) : il est ignoré.")
    if len(set(parsed)) > 1:
        return "", "", ["l’en-tête de traduction apparaît avec des langues différentes : il est ignoré."]
    return (*parsed[0], problems) if parsed else ("", "", problems)


def free_path(path: Path) -> Path:
    """`path`, or the next free « name (2).ext » : an existing file is never reused."""
    candidate, number = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({number}){path.suffix}")
        number += 1
    return candidate


def write_template(path: Path, text: str) -> Path:
    """Write `text` in a new file (UTF-8) at `path` or the next free name; never over an existing file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    while True:
        target = free_path(path)
        try:
            with open(target, "x", encoding="utf-8", newline="\n") as handle:  # "x": refuses an existing file
                handle.write(text)
        except FileExistsError:
            continue  # taken between the check and the creation: take the next name
        return target


# ----------------------------------------------------------------------------------------------- report


@dataclass(frozen=True)
class Note:
    line: int
    text: str

    def __str__(self) -> str:
        return f"Ligne {self.line} : {self.text}" if self.line else self.text


@dataclass
class Report:
    errors: list[Note] = field(default_factory=list)  # what could not be used: skipped, said with its line
    warnings: list[Note] = field(default_factory=list)  # what was used with a reservation
    ignored: list[Note] = field(default_factory=list)  # lines that belong to nothing
    overflow: dict[str, int] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)  # section key -> items read
    empty_blocks: int = 0
    empty_fields: int = 0
    to_confirm: list[str] = field(default_factory=list)
    sections_found: list[str] = field(default_factory=list)
    controls_removed: int = 0

    @property
    def clean(self) -> bool:
        return not (self.errors or self.warnings or self.ignored)

    def add(self, kind: str, line: int, text: str) -> None:
        notes: list[Note] = getattr(self, kind)
        if len(notes) < MAX_NOTES:
            notes.append(Note(line, text))
        else:
            self.overflow[kind] = self.overflow.get(kind, 0) + 1

    def lines(self) -> list[str]:
        """The report as French lines for the screen."""
        read = [f"{SECTION_BY_KEY[key].title} : {number}" for key, number in self.counts.items() if number]
        out = ["Lu dans le fichier : " + ("; ".join(read) if read else "rien d’exploitable") + "."]
        missing = [section.title for section in SECTIONS if section.key not in self.sections_found]
        if missing:
            out.append("Sections absentes du fichier (laissées telles quelles) : " + ", ".join(missing) + ".")
        if self.empty_blocks:
            out.append(f"{self.empty_blocks} bloc(s) vide(s) non remplis : ignorés.")
        if self.empty_fields:
            out.append(f"{self.empty_fields} champ(s) laissé(s) vide(s) dans les éléments lus.")
        if self.to_confirm:
            out.append("À confirmer par vous :")
            out += [f"  {text}" for text in self.to_confirm]
        for title, kind in (
            ("Erreurs (lignes non utilisées)", "errors"),
            ("Réserves", "warnings"),
            ("Lignes ignorées", "ignored"),
        ):
            notes: list[Note] = getattr(self, kind)
            if notes:
                out.append(f"{title} :")
                out += [f"  {note}" for note in notes]
                if self.overflow.get(kind):
                    out.append(f"  … et {self.overflow[kind]} autre(s).")
        return out


@dataclass
class ParseResult:
    draft: dict[str, Any]
    report: Report
    flags: dict[str, dict[int, list[str]]]  # section key -> item index -> fields « à confirmer » (identity: index 0)
    declared_target: str = ""  # the language code a translation template says it is for ("" when there is no header)
    declared_source: str = ""

    @property
    def importable(self) -> bool:
        return any(self.report.counts.values())


# ------------------------------------------------------------------------------------------------ parser

_CONTROL = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]"
)
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.*?)(?:\s+#+)?\s*$")
_FENCE = re.compile(r"^\s*(```+|~~~+)\s*(.*)$")
_RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
_LABEL = re.compile(
    r"^(?P<bullet>[-*+•]\s+)?(?:\*\*|__)?\s*(?P<label>[^:：*_\[\]<>()]{1,40}?)\s*(?:\*\*|__)?\s*[:：]\s*"
    r"(?:\*\*|__)?\s*(?P<value>.*)$"
)
_BULLET = re.compile(r"^(?:[-*+•]|\d{1,2}[.)])(?:\s+(?P<text>.*))?$")
_BULLET_MARK = re.compile(r"^(?:[-*+•]|\d{1,2}[.)])\s*")
_DASH_SPLIT = re.compile(r"\s[—–‑−-]\s")
_PLACEHOLDERS = {
    "",
    "...",
    "…",
    "-",
    "—",
    "–",
    "n/a",
    "n a",
    "na",
    "a completer",
    "a remplir",
    "non renseigne",
    "vide",
    "tbd",
    "xxx",
    "?",
}
_BRACKETED = re.compile(r"^(?:\[[^\[\]]*\]|<[^<>]*>)$")
_ALL_CONFIRM = re.compile(r"[\[<(]?\s*a confirmer\s*[\]>)]?\s*[.!]?")
_LINK = re.compile(r"^\[(?P<text>[^\]]*)\]\((?P<url>[^)\s]*)\)$")
_AUTOLINK = re.compile(r"^<(?:https?://|mailto:)[^<>]*>$", re.IGNORECASE)
_WRAPS = (("“", "”"), ("«", "»"), ('"', '"'), ("„", "“"), ("‘", "’"), ("**", "**"), ("__", "__"))
_SCHEME = re.compile(r"https?://", re.IGNORECASE)


class _Parser:
    def __init__(self) -> None:
        self.report = Report()
        self.draft = empty_draft()
        self.flags: dict[str, dict[int, list[str]]] = {}
        self.section: Section | None = None
        self.skipping = False  # inside an unknown section: its lines are not read
        self.item: dict[str, Any] | None = None  # the open block (the draft itself for the identity)
        self.item_line = 0
        self.item_flags: list[str] = []
        self.cont: tuple[str, str] | None = None  # where a continuation line goes: field | list | bullet | language
        self.seen: set[str] = set()

    # -- notes
    def error(self, line: int, text: str) -> None:
        self.report.add("errors", line, text)

    def warn(self, line: int, text: str) -> None:
        self.report.add("warnings", line, text)

    def ignore(self, line: int, text: str) -> None:
        shown = text[:60] + "…" if len(text) > 60 else text
        self.report.add("ignored", line, f"ignorée : « {shown} »")

    # -- values
    def clean(self, raw: str, fld: Field | None, line: int, limit: int | None = None) -> tuple[str, bool]:
        """(text, flagged « à confirmer »). Empty for a placeholder, an unusable address, or a whole « à confirmer »."""
        kind = fld.kind if fld else "text"
        value = raw.strip()
        if match := _LINK.match(value):
            value = match["url"] if kind in ("url", "strict_url") else match["text"]
        elif _AUTOLINK.match(value):
            value = value[1:-1]
        if kind == "email":
            value = re.sub(r"^mailto:", "", value, flags=re.IGNORECASE)
        for opening, closing in _WRAPS:
            if len(value) > len(opening) + len(closing) and value.startswith(opening) and value.endswith(closing):
                value = value[len(opening) : len(value) - len(closing)].strip()
        folded = fold(value)
        if "a confirmer" in folded:
            return ("" if _ALL_CONFIRM.fullmatch(folded) else value), True
        if folded in _PLACEHOLDERS or _BRACKETED.match(value):
            return "", False
        value = re.sub(r"[ \t]+", " ", value)
        if kind in ("url", "strict_url"):
            reason = model.url_problem(value) if kind == "strict_url" else model.address_problem(value)
            if reason:
                self.error(line, f"adresse refusée (la valeur est ignorée) : {reason}")
                return "", False
            if not _SCHEME.match(value):
                self.warn(line, f"l’adresse « {value} » ne commence pas par https:// : à vérifier.")
        if kind == "email" and "@" not in value:
            self.warn(line, f"l’adresse e-mail « {value} » ne contient pas de @ : à vérifier.")
        limit = limit or (LONG_LIMIT if kind == "long" else SHORT_LIMIT)
        if len(value) > limit:
            self.warn(line, f"texte trop long ({len(value)} caractères) : coupé à {limit}.")
            value = value[:limit].rstrip()
        return value, False

    # -- items
    def close_item(self) -> None:
        section, item, flags = self.section, self.item, self.item_flags
        self.item, self.item_flags, self.cont = None, [], None
        if section is None or item is None:
            return
        if section.key == IDENTITY:
            if flags:
                self.flags[IDENTITY] = {0: flags}
                self.report.to_confirm.append(f"{section.title} : {', '.join(flags)}")
            return
        if section.title_field is None:
            return
        title_key = section.title_field.key
        if section.key == "experiences" and not item["entreprise"]:
            parts = _DASH_SPLIT.split(item["poste"], 1)
            if len(parts) == 2:
                item["poste"], item["entreprise"] = parts[0].strip(), parts[1].strip()
                self.warn(
                    self.item_line,
                    f"le titre a été coupé en poste « {parts[0].strip()} » et entreprise « {parts[1].strip()} ».",
                )
        if not item[title_key]:
            if any(value for key, value in item.items() if key != title_key):
                label = section.title_field.label
                self.error(self.item_line, f"bloc sans titre ({label}) : ignoré.")
            else:
                self.report.empty_blocks += 1
            return
        if section.key == "liens" and not item["url"]:
            self.error(self.item_line, f"lien « {item[title_key]} » sans adresse valide : ignoré.")
            return
        if section.key == "langues" and not item["niveau"]:
            self.warn(
                self.item_line, f"la langue « {item['nom']} » n’a pas de niveau : à compléter avant d’enregistrer."
            )
        if section.key == "experiences":
            item["affichage"] = item.pop("_explicit") or default_display(item)
        self.add(section, item, flags, self.item_line)

    def add(self, section: Section, item: Any, flags: list[str], line: int) -> None:
        items = self.draft[section.key]
        if len(items) >= MAX_ITEMS:
            self.warn(line, f"plus de {MAX_ITEMS} éléments dans « {section.title} » : le reste est ignoré.")
            return
        if isinstance(item, dict) and section.title_field:
            skip = {section.title_field.key, "affichage"}
            self.report.empty_fields += sum(
                1 for k, v in item.items() if not v and k not in skip and not isinstance(v, list)
            )
        if flags:
            self.flags.setdefault(section.key, {})[len(items)] = flags
            label = item if isinstance(item, str) else item[section.title_field.key if section.title_field else ""]
            self.report.to_confirm.append(f"{section.title} : « {label} » — {', '.join(flags)}")
        items.append(item)

    def new_item(self, section: Section, title: str, line: int) -> None:
        self.close_item()
        if section.title_field is None:
            return
        self.item_line = line
        value, flagged = self.clean(title, section.title_field, line)
        item: dict[str, Any] = {section.title_field.key: value}
        item.update({fld.key: ([] if fld.kind == "list" else "") for fld in section.fields})
        if section.key == "experiences":
            item["_explicit"] = ""
        self.item = item
        self.item_flags = [section.title_field.label] if flagged else []

    def heading(self, level: int, raw: str, line: int) -> None:
        title = re.sub(r"^(\*\*|__)(.*)\1$", r"\2", raw.strip().rstrip(":").strip()).strip("`").strip()
        wanted = fold(re.sub(r"^\d+\s*[.)]\s+", "", title))
        found = next((s for s in SECTIONS if wanted == fold(s.title) or wanted in s.aliases), None)
        if found and level <= 2:
            self.close_item()
            self.skipping = False
            self.section = found
            if found.key in self.seen:
                self.warn(line, f"la section « {found.title} » apparaît deux fois : les deux sont lues.")
            self.seen.add(found.key)
            self.report.sections_found.append(found.key)
            if found.key == IDENTITY:
                self.item = self.draft
            return
        if level <= 2:
            self.close_item()
            if self.seen:  # before the first section the headings are the title and the instructions
                self.error(line, f"section inconnue « {title} » : ses lignes sont ignorées.")
                self.skipping = True
                self.section = None
            return
        if self.skipping or self.section is None:
            return
        if self.section.layout in ("blocks", "languages"):
            self.new_item(self.section, title, line)
        else:
            self.error(line, f"un bloc « ### » n’a pas sa place dans « {self.section.title} » : ignoré.")

    def known(self, section: Section, label: str) -> Field | None:
        wanted = fold(label)
        for fld in section.fields:
            if wanted == fold(fld.label) or wanted in fld.aliases:
                return fld
        title = section.title_field
        if title and section.layout != "fields" and wanted in (fold(title.label), fold(title.key)):
            return title
        return None

    def set_field(self, section: Section, fld: Field, raw: str, line: int) -> None:
        item = self.item
        if item is None:
            self.error(line, f"« {fld.label} » est hors d’un bloc « ### » : ligne ignorée.")
            return
        if fld.kind == "list":
            self.cont = ("list", fld.key)
            if raw.strip():
                self.add_entries(fld, raw, line, inline=True)
            return
        if fld.key == "affichage":
            word = fold(raw)
            value = (
                "description"
                if word.startswith("description")
                else "missions"
                if word.startswith(("mission", "liste"))
                else ""
            )
            if raw.strip() and not value:
                self.warn(line, f"« Affichage » doit valoir missions ou description (« {raw.strip()} ») : ignoré.")
            item["_explicit"] = value
            return
        value, flagged = self.clean(raw, fld, line)
        if flagged:
            self.item_flags.append(fld.label)
        self.cont = ("field", fld.key)
        if item.get(fld.key) and value and value != item[fld.key]:
            if section.title_field and fld.key == section.title_field.key:
                self.warn(line, f"le titre du bloc est « {item[fld.key]} » : la ligne « {fld.label} » est ignorée.")
            else:
                self.warn(line, f"le champ « {fld.label} » est écrit deux fois : le premier est gardé.")
        elif not item.get(fld.key):
            item[fld.key] = value

    def add_entries(self, fld: Field, raw: str, line: int, inline: bool = False) -> None:
        item = self.item
        if item is None:
            return
        parts = re.split(r"\s*[;,]\s*", raw) if inline and fld.key == "elements" else [raw]
        for part in parts:
            value, flagged = self.clean(part, None, line, LONG_LIMIT if fld.key == "missions" else SHORT_LIMIT)
            if flagged:
                self.item_flags.append(fld.label)
            if value and len(item[fld.key]) < MAX_ITEMS:
                item[fld.key].append(value)
        self.cont = ("list", fld.key)

    def language(self, text: str, line: int) -> None:
        name, level = text, ""
        if match := _LABEL.match(text):
            name, level = match["label"], match["value"]
        elif len(parts := _DASH_SPLIT.split(text, 1)) == 2:
            name, level = parts
        elif match := re.match(r"^(.*?)\s*\((.*)\)$", text):
            name, level = match.group(1), match.group(2)
        name_value, name_flag = self.clean(name, None, line)
        level_value, level_flag = self.clean(level, None, line)
        if not name_value:
            self.report.empty_blocks += 1
            return
        if not level_value:
            self.warn(line, f"la langue « {name_value} » n’a pas de niveau : à compléter avant d’enregistrer.")
        flags = [label for label, flagged in (("Langue", name_flag), ("Niveau", level_flag)) if flagged]
        self.add(SECTION_BY_KEY["langues"], {"nom": name_value, "niveau": level_value}, flags, line)
        self.cont = ("language", "")

    def continuation(self, text: str, indented: bool, line: int) -> bool:
        kind, key = self.cont or ("", "")
        section, item = self.section, self.item
        if kind == "field" and item is not None:
            item[key] = (item[key] + "\n" + text).strip()
            long_value = len(item[key]) > LONG_LIMIT
            item[key] = item[key][:LONG_LIMIT]
        elif kind == "list" and item is not None and item.get(key):
            item[key][-1] += "\n" + text
            long_value = len(item[key][-1]) > LONG_LIMIT
            item[key][-1] = item[key][-1][:LONG_LIMIT]
        elif kind == "bullet" and section is not None and self.draft[section.key]:
            self.draft[section.key][-1] += "\n" + text
            long_value = False
        elif kind == "language" and self.draft["langues"]:
            last = self.draft["langues"][-1]
            last["niveau"] = (last["niveau"] + " " + text).strip()
            long_value = False
        else:
            return False
        if not indented:
            self.warn(line, f"texte rattaché à la ligne précédente : « {text[:40]}{'…' if len(text) > 40 else ''} ».")
        if long_value:
            self.warn(line, f"texte trop long : coupé à {LONG_LIMIT} caractères.")
        return True

    def bullet(self, section: Section, text: str, line: int) -> None:
        if section.layout == "bullets":
            value, flagged = self.clean(text, None, line)
            if value:
                self.add(section, value, ["texte"] if flagged else [], line)
            elif flagged:
                self.report.to_confirm.append(f"{section.title} : une ligne « à confirmer » n’a pas été importée")
            self.cont = ("bullet", "")
        elif section.layout == "languages":
            self.close_item()  # a compact line ends the block above it
            self.language(text, line)
        elif self.item is not None and (lst := next((f for f in section.fields if f.kind == "list"), None)):
            self.add_entries(lst, text, line)
        elif self.item is None:
            self.error(line, f"« {text[:40]} » est hors d’un bloc « ### » : ligne ignorée.")
        else:
            self.ignore(line, "- " + text)

    def content(self, line: str, number: int) -> None:
        section = self.section
        if section is None:
            return
        stripped = line.strip()
        indented = line.startswith("  ")
        match = _LABEL.match(stripped)
        if match and match["value"].startswith("//"):
            match = None  # « https://… » is not a label
        field_def = self.known(section, match["label"]) if match else None
        if match and field_def:
            self.set_field(section, field_def, match["value"], number)
        elif match and match["bullet"] or _BULLET.match(stripped):
            self.bullet(section, _BULLET_MARK.sub("", stripped, count=1).strip(), number)
        elif self.cont and (indented or not match) and self.continuation(stripped, indented, number):
            pass
        elif match and section.layout in ("fields", "blocks", "languages"):
            self.error(number, f"champ inconnu « {match['label'].strip()} » dans « {section.title} » : ligne ignorée.")
        else:
            self.ignore(number, stripped)

    def run(self, text: str) -> ParseResult:
        report, example = self.report, False
        for number, raw in enumerate(text.split("\n"), start=1):
            line = raw.rstrip()
            if fence := _FENCE.match(line):
                if example:
                    example = False
                elif fence.group(2).strip().casefold() == "exemple":
                    example, self.cont = True, None
                continue
            if example or _RULE.match(line):
                continue
            if not line.strip():
                self.cont = None
            elif heading := _HEADING.match(line):
                self.heading(len(heading.group(1)), heading.group(2), number)
            elif self.section is not None:  # before the first section, or in an unknown one: not read
                self.content(line, number)
        if example:
            report.add("warnings", 0, "un bloc « exemple » n’est pas fermé : la fin du texte n’a pas été lue.")
        if text.strip() and not self.seen:
            report.add(
                "errors",
                0,
                "aucune section reconnue : le texte doit contenir des titres « ## Expériences », « ## Langues »…",
            )
        self.close_item()
        report.counts = {s.key: len(self.draft[s.key]) for s in SECTIONS[1:]}
        report.counts[IDENTITY] = sum(1 for key in IDENTITY_KEYS if self.draft[key])
        if IDENTITY in report.sections_found:
            report.empty_fields += sum(1 for key in IDENTITY_KEYS if not self.draft[key])
        return ParseResult(self.draft, report, self.flags)


def _too_big() -> ParseResult:
    report = Report(counts={section.key: 0 for section in SECTIONS})
    report.add("errors", 0, f"le texte dépasse {MAX_BYTES // 1000} Ko : rien n’a été lu.")
    return ParseResult(empty_draft(), report, {})


def parse(text: str) -> ParseResult:
    """Read a filled template (a file, or an answer pasted from a chat). Never raises."""
    if len(text) > MAX_BYTES or len(text.encode("utf-8", errors="replace")) > MAX_BYTES:
        return _too_big()
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u2028", "\n").replace("\u2029", "\n")
    text = text.replace("\t", INDENT)
    cleaned = _CONTROL.sub("", text)
    parser = _Parser()
    parser.report.controls_removed = len(text) - len(cleaned)
    if parser.report.controls_removed:
        parser.warn(0, f"{parser.report.controls_removed} caractère(s) de contrôle ou invisible(s) supprimé(s).")
    target, source, problems = read_translation_header(cleaned)
    for problem in problems:
        parser.warn(0, problem)
    cleaned = _COMMENT.sub(lambda match: "\n" * match.group(0).count("\n"), cleaned)
    result = parser.run(cleaned)
    result.declared_target, result.declared_source = target, source
    return result


def parse_bytes(data: bytes) -> ParseResult:
    """Same as `parse` for the content of a file (UTF-8, with or without BOM; Windows-1252 as a said fallback)."""
    if len(data) > MAX_BYTES:
        return _too_big()
    try:
        return parse(data.decode("utf-8-sig"))
    except UnicodeDecodeError:
        result = parse(data.decode("cp1252", errors="replace"))
        result.report.add("warnings", 0, "le fichier n’est pas en UTF-8 : relu en Windows-1252, vérifiez les accents.")
        return result
