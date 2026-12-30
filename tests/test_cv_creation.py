"""E4 (V3): empty CVs, the model choice, duplication, library isolation and section titles (pure, no Qt, no network)."""

from __future__ import annotations

import copy
import socket
from pathlib import Path

import pytest

from seav import checks, cv_manager, engine, libraries, model, progress
from seav.workspace import DEMO, ensure_workspace

SELECTION_KEYS = (
    "experiences",
    "competences",
    "projets",
    "formations",
    "langues",
    "certifications",
    "centres_interet",
    "competences_transversales",
    "complements",
)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network access")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return ensure_workspace(tmp_path / "SeaV", DEMO)


@pytest.fixture
def loaded(root: Path):
    return model.load_model(root)


@pytest.fixture
def ws(tmp_path: Path):
    return model.load_workspace(ensure_workspace(tmp_path / "SeaV", DEMO))


# ------------------------------------------------------------------------------------------ the empty CV


def test_the_model_choice_is_sparse_and_the_summary_readable():
    assert cv_manager.look_block() == {}  # the current look: no block at all
    assert cv_manager.look_block("moderne", 2) == {}
    assert cv_manager.look_block("sobre", 1) == {"modele": {"style": "sobre", "colonnes": 1}}
    assert cv_manager.look_block("professionnel", 2) == {"modele": {"style": "professionnel"}}
    assert cv_manager.look_summary({}) == "Moderne · 2 colonnes"
    assert cv_manager.look_summary({"apparence": cv_manager.look_block("sobre", 1)}) == "Sobre · 1 colonne"


def test_an_empty_cv_selects_nothing_prints_nothing_of_the_library_and_is_valid(loaded):
    profile, cvs = loaded
    look = cv_manager.look_block("sobre", 1)
    cv = cv_manager.blank_cv(profile, "neuf", "Neuf", 5, "fr", look)

    assert cv["langue"] == "fr" and cv["apparence"] == look
    assert model.normalise_cv(cv) == cv
    model.validate(profile, {"neuf": cv})
    for layout in ("graphique", "ats"):
        context = model.resolve_composed(profile, cv, layout)
        assert all(context[key] == [] for key in SELECTION_KEYS), layout  # the library is not shown by default
    assert cv_manager.is_empty(profile, cv) and not cv_manager.is_empty(profile, cvs["web"])
    assert all(chosen == 0 for chosen, _ in cv_manager.selected_counts(profile, cv).values())


def test_an_empty_cv_of_an_empty_library_is_not_offered_the_assistant(loaded):
    profile, _ = loaded
    nothing = model.normalise_profile({})
    assert not cv_manager.is_empty(nothing, cv_manager.blank_cv(nothing, "x", "X"))


def test_show_everything_fills_every_kind_in_library_order_and_clears_overrides(loaded):
    profile, _ = loaded
    cv = cv_manager.blank_cv(profile, "neuf", "Neuf", langue="fr")
    cv["formats"]["ats"]["formations"] = []  # a leftover own list would keep hiding

    cv_manager.select_everything(profile, cv)

    counts = cv_manager.selected_counts(profile, cv)
    assert all(chosen == total for chosen, total in counts.values()) and not cv_manager.is_empty(profile, cv)
    assert [entry["id"] for entry in cv["experiences"]] == [item["id"] for item in profile["experiences"]]
    assert "formations" not in cv["formats"]["ats"]
    model.validate(profile, {"neuf": model.normalise_cv(cv)})


def test_a_new_cv_and_show_everything_leave_the_links_of_the_header_to_all(loaded):
    profile, _ = loaded
    cv = cv_manager.blank_cv(profile, "neuf", "Neuf", langue="fr")
    assert "liens" not in cv  # the header keeps its links: an empty CV is empty of the library, not of its contacts

    cv["liens"], cv["formats"]["ats"]["liens"] = [], []
    cv_manager.select_everything(profile, cv)

    assert "liens" not in cv and "liens" not in cv["formats"]["ats"]


def test_a_duplicate_copies_look_settings_order_and_selections_and_leaves_the_source_identical(loaded):
    profile, cvs = loaded
    source = cvs["web"]
    source["apparence"] = cv_manager.look_block("professionnel", 1)
    source["titres_rubriques"] = {"experiences": "Parcours"}
    source["formats"]["ats"]["projets"] = list(source["projets"][:1])
    model.make_separate(profile, source, "formation")
    before_text, before = model.dumps(source), copy.deepcopy(source)

    copy_of = cv_manager.duplicate_cv(source, "web-2", "Web 2", 9)
    copy_of["experiences"][0]["missions"].append("x")
    copy_of["titres_rubriques"]["experiences"] = "Autre"

    assert model.dumps(source) == before_text and source == before  # byte-identical
    fresh = cv_manager.duplicate_cv(source, "web-3", "Web 3", 9)
    assert fresh["langue"] == source["langue"] and fresh["apparence"] == source["apparence"]
    assert fresh["formats"] == source["formats"] and fresh["titres_rubriques"] == {"experiences": "Parcours"}
    assert fresh["experiences"] == source["experiences"]


