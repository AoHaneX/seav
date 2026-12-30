"""How far the profile is from a usable CV: a short list of honest steps and a percentage, without any Qt.

Only what matters for a CV that can be sent counts. The profile steps count what the LIBRARY holds, not what a CV
shows (a CV chooses its own elements, ADR 0015); the last step adds the one thing about the CVs themselves that
matters: it is not "ready" while every CV is still empty. Text that comes from the example data of the starter files
("Prénom NOM", "Votre ville", an example employer...) does not count as filled in: `example` is the starter profile
and an item identical to one of its items is still an example.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from typing import Any

from . import cv_manager, engine, model, workspace

# Spaces of the window and sections of the profile editor that a step can lead to.
SPACE_PROFILE, SPACE_CVS, SPACE_EXPORTS = "profil", "cvs", "exports"
SECTION_IDENTITY = "identite"
SECTION_EXPERIENCES = "experiences"
SECTION_EDUCATION = "formations"
SECTION_SKILLS = "competences"
SECTION_LANGUAGES = "langues"
SECTION_PROJECTS = "projets"
SECTION_OTHER = "autres"  # recommendations, working method and the "à confirmer" list
MIN_CHIPS = 3
PLACEHOLDER = re.compile(
    r"prénom nom|votre ville|votre-profil|votre-pseudo|\bexemple\b|prenom\.nom@|example\.com|\+33 6 00 00 00 00",
    re.IGNORECASE,
)
LEFTOVER = re.compile(  # PLACEHOLDER without the bare word "exemple": a real address may be written "…@exemple.fr"
    r"prénom nom|votre ville|votre-profil|votre-pseudo|prenom\.nom@|example\.com|\+33 6 00 00 00 00", re.IGNORECASE
)
SECTION_KEYS = (
    SECTION_IDENTITY,
    "liens",
    SECTION_EXPERIENCES,
    SECTION_EDUCATION,
    SECTION_SKILLS,
    SECTION_LANGUAGES,
    SECTION_PROJECTS,
    "certifications",
    "interets",
    "transversales",
    "complements",
    SECTION_OTHER,
)  # the keys the window passes to `ProfileEditor.show_section`


@dataclass(frozen=True)
class Step:
    key: str
    title: str
    done: bool
    hint: str  # what is missing, or a short word of encouragement once done
    space: str  # where the step is done: a window space
    section: str | None = None  # the section of that space (a profile section, or the id of a CV)


@cache
def starter_example() -> dict[str, Any]:
    """The profile of the demonstration data, which only holds example texts (read once)."""
    return model.load_profile(workspace.DEMO)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _filled(value: Any) -> bool:
    return bool(_text(value)) and not PLACEHOLDER.search(_text(value))


def real_name(profile: Mapping[str, Any], example: Mapping[str, Any] | None = None) -> str:
    """The name of the person, or "" while it is empty, an example text or the starter's own name."""
    name = _text(profile.get("nom"))
    return name if _filled(name) and name != _text((example or {}).get("nom")) else ""


