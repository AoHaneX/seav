"""Syntax rules for the addresses printed in a CV: web links, e-mail and phone number (pure, no Qt, no network).

Nothing here ever opens a connection: a link is judged by how it is written. ``check_link`` returns the first problem
found (a French sentence plus how to fix it, with a corrected address when one can be guessed), or None.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

A_VERIFIER, CONSEIL = "a_verifier", "conseil"  # same words as `checks` (kept here to stay import-free)
LONG_LINK = 200
EXAMPLE_DOMAINS = ("example.com", "example.org", "example.net")
LOCAL_SUFFIXES = (".local", ".lan", ".internal", ".localhost", ".test", ".invalid", ".home", ".corp")

_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")
_LABEL = re.compile(r"^[^\W_](?:(?:[^\W_]|-)*[^\W_])?$")
_PHONE_CHARS = re.compile(r"^[+()\d.\s-]+$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s.]{2,}$")
_DOMAINISH = re.compile(r"^(?:www\.)?[^\W_](?:[\w-]*[^\W_])?(?:\.[^\W_](?:[\w-]*[^\W_])?)+(?::\d+)?(?:[/?#].*)?$")
_TRAILING = ".,;:!?)"

SCRIPT_SCHEMES = ("javascript", "vbscript", "data")
PHONE_SCHEMES = ("tel", "sms", "callto", "facetime")


@dataclass(frozen=True)
class LinkIssue:
    code: str  # stable word, for tests and finding ids
    severity: str  # A_VERIFIER (the link will not work or not show) or CONSEIL (a matter of style)
    problem: str  # a French sentence about the address
    fix: str  # a French sentence that says what to do
    suggestion: str = ""  # a corrected address when one can be guessed ("" otherwise)


def _issue(code: str, severity: str, problem: str, fix: str, suggestion: str = "") -> LinkIssue:
    return LinkIssue(code, severity, problem, fix, suggestion)


def normalised(url: str) -> str:
    """The address as compared for duplicates: no scheme, no ``www.``, no final slash, lower case."""
    text = re.sub(r"^[A-Za-z][A-Za-z0-9+.-]*://", "", url.strip()).casefold()
    text = text.removeprefix("www.")
    return text.rstrip("/")


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def _host_problem(host: str) -> LinkIssue | None:
    if host in ("localhost",) or host.endswith(LOCAL_SUFFIXES):
        return _issue(
            "adresse-locale",
            A_VERIFIER,
            "L’adresse désigne cet ordinateur ou un réseau privé : personne d’autre ne pourra l’ouvrir.",
            "Remplacez-la par l’adresse publique de la page.",
        )
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None:
        if address.is_private or address.is_loopback or address.is_link_local:
            return _issue(
                "adresse-locale",
                A_VERIFIER,
                "L’adresse désigne cet ordinateur ou un réseau privé : personne d’autre ne pourra l’ouvrir.",
                "Remplacez-la par l’adresse publique de la page.",
            )
        return None
    if host.endswith("."):
        return _issue(
            "caracteres-hote",
            A_VERIFIER,
            "Le nom du site se termine par un point.",
            "Retirez le point final du nom du site.",
        )
    labels = host.split(".")
    if len(labels) < 2:
        return _issue(
            "sans-point",
            A_VERIFIER,
            "Le nom du site est incomplet : il manque une extension comme .fr ou .com.",
            "Écrivez le nom complet du site, par exemple « monsite.fr ».",
        )
    if any(not _LABEL.match(label) or len(label) > 63 for label in labels):
        return _issue(
            "caracteres-hote",
            A_VERIFIER,
            "Le nom du site contient un caractère interdit, un point en trop ou un tiret mal placé.",
            "Recopiez l’adresse depuis la barre d’adresse de votre navigateur.",
        )
    tld = labels[-1]
    if len(tld) < 2 or not (tld.isalpha() or tld.startswith("xn--")):
        return _issue(
            "extension",
            A_VERIFIER,
            f"L’extension du site (« .{tld} ») n’existe pas.",
            "Vérifiez la fin du nom du site (.fr, .com, .org…).",
        )
    if host in EXAMPLE_DOMAINS or host.endswith(tuple("." + domain for domain in EXAMPLE_DOMAINS)):
        return _issue(
            "adresse-exemple",
            A_VERIFIER,
            "C’est une adresse d’exemple, qui ne mène nulle part.",
            "Remplacez-la par votre vraie adresse.",
        )
    return None


def _without_scheme(text: str) -> LinkIssue | None:
    """An address that has no ``scheme:`` at all: an e-mail, a phone number, a site without https:// or nonsense."""
    if "@" in text and "/" not in text:
        return _issue(
            "mail",
            A_VERIFIER,
            "C’est une adresse e-mail, pas un lien web.",
            "Mettez-la dans « Adresse e-mail » (Mon profil, Identité), pas dans les liens.",
        )
    digits = sum(character.isdigit() for character in text)
    if _PHONE_CHARS.match(text) and digits >= 6 and not _is_ip(text.split("/")[0]):
        return _issue(
            "tel",
            A_VERIFIER,
            "C’est un numéro de téléphone, pas un lien web.",
            "Mettez-le dans « Téléphone » (Mon profil, Identité), pas dans les liens.",
        )
    if text.casefold().startswith("localhost"):
        return _host_problem("localhost")
    if _DOMAINISH.match(text):
        suggestion = "https://" + text
        return _issue(
            "sans-schema",
            A_VERIFIER,
            "L’adresse ne commence pas par https:// : un lecteur de PDF ne saura pas l’ouvrir.",
            f"Ajoutez le début : « {suggestion} ».",
            suggestion,
        )
    return _issue(
        "non-adresse",
        A_VERIFIER,
        "Ce texte ne ressemble pas à une adresse web.",
        "Écrivez une adresse complète, par exemple « https://monsite.fr ».",
    )


