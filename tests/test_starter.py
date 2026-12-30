"""The starter workspace seeded on first launch: neutral, consistent and renderable."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from seav import engine, model
from seav.workspace import DEMO

PROFILES = ("generaliste", "backend", "logiciel", "web")  # the CVs of the starter workspace
SECTION_IDS = model.BASE_SECTION_IDS  # the starter CVs show the six historical sections and none of the V2 ones

LAYOUTS = ("visuel", "ats")
# Words that would mean the author's own data leaked into the starter files. The personal ones (name, employer,
# school...) live in `tests/private-terms.txt`, one per line, which Git ignores: they must not be published here.
PRIVATE_TERMS = Path(__file__).with_name("private-terms.txt")
LOCAL = PRIVATE_TERMS.read_text(encoding="utf-8").split() if PRIVATE_TERMS.is_file() else []
FORBIDDEN = ("aohane", "gmail", *(word.lower() for word in LOCAL))
MOJIBAKE = ("Ã", "â€", "Â", "\ufffd")


def starter_yaml(relative: str):
    return yaml.safe_load((DEMO / relative).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def data():
    """The starter profile, split in the four pages of the editor, and its CVs."""
    profile = model.load_profile(DEMO)  # (the composed profile: common data and the French library)
    return {
        "profil": {
            key: value for key, value in profile.items() if key not in ("experiences", "competences", "projets")
        },
        "experiences": profile["experiences"],
        "competences": profile["competences"],
        "projets": profile["projets"],
    }


def starter_cv(name: str):
    return starter_yaml(f"cvs/{name}.yaml")


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from strings(key)
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def all_starter_files():
    return sorted(path for path in DEMO.rglob("*") if path.is_file())


@pytest.mark.parametrize("name", PROFILES)
@pytest.mark.parametrize("layout", LAYOUTS)
def test_every_version_renders_in_both_layouts(workspace, name, layout):
    html_path = engine.render_profile(name, final=False, layout=layout)
    html = html_path.read_text(encoding="utf-8")

    assert html_path.name == f"CV_Prenom_{name}_{layout.upper()}.html"
    assert "Prénom NOM" in html
    for section in starter_cv(name)["formats"][model.LAYOUT_ALIASES[layout]]["rubriques"]:
        assert f'data-section="{section}"' in html


def test_the_starter_is_a_valid_v2_workspace_with_the_four_cvs(workspace):
    profile, cvs = model.load_model(workspace)  # validates: every id a CV names exists in the profile

    assert list(cvs) == list(PROFILES)
    assert profile["format_version"] == model.FORMAT_VERSION


@pytest.mark.parametrize("name", PROFILES)
def test_cv_ids_all_exist_in_the_profile(data, name):
    cv = starter_cv(name)
    main = next(item for item in data["experiences"] if item["affichage"] == "missions")

    assert cv["id"] == name and cv["nom"]
    assert cv["template"] in ("visuel.html", "ats.html")
    assert int(cv.get("max_pages", 1)) >= 1
    assert cv["experiences"][0]["id"] == main["id"]
    assert set(cv["experiences"][0]["missions"]) <= set(main["missions"])
    assert set(cv["competences"]) <= set(data["competences"])
    assert set(cv["projets"]) <= set(data["projets"])
    for key in ("competences", "projets", "formations", "langues"):
        assert len(cv[key]) == len(set(cv[key])), f"doublon dans {name}/{key}"
    assert len(cv["experiences"][0]["missions"]) == len(set(cv["experiences"][0]["missions"]))


@pytest.mark.parametrize("name", PROFILES)
def test_section_lists_are_valid_and_complete(name):
    cv = starter_cv(name)

    for layout in model.FORMATS:
        sections = cv["formats"][layout]["rubriques"]
        assert model.check(model.load_profile(DEMO), {name: model.normalise_cv(cv)}) == []
        assert sorted(sections) == sorted(SECTION_IDS)


def test_skill_groups_use_numbered_ids_and_item_lists(data):
    assert list(data["competences"]) == [f"#{n}" for n in range(1, len(data["competences"]) + 1)]
    for group in data["competences"].values():
        assert group["titre"].strip()
        assert group["elements"] and all(item["texte"].strip() for item in group["elements"])
        assert all(set(item) == {"id", "texte"} for item in group["elements"])
    chips = [item["id"] for group in data["competences"].values() for item in group["elements"]]
    assert chips == [f"ele-{n}" for n in range(1, len(chips) + 1)]


def test_projects_carry_every_field_the_editor_shows(data):
    for project in data["projets"].values():
        assert set(project) == set(model.PROJECT_SPEC)
        assert isinstance(project["masquer_ats"], bool) and isinstance(project["masquer_graphique"], bool)
        assert project["nom"] and project["description"]


def test_portfolio_link_is_hidden_in_ats_like_the_original(workspace, data):
    portfolio = next(link for link in data["profil"]["liens"] if link["label"] == "Portfolio")
    assert portfolio["masquer_ats"] is True and portfolio["masquer_graphique"] is False
    assert data["projets"]["portfolio"]["masquer_ats"] is True

    ats = engine.render_profile("web", layout="ats").read_text(encoding="utf-8")
    visual = engine.render_profile("generaliste", layout="visuel").read_text(encoding="utf-8")

    assert "mon-portfolio" not in ats
    assert "mon-portfolio" in visual
    assert "linkedin.com/in/votre-profil" in ats


def test_starter_is_free_of_the_authors_personal_data():
    for path in all_starter_files():
        text = path.read_text(encoding="utf-8").casefold()
        for word in FORBIDDEN:
            assert word not in text, f"{word!r} dans {path.name}"


def test_starter_contact_details_are_obvious_placeholders(data):
    profile = data["profil"]

    assert profile["nom"] == "Prénom NOM"
    assert profile["email"].endswith("@example.com")
    assert re.fullmatch(r"\+33 6( 00){4}", profile["telephone"])
    assert profile["github"] == ""


def test_github_label_comes_from_the_users_link_and_no_author_text_is_printed(workspace):
    profile = model.load_profile(workspace)
    profile["github"] = "https://github.com/camille/"
    model.save_profile(workspace, profile)
    for layout in ("visuel", "ats"):
        html = engine.render_profile("generaliste", layout=layout).read_text(encoding="utf-8")
        assert '<a href="https://github.com/camille/">github.com/camille</a>' in html
        assert "AoHaneX" not in html
        assert "PYTHON · BACKEND" not in html


def test_all_strings_are_clean_printable_french(data):
    documents = {**data, **{name: starter_cv(name) for name in PROFILES}}
    for label, document in documents.items():
        for text in strings(document):
            assert text.isprintable(), f"caractère de contrôle dans {label} : {text!r}"
            assert text == text.strip(), f"espace en trop dans {label} : {text!r}"
            assert "  " not in text, f"double espace dans {label} : {text!r}"
            assert not any(bad in text for bad in MOJIBAKE), f"encodage douteux dans {label} : {text!r}"
            assert "'" not in text, f"apostrophe droite dans {label} : {text!r}"


def test_starter_files_are_utf8_without_bom():
    for path in all_starter_files():
        raw = path.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf")
        raw.decode("utf-8")


def test_starter_renders_as_draft_and_final_export_asks_for_the_users_data(workspace):
    with pytest.raises(ValueError, match="Remplacer les informations d’exemple"):
        engine.render_profile("generaliste", final=True)
    assert engine.render_profile("generaliste", final=False).is_file()


def test_final_export_passes_once_the_confirmation_list_is_emptied(workspace):
    profile = model.load_profile(workspace)
    profile["a_confirmer"] = []
    model.save_profile(workspace, profile)

    for name in PROFILES:
        for layout in LAYOUTS:
            assert engine.render_profile(name, final=True, layout=layout).is_file()


def test_no_placeholder_marker_would_block_the_final_export(data):
    text = yaml.safe_dump(data, allow_unicode=True).lower()

    assert "à confirmer" not in text
    assert "à compléter" not in text