def _fingerprint(item: Mapping[str, Any], keys: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(_text(item.get(key)) for key in keys)


def _real_items(items: Any, required: tuple[str, ...], checked: tuple[str, ...], example: Any) -> list[Any]:
    """The items that are filled in (the `required` fields), carry no example text and are not an example item."""
    known = {_fingerprint(item, checked) for item in _listed(example) if isinstance(item, Mapping)}
    return [
        item
        for item in _listed(items)
        if isinstance(item, Mapping)
        and all(_text(item.get(key)) for key in required)
        and not any(PLACEHOLDER.search(_text(item.get(key))) for key in checked)
        and _fingerprint(item, checked) not in known
    ]


def _listed(items: Any) -> list[Any]:
    """The items of a list of the profile, or of a dict of items (projects)."""
    return list(items.values()) if isinstance(items, Mapping) else list(items or ())


def _chip_texts(profile: Mapping[str, Any]) -> set[str]:
    """The texts of all skill chips (not their category: renaming a category must not make its chips look new)."""
    return {
        _text(chip.get("texte")).casefold()
        for group in (profile.get("competences") or {}).values()
        for chip in group.get("elements", ())
        if _text(chip.get("texte"))
    }


# What the starter profile only holds as an example, by place: (page of the profile editor, label, list, fields).
_EXAMPLE_ITEMS = (
    (SECTION_EXPERIENCES, "expérience", "experiences", ("poste", "entreprise", "periode", "contrat")),
    (SECTION_EDUCATION, "formation", "formations", ("titre", "organisme", "periode")),
    (SECTION_PROJECTS, "projet", "projets", ("nom", "type", "stack", "url")),
    ("liens", "lien", "liens", ("label", "url")),
    (SECTION_OTHER, "recommandation", "recommandations", ("auteur", "citation")),
)


def example_leftovers(profile: Mapping[str, Any], example: Mapping[str, Any]) -> list[tuple[str, int, str]]:
    """What still comes from the starter's example: [(section of the profile editor, how many, what)], in screen order.

    An item counts when it is identical to an example item or holds an example text ("Votre ville", "Entreprise
    Exemple"...); so do the example city, the working method and the example address. Nothing here blocks anything.
    """
    found: list[tuple[str, int, str]] = []
    identity = sum(
        1
        for key in ("localisation", "email", "telephone", "github")
        if _text(profile.get(key)) and LEFTOVER.search(_text(profile.get(key)))
    )
    if identity:
        found.append((SECTION_IDENTITY, identity, "coordonnée" if identity == 1 else "coordonnées"))
    for section, noun, key, fields in _EXAMPLE_ITEMS:
        items = _listed(profile.get(key))
        known = {_fingerprint(item, fields) for item in _listed(example.get(key)) if isinstance(item, Mapping)}
        count = sum(
            1
            for item in items
            if isinstance(item, Mapping)
            and any(_text(item.get(field)) for field in fields)
            and (
                _fingerprint(item, fields) in known or any(LEFTOVER.search(_text(item.get(field))) for field in fields)
            )
        )
        if count:
            found.append((section, count, noun if count == 1 else noun + "s"))
    method = _text(profile.get("methode"))
    if method and method == _text(example.get("methode")):
        found.append((SECTION_OTHER, 1, "texte de méthode"))
    return found


def _first_blocker(profile: Mapping[str, Any]) -> tuple[str, str | None]:
    """(what stops the final export, the section that fixes it)."""
    blockers = engine.final_blockers(profile)
    if not blockers:
        return "", None
    if profile["a_confirmer"]:
        return blockers[0], SECTION_OTHER
    if not profile["email"] or not profile["telephone"]:
        return "Renseignez votre e-mail et votre téléphone.", SECTION_IDENTITY
    return "Remplacez les mentions « à confirmer » ou « à compléter ».", None


def steps(
    profile: Mapping[str, Any],
    cvs: Mapping[str, Mapping[str, Any]],
    example: Mapping[str, Any] | None = None,
    quality_blockers: Sequence[tuple[str, str, str | None]] = (),
    elsewhere: tuple[str, str] | None = None,
) -> list[Step]:
    """The steps towards a usable CV for a normalised profile and its CVs; `example` is `starter_example()`.

    `quality_blockers` are the blocking findings of the quality checks, (what is wrong, space, section) each: they
    come after the profile's own blockers, which are fixed first. `elsewhere` = (text, CV id): this library has no CV
    but another language has some, the last step then says so and opens that CV.
    """
    example = example or {}
    name = bool(real_name(profile, example))
    contact = any(_filled(profile.get(key)) for key in ("email", "telephone"))
    hooked = next((cv_id for cv_id, cv in cvs.items() if _filled(cv.get("accroche"))), None)
    unhooked = next((cv_id for cv_id in cvs if cv_id != hooked), None)
    experiences = _real_items(
        profile.get("experiences"),
        ("poste", "entreprise"),
        ("poste", "entreprise", "periode", "contrat"),
        example.get("experiences"),
    )
    projects = _real_items(profile.get("projets"), ("nom",), ("nom", "type", "stack", "url"), example.get("projets"))
    formations = _real_items(
        profile.get("formations"), ("titre",), ("titre", "organisme", "periode"), example.get("formations")
    )
    chips = _chip_texts(profile) - _chip_texts(example)
    languages = {
        (_text(row.get("nom")), _text(row.get("niveau")))
        for row in profile.get("langues") or ()
        if _text(row.get("nom"))
    }
    example_languages = {(_text(row.get("nom")), _text(row.get("niveau"))) for row in example.get("langues") or ()}
    new_languages = languages - example_languages  # a row that is not one of the example's
    blocker, blocker_section = _first_blocker(profile)
    leftovers = example_leftovers(profile, example)
    personal = name and contact
    if not blocker and personal and leftovers:  # the checks of the final export pass, but the example is still there
        blocker = "Il reste du texte d’exemple à remplacer ou à supprimer : " + ", ".join(
            f"{number} {noun}" for _, number, noun in leftovers
        )
        blocker_section = leftovers[0][0]
    if not blocker and not personal:
        blocker, blocker_section = "Terminez d’abord vos coordonnées.", SECTION_IDENTITY
    blocker_space = SPACE_PROFILE
    if not blocker and quality_blockers:
        blocker, blocker_space, blocker_section = quality_blockers[0]
    if not blocker and cvs and all(cv_manager.is_empty(profile, cv) for cv in cvs.values()):
        blocker, blocker_space, blocker_section = (
            "Vos CV n’affichent encore rien : ouvrez un CV et choisissez ce qu’il montre.",
            SPACE_CVS,
            next(iter(cvs)),
        )
    ready = bool(cvs) and not blocker
    no_cv_here = not cvs and not blocker and elsewhere is not None

    def count(number: int, one: str, many: str) -> str:
        return f"{number} {one if number == 1 else many}"

    return [
        Step(
            "identite",
            "Mes coordonnées",
            name and contact,
            "Votre nom et vos contacts sont renseignés."
            if name and contact
            else "Ajoutez votre nom."
            if not name
            else "Ajoutez un e-mail ou un téléphone.",
            SPACE_PROFILE,
            SECTION_IDENTITY,
        ),
        Step(
            "accroche",
            "Ma phrase d’accroche",
            hooked is not None,
            "Au moins un CV a sa phrase d’accroche."
            if hooked is not None
            else "Écrivez la phrase qui ouvre votre CV : elle est propre à chaque CV.",
            SPACE_CVS,
            unhooked if hooked is None else None,
        ),
        Step(
            "parcours",
            "Mon parcours",
            bool(experiences or projects),
            f"{count(len(experiences), 'expérience', 'expériences')} et {count(len(projects), 'projet', 'projets')}."
            if experiences or projects
            else "Ajoutez une expérience ou un projet.",
            SPACE_PROFILE,
            SECTION_EXPERIENCES if experiences or not projects else SECTION_PROJECTS,
        ),
        Step(
            "formations",
            "Mes formations",
            bool(formations),
            f"{count(len(formations), 'formation renseignée', 'formations renseignées')}."
            if formations
            else "Ajoutez votre dernière formation.",
            SPACE_PROFILE,
            SECTION_EDUCATION,
        ),
        Step(
            "competences",
            "Mes compétences",
            len(chips) >= MIN_CHIPS,
            f"{len(chips)} compétences notées."
            if len(chips) >= MIN_CHIPS
            else f"Ajoutez au moins {MIN_CHIPS} compétences (vous en avez {len(chips)}).",
            SPACE_PROFILE,
            SECTION_SKILLS,
        ),
        Step(
            "langues",
            "Mes langues",
            bool(new_languages),
            "Vos langues sont notées."
            if new_languages
            else "Ajoutez une langue et son niveau."
            if not languages
            else "Ce sont encore les langues de l’exemple : ajoutez-en une ou corrigez un niveau.",
            SPACE_PROFILE,
            SECTION_LANGUAGES,
        ),
        Step(
            "export",
            "Prêt pour l’export final",
            ready,
            "Plus rien à confirmer ni d’exemple à remplacer : le rendu final est possible."
            if ready
            else blocker or (elsewhere[0] if elsewhere else "Créez un CV d’abord."),
            blocker_space if blocker else SPACE_CVS if no_cv_here else SPACE_EXPORTS,
            blocker_section if blocker else elsewhere[1] if no_cv_here and elsewhere else None,
        ),
    ]


def percentage(items: list[Step]) -> int:
    """Whole percent of the steps that are done (0 for no step)."""
    return round(100 * sum(step.done for step in items) / len(items)) if items else 0
