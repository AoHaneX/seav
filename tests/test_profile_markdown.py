"""ADR 0011: the Markdown template of the profile: generator, tolerant parser, round trip, safety (pure, no Qt)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from seav import model, workspace
from seav import profile_markdown as pm

SRC = Path(pm.__file__).parent
FICTIONAL_ONLY = "Camille Test"


def starter_profile() -> dict:
    profile = model.load_profile(workspace.DEMO)
    return model.ensure_ids(profile)


def rich_profile() -> dict:
    """A profile full of what could break a grammar: accents, quotes, dashes, hash signs, colons, HTML, long text."""
    profile = model.normalise_profile({})
    profile.update(
        nom="Zoë Müller-Œuvre « Test »",
        localisation="Saint-Étienne (42) – France",
        email="zoe.muller@example.com",
        telephone="+33 (0)6 00 00 00 00",
        disponibilite="Dès l’été 2027 — à temps plein",
        github="https://github.com/zoe-test",
    )
    profile["liens"] = [
        {"id": "lie-1", "label": "Portfolio : œuvres", "url": "https://example.com/a?b=1&c=2#top"},
        {"id": "lie-2", "label": "Blog", "url": "https://example.org/"},
    ]
    profile["experiences"] = [
        {
            "id": "exp-1",
            "poste": "Développeur C# / C++ — confirmé",
            "entreprise": "Atelier <Exemple> & Fils",
            "contrat": "CDI",
            "periode": "2019 – 2024",
            "affichage": "missions",
            "description": "",
            "missions": {
                "m1": "Résultat : +20 % de perf grâce à 'std::move' et à l’analyse de profils",
                "m2": "Mise en place de <b>tests</b> et de ``` blocs ``` dans la doc",
                "m3": "Ligne un\nligne deux de la même mission",
            },
        },
        {
            "id": "exp-2",
            "poste": "Stagiaire",
            "entreprise": "Café du Coin",
            "contrat": "Stage",
            "periode": "Été 2018",
            "affichage": "description",
            "description": "Premier paragraphe.\nSecond paragraphe avec un deux-points : voilà.",
            "missions": {},
        },
    ]
    profile["formations"] = [
        {
            "id": "for-1",
            "titre": "Master Informatique (M2)",
            "organisme": "Université d’Exemple",
            "periode": "2017 – 2019",
            "detail": "Mention très bien — mémoire sur les graphes",
        }
    ]
    profile["competences"] = {
        "g1": {
            "titre": "Langages",
            "elements": [{"id": "e1", "texte": "C#"}, {"id": "e2", "texte": "C, C++"}, {"id": "e3", "texte": "Rust"}],
        },
        "g2": {"titre": "Méthodes", "elements": [{"id": "e4", "texte": "Scrum : sprints de 2 semaines"}]},
    }
    profile["langues"] = [
        {"id": "lan-1", "nom": "Français", "niveau": "langue maternelle"},
        {"id": "lan-2", "nom": "Anglais", "niveau": "C1"},
        {"id": "lan-3", "nom": "Langue : test", "niveau": "notions"},
    ]
    profile["projets"] = {
        "p1": {
            "nom": "Moteur « Jeu »",
            "type": "Open source",
            "description": "Un moteur 2D.\nAvec des plugins.",
            "stack": "C++, Lua",
            "url": "https://example.com/moteur",
            "masquer_ats": False,
            "masquer_graphique": False,
        }
    }
    profile["certifications"] = [
        {"id": "cer-1", "titre": "Certificat Réseau", "organisme": "Académie Exemple", "date": "2020", "url": ""},
        {
            "id": "cer-2",
            "titre": "Certificat Cloud",
            "organisme": "Exemple Inc.",
            "date": "2021",
            "url": "https://example.com/c",
        },
    ]
    profile["centres_interet"] = [
        {"id": "cen-1", "texte": "Randonnée & photographie"},
        {"id": "cen-2", "texte": "Échecs"},
    ]
    profile["competences_transversales"] = [{"id": "tra-1", "texte": "Esprit d’équipe"}]
    profile["complements"] = [{"id": "cpl-1", "titre": "Permis", "texte": "Permis B, véhicule personnel"}]
    return model.ensure_ids(profile)


def parse(text: str) -> pm.ParseResult:
    return pm.parse(text)


def notes(result: pm.ParseResult, kind: str) -> list[str]:
    return [str(note) for note in getattr(result.report, kind)]


# ------------------------------------------------------------------------------------------- round trip


@pytest.mark.parametrize("make", [starter_profile, rich_profile], ids=["starter", "rich"])
def test_template_round_trip_is_exact(make):
    profile = make()
    result = parse(pm.template(profile))
    assert result.draft == pm.draft_of(profile)
    assert not result.report.errors and not result.report.warnings and not result.report.ignored
    # and the draft of a read-back profile is stable (idempotent)
    assert pm.draft_of(profile) == pm.draft_of(model.normalise_profile(profile))


def test_the_empty_template_reads_as_nothing_and_without_complaint():
    result = parse(pm.template())
    assert not result.importable
    assert not (result.report.errors or result.report.warnings or result.report.ignored)
    assert result.report.empty_blocks > 0  # the blocks to copy are not content
    assert result.draft == pm.empty_draft()


def test_the_examples_of_the_template_are_valid_and_never_imported():
    text = pm.template()
    assert text.count("```exemple") == len(pm.SECTIONS) and "Camille Exemple" in text
    assert "Camille" not in str(parse(text).draft)
    # the same example, as plain text, is understood exactly as written (the grammar is the one documented)
    body = "\n".join(
        line
        for section in pm.SECTIONS
        for line in pm.render_section(section, {**pm.empty_draft(), **pm._EXAMPLE_DRAFT})
    )
    assert parse(body).draft == {**pm.empty_draft(), **pm._EXAMPLE_DRAFT}


def test_the_prefilled_template_mentions_the_profile_and_the_empty_one_does_not():
    assert "Zoë Müller" in pm.template(rich_profile())
    assert "Zoë" not in pm.template()


def test_the_instructions_are_neutral_and_say_the_important_things():
    text = pm.template()
    lowered = text.lower()
    for forbidden in ("chatgpt", "openai", "gemini", "copilot", "mistral", "llama"):
        assert forbidden not in lowered
    assert "ton assistant IA" in text
    for sentence in ("UNIQUEMENT", "N’invente JAMAIS", "à confirmer", "seul bloc de code"):
        assert sentence in text
    assert text.startswith("# Modèle de profil SeaV")


# --------------------------------------------------------------------------------------- messy answers


def section(title: str, body: str) -> str:
    return f"## {title}\n{body}\n"


EXPERIENCE = (
    "### Développeur\nEntreprise : Acme\nContrat : CDI\nPériode : 2020\nMissions :\n- Écrire du code\n- Relire\n"
)


def first(result: pm.ParseResult, key: str) -> dict:
    return result.draft[key][0]


MESSY = [
    (
        "fence",
        "```markdown\n" + section("Expériences", EXPERIENCE) + "```\n",
        lambda r: first(r, "experiences")["missions"] == ["Écrire du code", "Relire"] and r.report.clean,
    ),
    (
        "tilde fence and no language",
        "~~~\n" + section("Expériences", EXPERIENCE) + "~~~",
        lambda r: len(r.draft["experiences"]) == 1,
    ),
    (
        "chatter before and after",
        "Voici votre fichier !\n\n" + section("Expériences", EXPERIENCE) + "\nJ’espère que cela vous aide.\n",
        lambda r: len(r.draft["experiences"]) == 1 and any("J’espère" in n for n in notes(r, "ignored")),
    ),
    (
        "crlf",
        section("Expériences", EXPERIENCE).replace("\n", "\r\n"),
        lambda r: first(r, "experiences")["entreprise"] == "Acme" and not r.report.errors,
    ),
    (
        "old mac line ends",
        section("Expériences", EXPERIENCE).replace("\n", "\r"),
        lambda r: first(r, "experiences")["contrat"] == "CDI",
    ),
    (
        "trailing spaces and tabs",
        section("Identité et contacts", "Nom : Camille Test   \t\nLocalisation :  Lyon  "),
        lambda r: r.draft["nom"] == "Camille Test" and r.draft["localisation"] == "Lyon",
    ),
    (
        "smart quotes around a value",
        section("Identité et contacts", "Nom : “Camille Test”\nLocalisation : « Lyon »"),
        lambda r: r.draft["nom"] == "Camille Test" and r.draft["localisation"] == "Lyon",
    ),
    (
        "bold labels",
        section(
            "Identité et contacts", "**Nom :** Camille Test\n**Localisation** : Lyon\n- **Téléphone :** 06 00 00 00 00"
        ),
        lambda r: (
            (r.draft["nom"], r.draft["localisation"], r.draft["telephone"])
            == ("Camille Test", "Lyon", "06 00 00 00 00")
        ),
    ),
    (
        "star, bullet and numbered lists",
        section("Expériences", "### Dev\nMissions :\n* un\n• deux\n3. trois\n+ quatre"),
        lambda r: first(r, "experiences")["missions"] == ["un", "deux", "trois", "quatre"],
    ),
    (
        "bullets right after the heading, no Missions label",
        section("Expériences", "### Dev\n- un\n- deux"),
        lambda r: first(r, "experiences")["missions"] == ["un", "deux"],
    ),
    (
        "extra blank lines everywhere",
        "\n\n## Expériences\n\n\n### Dev\n\nEntreprise : Acme\n\n\nMissions :\n\n- un\n\n\n- deux\n\n",
        lambda r: first(r, "experiences")["missions"] == ["un", "deux"],
    ),
    (
        "dashes in a heading",
        "".join(section("Expériences", f"### Dev {dash} Acme\nPériode : 2020") for dash in "–—-−"),
        lambda r: (
            [(e["poste"], e["entreprise"]) for e in r.draft["experiences"]] == [("Dev", "Acme")] * 4
            and len(notes(r, "warnings")) >= 4
        ),
    ),
    (
        "labels with other accents and case",
        section("Identité et contacts", "TELEPHONE : 06\nEmail : a@example.com\ndisponibilite : demain\nVille : Nice"),
        lambda r: (
            (r.draft["telephone"], r.draft["email"], r.draft["disponibilite"], r.draft["localisation"])
            == ("06", "a@example.com", "demain", "Nice")
        ),
    ),
    (
        "headings of another level, case and numbering",
        "# 1. EXPÉRIENCES\n### Dev\nEntreprise : Acme\n# 2) langues\n- Anglais : B2",
        lambda r: len(r.draft["experiences"]) == 1 and r.draft["langues"] == [{"nom": "Anglais", "niveau": "B2"}],
    ),
    (
        "placeholders are empty",
        section(
            "Identité et contacts",
            "Nom : [à compléter]\nLocalisation : ...\nE-mail : …\nTéléphone : N/A\nDisponibilité : <à remplir>\nGitHub : -",
        ),
        lambda r: not any(r.draft[k] for k in pm.IDENTITY_KEYS) and not r.report.errors,
    ),
    (
        "a confirmer alone is emptied and flagged",
        section("Formations", "### BUT\nOrganisme : à confirmer\nPériode : [À confirmer]"),
        lambda r: (
            first(r, "formations")["organisme"] == "" == first(r, "formations")["periode"]
            and r.flags["formations"][0] == ["Organisme", "Période"]
            and any("BUT" in line for line in r.report.to_confirm)
        ),
    ),
    (
        "a confirmer inside a text is kept and flagged",
        section("Formations", "### BUT\nPériode : 2022 (à confirmer)"),
        lambda r: first(r, "formations")["periode"] == "2022 (à confirmer)" and r.flags["formations"][0] == ["Période"],
    ),
    (
        "unknown field has its line number",
        "## Expériences\n### Dev\nSalaire : 40 000\nEntreprise : Acme\n",
        lambda r: (
            "Ligne 3 : champ inconnu « Salaire »" in notes(r, "errors")[0]
            and first(r, "experiences")["entreprise"] == "Acme"
        ),
    ),
    (
        "unknown section is skipped without leaking",
        "## Expériences\n### Dev\nEntreprise : Acme\n## Salaire\n### Ne pas lire\nNom : Intrus\n- puce\n## Langues\n- Anglais : B2",
        lambda r: (
            "Ligne 4 : section inconnue « Salaire »" in notes(r, "errors")[0]
            and r.draft["nom"] == ""
            and len(r.draft["langues"]) == 1
            and len(r.draft["experiences"]) == 1
        ),
    ),
    (
        "missing sections are said",
        section("Langues", "- Anglais : B2"),
        lambda r: (
            r.draft["experiences"] == []
            and "experiences" not in r.report.sections_found
            and any("Sections absentes" in line for line in r.report.lines())
        ),
    ),
    (
        "duplicated section is merged with a warning",
        section("Langues", "- Anglais : B2") + section("Langues", "- Espagnol : A2"),
        lambda r: (
            [x["nom"] for x in r.draft["langues"]] == ["Anglais", "Espagnol"]
            and "apparaît deux fois" in notes(r, "warnings")[0]
        ),
    ),
    (
        "sections in another order, fields in another order",
        section("Langues", "- Anglais : B2") + section("Expériences", "### Dev\nPériode : 2020\nEntreprise : Acme"),
        lambda r: first(r, "experiences")["entreprise"] == "Acme" and not r.report.warnings,
    ),
    (
        "huge field is cut with a warning",
        section("Formations", "### BUT\nDétail : " + "x" * 5000),
        lambda r: len(first(r, "formations")["detail"]) == pm.LONG_LIMIT and "trop long" in notes(r, "warnings")[0],
    ),
    (
        "huge short field and huge title",
        section("Formations", "### " + "T" * 500 + "\nOrganisme : " + "o" * 500),
        lambda r: (
            len(first(r, "formations")["titre"]) == pm.SHORT_LIMIT
            and len(first(r, "formations")["organisme"]) == pm.SHORT_LIMIT
        ),
    ),
    (
        "control and invisible characters are removed",
        section("Identité et contacts", "Nom : Camille\x00 Te\x07st\u200b\u202e\nLocalisation : Ly\x1bon"),
        lambda r: (
            r.draft["nom"] == "Camille Test" and r.draft["localisation"] == "Lyon" and r.report.controls_removed == 5
        ),
    ),
    (
        "javascript address in a link: item dropped, line said",
        section("Liens", "### Portfolio\nAdresse : javascript:alert(1)\n### Blog\nAdresse : https://example.org"),
        lambda r: [x["label"] for x in r.draft["liens"]] == ["Blog"] and "Ligne 3 :" in notes(r, "errors")[0],
    ),
    (
        "dangerous schemes in every address field",
        section("Identité et contacts", "GitHub : data:text/html,<b>x</b>")
        + section("Projets", "### P\nAdresse : file:///C:/secret.txt")
        + section("Certifications", "### C\nAdresse : JaVa\tScRiPt:alert(1)\n### D\nAdresse : www.example.com"),
        lambda r: (
            r.draft["github"] == ""
            and first(r, "projets")["url"] == ""
            and [c["url"] for c in r.draft["certifications"]] == ["", ""]
            and len(notes(r, "errors")) == 4
        ),
    ),
    (
        "html stays text",
        section(
            "Informations complémentaires", "### <script>alert(1)</script>\nTexte : <img src=x onerror=alert(1)> & co"
        ),
        lambda r: (
            first(r, "complements")
            == {"titre": "<script>alert(1)</script>", "texte": "<img src=x onerror=alert(1)> & co"}
        ),
    ),
    (
        "links and mailto in markdown form",
        section(
            "Identité et contacts",
            "E-mail : [camille@example.com](mailto:camille@example.com)\nGitHub : <https://github.com/camille>",
        )
        + section("Liens", "### Site\nAdresse : [mon site](https://example.com/x)"),
        lambda r: (
            r.draft["email"] == "camille@example.com"
            and r.draft["github"] == "https://github.com/camille"
            and first(r, "liens")["url"] == "https://example.com/x"
        ),
    ),
    (
        "languages in every form",
        section(
            "Langues",
            "- Anglais : B2\n- **Espagnol** : A2\n- Allemand — B1\n- Italien (notions)\n- Russe\n### Japonais\nNiveau : N5",
        ),
        lambda r: (
            [(x["nom"], x["niveau"]) for x in r.draft["langues"]]
            == [
                ("Anglais", "B2"),
                ("Espagnol", "A2"),
                ("Allemand", "B1"),
                ("Italien", "notions"),
                ("Russe", ""),
                ("Japonais", "N5"),
            ]
            and any("Russe" in n for n in notes(r, "warnings"))
        ),
    ),
    (
        "continuation lines",
        section("Formations", "### BUT\nDétail : première ligne\n    suite indentée\nsuite collée\n\nphrase perdue"),
        lambda r: (
            first(r, "formations")["detail"] == "première ligne\nsuite indentée\nsuite collée"
            and any("rattaché" in n for n in notes(r, "warnings"))
            and any("phrase perdue" in n for n in notes(r, "ignored"))
        ),
    ),
    (
        "skills inline and as bullets",
        section("Compétences", "### A\nÉléments : Python, SQL ; Go\n### B\n- Rust\n- C#"),
        lambda r: [g["elements"] for g in r.draft["competences"]] == [["Python", "SQL", "Go"], ["Rust", "C#"]],
    ),
    (
        "hash sign at the end of a title is not a closing mark",
        section("Compétences", "### Langages C#\n- C#"),
        lambda r: first(r, "competences")["titre"] == "Langages C#",
    ),
    (
        "block without title",
        section("Formations", "### [Titre]\nOrganisme : IUT") + section("Formations", "### [Titre]\nOrganisme :"),
        lambda r: (
            r.draft["formations"] == [] and "bloc sans titre" in notes(r, "errors")[0] and r.report.empty_blocks == 1
        ),
    ),
    (
        "field and bullet outside a block",
        section("Expériences", "Entreprise : Acme\n- une mission"),
        lambda r: len(notes(r, "errors")) == 2 and r.draft["experiences"] == [],
    ),
    (
        "block title echoed as a field line",
        section("Expériences", "### Dev\nPoste : Dev\nEntreprise : Acme") + section("Projets", "### A\nNom : B"),
        lambda r: first(r, "experiences")["poste"] == "Dev" and "ignorée" in notes(r, "warnings")[0],
    ),
    (
        "same field twice keeps the first",
        section("Identité et contacts", "Nom : Premier\nNom : Second"),
        lambda r: r.draft["nom"] == "Premier" and "écrit deux fois" in notes(r, "warnings")[0],
    ),
    (
        "affichage field and its inference",
        section(
            "Expériences",
            "### A\nDescription : texte\n### B\nDescription : texte\nMissions :\n- m\n### C\nAffichage : description\nMissions :\n- m",
        ),
        lambda r: [e["affichage"] for e in r.draft["experiences"]] == ["description", "missions", "description"],
    ),
    (
        "html comments and horizontal rules are ignored",
        "<!-- note\nsur deux lignes -->\n---\n" + section("Langues", "<!-- aide -->\n- Anglais : B2\n***"),
        lambda r: r.draft["langues"] == [{"nom": "Anglais", "niveau": "B2"}] and r.report.clean,
    ),
    (
        "example fence is skipped, an unclosed one is said",
        section("Langues", "```exemple\n- Anglais : B2\n```\n- Italien : B1"),
        lambda r: r.draft["langues"] == [{"nom": "Italien", "niveau": "B1"}],
    ),
    (
        "unclosed example fence",
        section("Langues", "- Italien : B1\n```exemple\n- Anglais : B2"),
        lambda r: r.draft["langues"] == [{"nom": "Italien", "niveau": "B1"}] and "exemple" in notes(r, "warnings")[0],
    ),
    (
        "too many items",
        section("Centres d’intérêt", "\n".join(f"- hobby {n}" for n in range(pm.MAX_ITEMS + 30))),
        lambda r: len(r.draft["centres_interet"]) == pm.MAX_ITEMS and "plus de" in notes(r, "warnings")[0],
    ),
    (
        "notes are capped in the report",
        section("Expériences", "### Dev\n" + "\n".join(f"Inconnu{n} : x" for n in range(300))),
        lambda r: len(r.report.errors) == pm.MAX_NOTES and r.report.overflow["errors"] == 200,
    ),
    (
        "nothing recognisable",
        "Bonjour, voici ma vie.\nJ’ai travaillé.\n",
        lambda r: not r.importable and r.report.counts["experiences"] == 0,
    ),
    (
        "empty text",
        "",
        lambda r: not r.importable and not r.report.errors,
    ),
    (
        "a url is not a label",
        section("Formations", "### BUT\nDétail : voir\nhttps://example.com/suite"),
        lambda r: "https://example.com/suite" in first(r, "formations")["detail"],
    ),
    (
        "email without at sign is flagged, not refused",
        section("Identité et contacts", "E-mail : camille.example.com"),
        lambda r: r.draft["email"] == "camille.example.com" and "@" in notes(r, "warnings")[0],
    ),
]


@pytest.mark.parametrize(("name", "text", "check"), MESSY, ids=[case[0] for case in MESSY])
def test_messy_inputs(name, text, check):
    result = parse(text)
    assert check(result), (name, result.draft, result.report.lines())


def test_more_than_25_messy_cases():
    assert len(MESSY) >= 25


def test_a_text_over_the_size_limit_reads_nothing():
    result = parse("## Langues\n- Anglais : B2\n" + "x" * pm.MAX_BYTES)
    assert not result.importable and "dépasse" in notes(result, "errors")[0]
    assert pm.parse_bytes(b"a" * (pm.MAX_BYTES + 1)).report.errors


def test_a_file_in_windows_1252_is_read_with_a_warning():
    data = "## Identité et contacts\nNom : Zoé Müller\n".encode("cp1252")
    result = pm.parse_bytes(data)
    assert result.draft["nom"] == "Zoé Müller" and "Windows-1252" in notes(result, "warnings")[0]


def test_a_utf8_file_with_a_byte_order_mark_is_read():
    result = pm.parse_bytes("\ufeff## Identité et contacts\nNom : Zoé".encode())
    assert result.draft["nom"] == "Zoé" and not result.report.warnings


@pytest.mark.parametrize(
    "junk", ["", "\x00" * 10, "#" * 5000, "##" + " ##" * 3000, "- " * 4000, ":::" * 4000, "\u202e" * 99]
)
def test_the_parser_never_raises(junk):
    parse(junk)


def test_random_bytes_never_raise():
    import random

    generator = random.Random(7)
    for _ in range(200):
        blob = bytes(generator.randrange(256) for _ in range(generator.randrange(400)))
        pm.parse_bytes(blob)
        pm.parse(blob.decode("latin-1"))


# ----------------------------------------------------------------------------------- writing the file


def test_the_template_file_is_never_overwritten(tmp_path):
    target = tmp_path / pm.DEFAULT_NAME
    target.write_text("à moi", encoding="utf-8")
    first_new = pm.write_template(target, "un")
    second_new = pm.write_template(target, "deux")
    assert target.read_text(encoding="utf-8") == "à moi"
    assert first_new.name == "Modele-profil-SeaV (2).md" and second_new.name == "Modele-profil-SeaV (3).md"
    assert first_new.read_text(encoding="utf-8") == "un" and second_new.read_text(encoding="utf-8") == "deux"
    assert pm.free_path(target) == tmp_path / "Modele-profil-SeaV (4).md"


def test_the_template_file_is_utf8_with_unix_line_ends(tmp_path):
    written = pm.write_template(tmp_path / "sous" / "dossier" / "m.md", pm.template(rich_profile()))
    data = written.read_bytes()
    assert b"\r" not in data and not data.startswith(b"\xef\xbb\xbf")
    assert data.decode("utf-8") == pm.template(rich_profile())


# ----------------------------------------------------------------------------------------- no network


@pytest.mark.parametrize("module", ["profile_markdown.py", "profile_import.py", "import_dialog.py"])
def test_the_import_modules_import_nothing_that_reaches_the_network(module):
    tree = ast.parse((SRC / module).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            imported.add(node.module.split(".")[0])
    forbidden = {
        "socket",
        "ssl",
        "urllib",
        "http",
        "requests",
        "httpx",
        "aiohttp",
        "webbrowser",
        "ftplib",
        "smtplib",
        "subprocess",
    }
    assert not imported & forbidden


def test_the_modules_stay_free_of_qt_where_they_must():
    for module in ("profile_markdown.py", "profile_import.py"):
        assert "PySide6" not in (SRC / module).read_text(encoding="utf-8")


def test_the_user_guide_example_is_a_valid_file_with_every_section():
    guide = (SRC.parents[1] / "docs" / "modele-import.md").read_text(encoding="utf-8")
    block = guide.split("```\n", 2)[1]
    result = parse(block)
    assert not (result.report.errors or result.report.warnings or result.report.ignored), result.report.lines()
    assert all(result.report.counts[section.key] for section in pm.SECTIONS)