def check_link(url: str) -> LinkIssue | None:
    """The first problem in the way `url` is written, or None for an empty or well-formed web address.

    The check is syntactic: no name is resolved and nothing is downloaded, so a well-formed address can still lead
    nowhere.
    """
    text = url.strip() if isinstance(url, str) else ""
    if not text:
        return None
    phone_like = _PHONE_CHARS.match(text) and sum(c.isdigit() for c in text) >= 6 and not _is_ip(text)
    if re.fullmatch(r"[^@\s/:]+@[^@\s/]+", text) or phone_like:
        return _without_scheme(re.sub(r"\s+", "", text))  # an e-mail or a phone number, with or without spaces
    if re.search(r"\s", text):
        squeezed = re.sub(r"\s+", "", text)
        inner = check_link(squeezed)
        if inner is not None and inner.code == "non-adresse":
            return inner  # plain words ("mon portfolio"): the spaces are not the problem
        suggestion = squeezed if inner is None else ""
        return _issue(
            "espaces",
            A_VERIFIER,
            "L’adresse contient une espace : elle sera coupée en deux.",
            "Retirez les espaces de l’adresse" + (f" : « {suggestion} »." if suggestion else "."),
            suggestion,
        )
    scheme = _SCHEME.match(text)
    if scheme:
        name = scheme.group(1).casefold()
        rest = text[scheme.end() :]
        is_port = bool(re.match(r"^\d+(?:[/?#]|$)", rest))
        if len(name) == 1:  # C:\dossier\fichier : a path of this computer
            return _issue(
                "fichier",
                A_VERIFIER,
                "C’est un chemin de cet ordinateur, pas une adresse web.",
                "Mettez l’adresse web de la page, pas un fichier de votre ordinateur.",
            )
        if name in SCRIPT_SCHEMES:
            return _issue(
                "script",
                A_VERIFIER,
                f"L’adresse commence par « {name}: » : ce n’est pas un lien web, et le CV ne l’imprime pas.",
                "Écrivez une adresse qui commence par https://.",
            )
        if name == "file":
            return _issue(
                "fichier",
                A_VERIFIER,
                "C’est un fichier de cet ordinateur : personne d’autre ne pourra l’ouvrir.",
                "Mettez l’adresse web de la page, pas un fichier de votre ordinateur.",
            )
        if name == "mailto":
            return _issue(
                "mail",
                A_VERIFIER,
                "C’est une adresse e-mail, pas un lien web.",
                "Mettez-la dans « Adresse e-mail » (Mon profil, Identité), pas dans les liens.",
            )
        if name in PHONE_SCHEMES:
            return _issue(
                "tel",
                A_VERIFIER,
                "C’est un numéro de téléphone, pas un lien web.",
                "Mettez-le dans « Téléphone » (Mon profil, Identité), pas dans les liens.",
            )
        if name not in ("http", "https"):
            if is_port:  # monsite.fr:8080/page : no scheme
                return _without_scheme(text)
            shown = f"{name}://" if rest.startswith("//") else f"{name}:"
            return _issue(
                "schema",
                A_VERIFIER,
                f"L’adresse commence par « {shown} » : seules les adresses web (https://) sont permises.",
                "Écrivez une adresse qui commence par https://.",
            )
    elif text.startswith("//"):
        suggestion = "https:" + text
        return _issue(
            "sans-schema",
            A_VERIFIER,
            "L’adresse ne commence pas par https:// : un lecteur de PDF ne saura pas l’ouvrir.",
            f"Ajoutez le début : « {suggestion} ».",
            suggestion,
        )
    else:
        return _without_scheme(text)

    # from here: http:// or https://
    secure = text.casefold().startswith("https://")
    remainder = re.sub(r"^https?:/*", "", text, flags=re.IGNORECASE)
    if re.match(r"^https?://", remainder, re.IGNORECASE):
        return _issue(
            "double-schema",
            A_VERIFIER,
            "L’adresse commence deux fois par https:// (collée deux fois ?).",
            "Gardez une seule fois le début « https:// ».",
            remainder,
        )
    try:
        parts = urlsplit(text)
        host = (parts.hostname or "").casefold()
        parts.port  # noqa: B018 - raises ValueError for a port that is not a number between 0 and 65535
    except ValueError:
        return _issue(
            "illisible",
            A_VERIFIER,
            "L’adresse est mal écrite (port ou crochets invalides).",
            "Recopiez l’adresse depuis la barre d’adresse de votre navigateur.",
        )
    if not host:
        return _issue(
            "sans-hote",
            A_VERIFIER,
            "Il manque le nom du site après https://.",
            "Écrivez le nom du site, par exemple « https://monsite.fr ».",
        )
    if "@" in parts.netloc:
        return _issue(
            "identifiant",
            A_VERIFIER,
            "L’adresse contient un nom d’utilisateur ou un mot de passe, que le PDF rendrait public.",
            "Retirez tout ce qui précède le « @ » dans l’adresse.",
        )
    problem = _host_problem(host)
    if problem is not None:
        return problem
    if text[-1] in _TRAILING and not text.endswith("//"):
        suggestion = text.rstrip(_TRAILING)
        return _issue(
            "ponctuation",
            A_VERIFIER,
            f"L’adresse se termine par « {text[-1]} », probablement une ponctuation recopiée avec elle.",
            f"Retirez ce dernier caractère : « {suggestion} ».",
            suggestion,
        )
    if not secure:
        suggestion = "https://" + text[len("http://") :]
        return _issue(
            "http",
            CONSEIL,
            "L’adresse commence par http:// : la plupart des sites préfèrent https:// (connexion protégée).",
            f"Essayez « {suggestion} » ; gardez http:// si le site n’accepte rien d’autre.",
            suggestion,
        )
    if len(text) > LONG_LINK:
        return _issue(
            "tres-long",
            CONSEIL,
            f"L’adresse est très longue ({len(text)} caractères) : elle sera difficile à recopier depuis un PDF imprimé.",
            "Utilisez l’adresse courte de la page si le site en propose une.",
        )
    return None


