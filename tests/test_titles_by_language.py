"""The standard section titles, the page language and the checks follow the language of the CV; what the person typed is
never translated; a section with nothing to print has no title (and no check misses it)."""

from __future__ import annotations

import zipfile

import pytest

from seav import checks, docx_export, engine, model


def documents_in(language: str, cv_id: str = "web") -> dict:
    documents = engine.load_documents(cv_id)
    documents["cv"]["langue"] = language
    return documents


def render(documents: dict, layout: str) -> str:
    return str(engine.render_html(documents["cv"]["id"], documents, layout=layout))


def test_the_standard_titles_and_the_page_language_follow_the_language_of_the_cv(workspace):
    english = documents_in("en")
    ats, graphic = render(english, "ats"), render(english, "visuel")
    assert '<html lang="en">' in ats and "<h2>Professional experience</h2>" in ats and "<h2>Profile</h2>" in ats
    assert "<h2>Skills</h2>" in ats and "<h2>Technical skills</h2>" in graphic
    assert "Expériences professionnelles" not in ats and "Compétences" not in graphic
    assert "<h2>Berufserfahrung</h2>" in render(documents_in("de"), "ats")
    french = render(documents_in("fr"), "ats")
    assert '<html lang="fr">' in french and "<h2>Expériences professionnelles</h2>" in french


def test_custom_titles_and_typed_text_are_never_translated(workspace):
    english = documents_in("en")
    english["cv"]["titres_rubriques"] = {"experiences": "Career"}
    english["cv"]["accroche"] = "Une accroche écrite en français."
    page = render(english, "ats")
    assert "<h2>Career</h2>" in page and "Professional experience" not in page
    assert "Une accroche écrite en français." in page
    assert "<h2>Education</h2>" in page  # the other titles are the language's own


def test_the_word_file_and_the_checks_use_the_same_titles(workspace, tmp_path):
    english = documents_in("en")
    path = docx_export.write_cv(english["profil"], english["cv"], tmp_path)
    with zipfile.ZipFile(path) as package:
        text = package.read("word/document.xml").decode("utf-8")
    assert "Professional experience" in text and "Expériences professionnelles" not in text
    cv = model.normalise_cv(english["cv"])
    assert model.heading_titles(cv)["experiences"] == "Professional experience"
    found = ["Profile", "Professional experience", "Education"]
    printed = model.printed_sections(english["profil"], cv, "ats")
    assert engine.missing_sections(" ".join(found), ["experiences", "formation"], model.heading_titles(cv)) == []
    assert engine.missing_sections("Expériences professionnelles", ["experiences"], model.heading_titles(cv)) == [
        "Professional experience"
    ]
    assert "experiences" in printed


def test_a_section_switched_on_with_every_item_hidden_has_no_title_and_is_not_reported_missing(workspace):
    documents = engine.load_documents("web")
    cv = documents["cv"]
    cv["formats"]["ats"]["rubriques"].append("certifications")
    cv["formats"]["ats"]["certifications"] = []  # the section is on, every certification is hidden in this format
    page = render(documents, "ats")
    assert 'data-section="certifications"' not in page
    assert "certifications" in cv["formats"]["ats"]["rubriques"]  # the setting stays in the editor
    assert "certifications" not in model.printed_sections(documents["profil"], cv, "ats")
    findings = checks.check_cv(documents["profil"], cv, html={"ats": page})
    assert not [f for f in findings if f.id.startswith("ats-rubrique-absente")]
    empty = [f for f in findings if f.id.startswith("rubrique-vide:certifications")]
    assert empty and "ni son titre" in empty[0].explanation


def test_a_hidden_mission_disappears_only_from_the_format_that_hides_it(workspace):
    documents = engine.load_documents("web")
    experience = documents["profil"]["experiences"][0]
    hidden_id, hidden_text = next(iter(experience["missions"].items()))
    kept = [mission for mission in experience["missions"] if mission != hidden_id]
    documents["cv"]["formats"]["ats"]["experiences"] = [{"id": experience["id"], "missions": kept}]
    assert hidden_text not in render(documents, "ats")
    assert hidden_text in render(documents, "visuel")


@pytest.mark.parametrize("language", ["en", "de", "es", "it"])
def test_every_supported_content_language_has_a_complete_table(language):
    assert set(model.DEFAULT_TITLES[language]) == set(model.SECTION_IDS)
    assert language in model.TECHNICAL_SKILLS
