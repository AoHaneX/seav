"""Language profile migration and validation helpers."""

import re

KNOWN_LANGUAGE_NAMES = (
    "Français",
    "Francais",
    "Anglais",
    "English",
    "Allemand",
    "Espagnol",
    "Italien",
    "Portugais",
    "Néerlandais",
    "Neerlandais",
    "Arabe",
    "Chinois",
    "Japonais",
    "Coréen",
    "Coreen",
    "Russe",
)
LEVEL_PATTERN = re.compile(
    r"^(.*?)(?:\s+)(langue maternelle|maternel(?:le)?|bilingue|courant(?:e)?|"
    r"débutant(?:e)?|intermédiaire|avancé(?:e)?|[ABC][12])$",
    re.IGNORECASE,
)


def canonical_name(name):
    folded = name.strip().casefold()
    if folded in {"anglais", "english"}:
        return "anglais"
    if folded in {"français", "francais", "french"}:
        return "français"
    return folded


def _split_legacy_text(text):
    cleaned = " ".join(str(text).replace("\r", "\n").split())
    language_pattern = "|".join(re.escape(name) for name in KNOWN_LANGUAGE_NAMES)
    cleaned = re.sub(
        rf"\s+(?=(?:{language_pattern})\b)",
        " · ",
        cleaned,
        flags=re.IGNORECASE,
    )
    return [part.strip(" -–—") for part in re.split(r"\s*(?:·|•|;|\||\n)\s*", cleaned) if part.strip()]


def _parse_legacy_entry(value):
    entry = value.strip()
    separated = re.match(r"^(.+?)\s*(?:—|–|-|:)\s*(.+)$", entry)
    if separated:
        return separated.group(1).strip(), separated.group(2).strip()
    matched_level = LEVEL_PATTERN.match(entry)
    if matched_level:
        return matched_level.group(1).strip(), matched_level.group(2).strip()
    return entry, ""


def normalize_languages(value):
    """Convert legacy or structured language data to unique name/level entries."""
    candidates = []
    legacy_format = isinstance(value, str)
    if isinstance(value, str):
        candidates = [
            {"nom": name, "niveau": level}
            for name, level in (_parse_legacy_entry(part) for part in _split_legacy_text(value))
            if name
        ]
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                name = str(item.get("nom", item.get("langue", ""))).strip()
                level = str(item.get("niveau", "")).strip()
            else:
                legacy_format = True
                name, level = _parse_legacy_entry(str(item))
            if name:
                candidates.append({"nom": name, "niveau": level})

    unique = []
    positions = {}
    for item in candidates:
        key = canonical_name(item["nom"])
        normalized = {"nom": item["nom"].strip(), "niveau": item["niveau"].strip()}
        if key in positions:
            previous = unique[positions[key]]
            if not previous["niveau"] and normalized["niveau"]:
                previous["niveau"] = normalized["niveau"]
            continue
        positions[key] = len(unique)
        unique.append(normalized)

    if not legacy_format:
        return unique

    required = (
        ("français", {"nom": "Français", "niveau": "langue maternelle"}),
        ("anglais", {"nom": "Anglais", "niveau": "C1"}),
    )
    for key, item in required:
        if key in positions:
            unique[positions[key]].update(item)
        else:
            positions[key] = len(unique)
            unique.append(item.copy())

    required_positions = {positions[key] for key, _ in required}
    return [unique[positions[key]] for key, _ in required] + [
        item for index, item in enumerate(unique) if index not in required_positions
    ]


def migrate_profile_languages(profile):
    """Migrate a profile in memory and remove only stale English confirmation notes."""
    previous = profile.get("langues")
    profile["langues"] = normalize_languages(previous)
    confirmations = profile.get("a_confirmer", [])
    if isinstance(confirmations, list):
        profile["a_confirmer"] = [
            item
            for item in confirmations
            if not (
                "anglais" in str(item).casefold()
                and any(word in str(item).casefold() for word in ("confirmer", "niveau", "ajouter"))
            )
        ]
    return profile["langues"] != previous


def validate_languages(value):
    """Return clean structured entries or raise a user-facing validation error."""
    if not isinstance(value, list):
        raise ValueError("Les langues du profil sont mal formées.")
    cleaned = []
    seen = set()
    for index, item in enumerate(value, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Langue {index} : format invalide.")
        name = str(item.get("nom", "")).strip()
        level = str(item.get("niveau", "")).strip()
        if not name or not level:
            raise ValueError(f"Langue {index} : renseigner le nom et le niveau.")
        key = canonical_name(name)
        if key in seen:
            raise ValueError(f"Langue en double : {name}.")
        seen.add(key)
        cleaned.append({"nom": name, "niveau": level})
    return cleaned