def email_problem(email: str) -> str | None:
    """A French sentence when `email` (not empty) is not written like an e-mail address, else None."""
    text = email.strip()
    if not text:
        return None
    if text.casefold().startswith(("http://", "https://", "www.")):
        return "Ce champ contient une adresse web, pas une adresse e-mail."
    if re.search(r"\s", text):
        return "L’adresse e-mail contient une espace."
    if not _EMAIL.match(text):
        return "L’adresse e-mail est incomplète : il faut quelque chose comme « prenom.nom@exemple.fr »."
    return None


def phone_problem(phone: str) -> str | None:
    """A French sentence when `phone` (not empty) does not look like a phone number, else None."""
    text = phone.strip()
    if not text:
        return None
    if "@" in text:
        return "Ce champ contient une adresse e-mail, pas un numéro de téléphone."
    if text.casefold().startswith(("http", "www.")):
        return "Ce champ contient une adresse web, pas un numéro de téléphone."
    if not re.match(r"^\+?[\d\s().-]+$", text):
        return "Le numéro de téléphone contient autre chose que des chiffres, des espaces et un « + » au début."
    digits = sum(character.isdigit() for character in text)
    if not 8 <= digits <= 15:
        return f"Le numéro de téléphone a {digits} chiffres : il en faut entre 8 et 15."
    return None
