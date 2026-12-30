"""The syntax rules of the addresses of a CV: a table of written addresses and what is said about each (no network)."""

from __future__ import annotations

import socket

import pytest

from seav import link_rules

# (written address, code of the problem or None, corrected address that is suggested or "")
LINKS = [
    # well written (nothing to say)
    ("", None, ""),
    ("   ", None, ""),
    ("https://monsite.fr", None, ""),
    ("https://www.linkedin.com/in/jean-dupont", None, ""),
    ("https://github.com/jean", None, ""),
    ("HTTPS://Monsite.FR/Page", None, ""),
    ("https://sous.domaine.co.uk/chemin?x=1#ancre", None, ""),
    ("https://monsite.fr:8080/x", None, ""),
    ("https://xn--bcher-kva.ch", None, ""),
    ("https://café.fr/menu", None, ""),
    ("https://mon-site.fr/", None, ""),
    ("https://8.8.8.8/", None, ""),
    # no scheme: a reader of the PDF cannot open it
    ("www.monsite.fr", "sans-schema", "https://www.monsite.fr"),
    ("monsite.fr/portfolio", "sans-schema", "https://monsite.fr/portfolio"),
    ("github.com/jean", "sans-schema", "https://github.com/jean"),
    ("//monsite.fr", "sans-schema", "https://monsite.fr"),
    ("monsite.fr:8080/x", "sans-schema", "https://monsite.fr:8080/x"),
    # not a web link at all
    ("javascript:alert(1)", "script", ""),
    ("JavaScript:alert(1)", "script", ""),
    ("vbscript:foo", "script", ""),
    ("data:text/html,<b>x</b>", "script", ""),
    ("file:///C:/Users/x/cv.pdf", "fichier", ""),
    ("C:\\Users\\x\\cv.pdf", "fichier", ""),
    ("c:/dossier/x", "fichier", ""),
    ("ftp://monsite.fr/x", "schema", ""),
    ("ssh://serveur", "schema", ""),
    ("chrome://settings", "schema", ""),
    ("about:blank", "schema", ""),
    # typed in the wrong field
    ("mailto:jean@exemple.fr", "mail", ""),
    ("jean@monsite.fr", "mail", ""),
    ("tel:+33600000000", "tel", ""),
    ("+33 6 12 34 56 78", "tel", ""),
    ("06 12 34 56 78", "tel", ""),
    ("0612345678", "tel", ""),
    ("06.12.34.56.78", "tel", ""),
    ("sms:+33600", "tel", ""),
    ("callto:jean", "tel", ""),
    # words, spaces
    ("Portfolio", "non-adresse", ""),
    ("mon portfolio", "non-adresse", ""),
    ("n/a", "non-adresse", ""),
    ("-", "non-adresse", ""),
    ("https://mon site.fr", "espaces", "https://monsite.fr"),
    ("https://monsite.fr/mon cv", "espaces", "https://monsite.fr/moncv"),
    # a host that cannot exist or that nobody else can reach
    ("https://", "sans-hote", ""),
    ("https:///chemin", "sans-hote", ""),
    ("https://monsite", "sans-point", ""),
    ("https://localhost:3000/x", "adresse-locale", ""),
    ("http://localhost", "adresse-locale", ""),
    ("http://127.0.0.1/", "adresse-locale", ""),
    ("http://192.168.1.10/cv", "adresse-locale", ""),
    ("https://10.0.0.1", "adresse-locale", ""),
    ("https://mon-nas.local/cv", "adresse-locale", ""),
    ("https://example.com/x", "adresse-exemple", ""),
    ("https://www.example.org", "adresse-exemple", ""),
    ("https://mon_site.fr", "caracteres-hote", ""),
    ("https://-monsite.fr", "caracteres-hote", ""),
    ("https://monsite..fr", "caracteres-hote", ""),
    ("https://monsite.fr.", "caracteres-hote", ""),
    ("https://monsite.f", "extension", ""),
    ("https://monsite.123", "extension", ""),
    ("https://monsite.fr:abc/x", "illisible", ""),
    ("https://monsite.fr:99999", "illisible", ""),
    ("https://user:secret@monsite.fr", "identifiant", ""),
    ("https://https://monsite.fr", "double-schema", "https://monsite.fr"),
    ("https:/monsite.fr", "sans-hote", ""),
    # written, but better otherwise
    ("https://monsite.fr/page.", "ponctuation", "https://monsite.fr/page"),
    ("https://monsite.fr/page)", "ponctuation", "https://monsite.fr/page"),
    ("http://monsite.fr", "http", "https://monsite.fr"),
    ("https://monsite.fr/" + "a" * 210, "tres-long", ""),
]


@pytest.mark.parametrize(
    ("url", "code", "suggestion"), LINKS, ids=[f"{n}-{row[0][:25]}" for n, row in enumerate(LINKS)]
)
def test_link_table(url, code, suggestion):
    issue = link_rules.check_link(url)
    if code is None:
        assert issue is None
        return
    assert issue is not None, url
    assert issue.code == code
    assert issue.suggestion == suggestion
    assert issue.problem.endswith(".") and issue.fix.endswith(".")


def test_the_table_is_wide_enough():
    assert len(LINKS) >= 40
    assert len({code for _, code, _ in LINKS if code}) >= 20  # every rule has a row


def test_severity_tells_a_broken_link_from_a_matter_of_style():
    assert link_rules.check_link("monsite.fr").severity == link_rules.A_VERIFIER
    assert link_rules.check_link("http://monsite.fr").severity == link_rules.CONSEIL
    assert link_rules.check_link("https://monsite.fr/" + "a" * 210).severity == link_rules.CONSEIL


def test_a_suggestion_is_itself_a_clean_link():
    for url, code, suggestion in LINKS:
        if suggestion and code != "http":
            assert link_rules.check_link(suggestion) is None, (url, suggestion)


def test_duplicates_compare_the_address_not_its_dress():
    same = ["https://www.Monsite.fr/", "http://monsite.fr", "monsite.fr", " https://monsite.fr "]
    assert len({link_rules.normalised(url) for url in same}) == 1
    assert link_rules.normalised("https://monsite.fr/a") != link_rules.normalised("https://monsite.fr/b")


@pytest.mark.parametrize(
    ("email", "bad"),
    [
        ("", False),
        ("jean.dupont@monsite.fr", False),
        ("jean@sous.domaine.org", False),
        ("jean@monsite", True),
        ("jean monsite.fr", True),
        ("jean@@monsite.fr", True),
        ("@monsite.fr", True),
        ("https://monsite.fr", True),
        ("www.monsite.fr", True),
        ("jean @monsite.fr", True),
    ],
)
def test_email_rule(email, bad):
    assert (link_rules.email_problem(email) is not None) is bad


@pytest.mark.parametrize(
    ("phone", "bad"),
    [
        ("", False),
        ("+33 6 12 34 56 78", False),
        ("06 12 34 56 78", False),
        ("(01) 23 45 67 89", False),
        ("06.12.34.56.78", False),
        ("12345", True),
        ("0612345678901234567", True),
        ("06 12 34 56 7a", True),
        ("jean@monsite.fr", True),
        ("https://monsite.fr", True),
    ],
)
def test_phone_rule(phone, bad):
    assert (link_rules.phone_problem(phone) is not None) is bad


def test_nothing_is_ever_downloaded(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("une connexion réseau a été tentée")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    for url, _, _ in LINKS:
        link_rules.check_link(url)