# ------------------------------------------------------------------------------------- library isolation


def _two_languages(ws: model.Workspace) -> model.Workspace:
    """fr + en with DIFFERENT ids and texts in en, and one CV of each language."""
    two = libraries.duplicate(ws, "fr", "en", "English")
    en = two.libraries["en"]
    for item in en["experiences"]:
        old = item["id"]
        item["id"] = old.replace("exp-", "xp-")
        item["poste"] = "English " + item["poste"]
    en["formations"][0]["id"] = "edu-1"
    profile = model.compose(two.common, en)
    cv = cv_manager.blank_cv(profile, "web-en", "Web EN", order=9, langue="en")
    cv_manager.select_everything(profile, cv)
    two.cvs["web-en"] = model.normalise_cv(cv)
    return two


def test_a_cv_of_one_language_only_shows_the_items_of_its_library(ws):
    two = _two_languages(ws)
    assert model.check_workspace(two) == []
    html_fr = model.resolve(two.common, two.libraries["fr"], two.cvs["web"], "ats")
    html_en = model.resolve(two.common, two.libraries["en"], two.cvs["web-en"], "ats")
    assert all(not job["poste"].startswith("English") for job in html_fr["experiences"])
    assert html_en["experiences"] and all(job["poste"].startswith("English") for job in html_en["experiences"])


def test_a_selection_that_points_into_another_language_is_refused(ws):
    two = _two_languages(ws)
    mixed = copy.deepcopy(two)
    mixed.cvs["web-en"]["formations"] = ["for-1"]  # an id of the French library only
    problems = model.check_workspace(mixed)
    assert any("web-en" in problem and "for-1" in problem and "n’existe pas" in problem for problem in problems)
    other_way = copy.deepcopy(two)
    other_way.cvs["web"]["experiences"] = [{"id": "xp-1", "missions": []}]  # an id of the English library only
    assert any("web.yaml" in problem and "xp-1" in problem for problem in model.check_workspace(other_way))


def test_a_new_item_is_hidden_in_every_cv_for_every_kind(ws):
    two = _two_languages(ws)
    en = two.libraries["en"]
    previous = copy.deepcopy(en)
    en["formations"].append({**model.blank_item("formations", "edu-9"), "titre": "New"})
    en["langues"].append({**model.blank_item("langues", "lang-9"), "nom": "Latin"})
    en["certifications"].append(model.blank_item("certifications", "cer-9"))
    en["centres_interet"].append(model.blank_item("centres_interet", "cen-9"))
    en["competences_transversales"].append(model.blank_item("competences_transversales", "tra-9"))
    en["complements"].append(model.blank_item("complements", "com-9"))
    en["projets"]["neuf"] = {**model.PROJECT_SPEC, "nom": "Neuf"}
    new_experience = {**model.blank_item("experiences", "xp-9"), "missions": {"m": "x"}}
    en["experiences"].append(new_experience)

    followed = model.propagate(en, two.cvs, previous, "en")["web-en"]

    assert followed == two.cvs["web-en"] or all(
        "9" not in str(followed[key]) and "neuf" not in str(followed[key]) for key in SELECTION_KEYS
    )
    for key in ("formations", "langues", "projets", "certifications", "centres_interet", "complements"):
        assert not {"edu-9", "lang-9", "neuf", "cer-9", "cen-9", "com-9"} & set(followed.get(key, ()))
    assert "tra-9" not in followed.get("competences_transversales", ())
    assert all(entry["id"] != "xp-9" for entry in followed["experiences"])


# --------------------------------------------------------------------------------------- section titles


def _html(root, workspace_cv, layout):
    profile, cvs = workspace_cv
    theme = (root / "styles/theme.css").read_text(encoding="utf-8")
    return engine.render_html("generaliste", {"profil": profile, "cv": cvs["generaliste"]}, theme, layout=layout)


def test_a_custom_title_reaches_both_layouts_escaped_and_nothing_else_changes(root, loaded):
    profile, cvs = loaded
    plain = {layout: _html(root, loaded, layout) for layout in ("visuel", "ats")}
    cvs["generaliste"]["titres_rubriques"] = {"experiences": 'Parcours <b>&</b> "missions"', "competences": "Outils"}

    for layout in ("visuel", "ats"):
        html = _html(root, loaded, layout)
        assert "Parcours &lt;b&gt;&amp;&lt;/b&gt; &#34;missions&#34;" in html and "<b>&amp;</b>" not in html
        assert "<h2>Outils</h2>" in html and "Expériences professionnelles</h2>" not in html
        assert html != plain[layout]
    cvs["generaliste"]["titres_rubriques"] = {}
    assert {
        layout: _html(root, loaded, layout) for layout in ("visuel", "ats")
    } == plain  # none custom: identical bytes
    context = model.resolve_composed(profile, model.normalise_cv(cvs["generaliste"]), "ats")
    assert context["titres"] == {}


def test_only_the_titles_a_cv_changed_are_in_the_context_and_blank_ones_are_ignored(loaded):
    profile, cvs = loaded
    cv = cvs["generaliste"]
    cv["titres_rubriques"] = {"formation": "  Cursus   scolaire ", "langues": "   ", "inconnue": "x", "projets": 5}
    assert model.custom_titles(cv) == {"formation": "Cursus scolaire"}
    assert model.section_title(cv, "formation") == "Cursus scolaire"
    assert model.section_title(cv, "langues") == model.SECTION_LABELS["langues"]
    assert model.resolve_composed(profile, cv, "graphique")["titres"] == {"formation": "Cursus scolaire"}


@pytest.mark.parametrize(
    ("value", "reason"),
    [("x" * 61, "trop long"), ("a\x00b", "caractère"), (12, "pas un texte"), ("a\u202eb", "caractère")],
)
def test_a_bad_title_is_refused_in_french_naming_the_file(loaded, value, reason):
    profile, cvs = loaded
    cv = cvs["web"]
    cv["titres_rubriques"] = {"experiences": value}
    problems = model.check(profile, {"web": cv})
    assert any("web.yaml" in p and "experiences" in p and reason in p for p in problems)
    cv["titres_rubriques"] = {"inconnue": "x"}
    assert any("n’existe pas" in p for p in model.check(profile, {"web": cv}))
    cv["titres_rubriques"] = {"experiences": "x" * 60}
    assert model.check(profile, {"web": cv}) == []


def test_the_pdf_headings_looked_for_are_the_effective_titles(loaded):
    _, cvs = loaded
    titles = {"experiences": "Parcours professionnel", "formation": "Cursus"}
    text = "Profil\nParcours\nprofessionnel\nCursus\nProjets"  # a long heading may wrap in the PDF
    assert engine.missing_sections(text, ["profil", "experiences", "formation", "projets"], titles) == []
    assert engine.missing_sections("Profil\nExpériences professionnelles", ["experiences"], titles) == [
        "Parcours professionnel"
    ]  # the standard title no longer counts
    assert engine.missing_sections("Expériences professionnelles", ["experiences"]) == []
    assert model.custom_titles({"titres_rubriques": titles}) == titles


def test_the_quality_checks_follow_the_effective_titles(loaded):
    profile, cvs = loaded
    cv = model.normalise_cv(cvs["web"])
    cv["titres_rubriques"] = {"experiences": "Parcours"}
    ats = checks.ats_html(profile, cv)
    assert "<h2>Parcours</h2>" in ats
    findings = checks.check_cv(profile, cv, html={"ats": ats})
    assert not [f for f in findings if f.id == "ats-rubrique-absente"]  # the custom heading is found, not missing
    broken = checks.audit_ats_html(ats.replace("<h2>Parcours</h2>", "<h2>Autre</h2>"), profile, cv)
    absent = [f for f in broken if f.id == "ats-rubrique-absente"]
    assert absent and "Parcours" in absent[0].explanation


def test_an_unusual_custom_ats_title_is_a_conseil_that_never_blocks(loaded):
    profile, cvs = loaded
    cv = model.normalise_cv(cvs["web"])
    cv["titres_rubriques"] = {
        "experiences": "Le long chemin professionnel que j’ai parcouru depuis mes débuts",
        "formation": "★ ✦ 2024",
        "langues": "   ",
        "projets": "Réalisations",
    }
    found = {f.id: f for f in checks.check_cv(profile, cv) if f.id.startswith("ats-titre-inhabituel")}

    assert set(found) == {f"ats-titre-inhabituel:{section}:ats" for section in ("experiences", "formation", "langues")}
    assert all(f.severity == checks.CONSEIL and f.format == checks.ATS for f in found.values())
    assert "caractères" in found["ats-titre-inhabituel:experiences:ats"].explanation
    assert "aucune lettre" in found["ats-titre-inhabituel:formation:ats"].explanation
    assert not [f for f in checks.check_cv(profile, cv) if f.severity == checks.BLOQUANT and "titre" in f.id]
    assert (
        checks.unusual_titles({"titres_rubriques": {"projets": "Réalisations", "formation": "Études"}}, SELECTION_KEYS)
        == []
    )
    cv["titres_rubriques"] = {}
    assert not [f for f in checks.check_cv(profile, cv) if "titre-inhabituel" in f.id]


def test_the_home_progress_says_so_while_every_cv_is_empty():
    """The profile steps count the library; the last one also wants a CV that shows something."""
    profile = model.normalise_profile(
        {
            "nom": "Ada Martin",
            "email": "ada.martin@mail.fr",
            "telephone": "06 12 34 56 78",
            "formations": [{"id": "for-1", "titre": "Master", "organisme": "Lyon", "periode": "2023"}],
        }
    )
    empty = cv_manager.blank_cv(profile, "vide", "Vide", langue="fr")
    export = progress.steps(profile, {"vide": empty})[-1]
    assert (
        not export.done
        and "n’affichent encore rien" in export.hint
        and (export.space, export.section) == ("cvs", "vide")
    )
    chosen = copy.deepcopy(empty)
    chosen["formations"] = ["for-1"]
    assert progress.steps(profile, {"vide": chosen})[-1].done
    assert progress.steps(profile, {"vide": empty, "autre": chosen})[-1].done  # one CV that shows something is enough
