"""What the ATS PDF hides is proved on the printed PDF itself (text and link annotations), not on the HTML."""

from __future__ import annotations

import pytest
from pypdf import PdfReader

from seav import engine, model

pytestmark = pytest.mark.slow

MASKED_LINK_LABEL = "Zorglub en ligne"
MASKED_LINK_URL = "https://masque-ats.example.org/lien-secret"
MASKED_PROJECT_NAME = "Projet Fantôme"
MASKED_PROJECT_URL = "https://masque-ats.example.org/projet-fantome"
GRAPHIC_HIDDEN_LABEL = "Lien visible en ATS seulement"
GRAPHIC_HIDDEN_URL = "https://masque-graphique.example.org/ats-seulement"
GRAPHIC_HIDDEN_PROJECT = "Projet Texte Seul"
BANNER_TEXT = "CV · Prénom NOM"  # the footer line printed at the bottom of the graphic layout only


@pytest.fixture
def printed(renderer, workspace):
    """PDF readers of the same CV in both layouts, with one masked link and one masked project."""
    profile = model.load_profile(workspace)
    profile["liens"].append({"label": MASKED_LINK_LABEL, "url": MASKED_LINK_URL, "masquer_ats": True})
    profile["liens"].append({"label": GRAPHIC_HIDDEN_LABEL, "url": GRAPHIC_HIDDEN_URL, "masquer_graphique": True})
    profile["projets"]["meteo"].update(nom=MASKED_PROJECT_NAME, url=MASKED_PROJECT_URL, masquer_ats=True)
    profile["projets"]["quiz"].update(nom=GRAPHIC_HIDDEN_PROJECT, url=GRAPHIC_HIDDEN_URL, masquer_graphique=True)
    model.save_profile(workspace, profile)

    jobs = {
        layout: (engine.render_profile("generaliste", layout=layout), workspace / "output" / f"visibilite_{layout}.pdf")
        for layout in ("visuel", "ats")
    }
    answers = renderer.print_all(list(jobs.values()))
    assert all(ok for ok, _ in answers), answers
    return {layout: PdfReader(pdf) for layout, (_, pdf) in jobs.items()}


def text_of(reader: PdfReader) -> str:
    return "\n".join(page.extract_text() for page in reader.pages)


def links_of(reader: PdfReader) -> list[str]:
    uris = []
    for page in reader.pages:
        for annotation in page.get("/Annots", []):
            action = annotation.get_object().get("/A")
            if action is not None and "/URI" in action:
                uris.append(str(action["/URI"]))
    return uris


def test_masked_link_and_project_are_absent_from_the_ats_pdf(printed):
    ats = printed["ats"]
    text = text_of(ats)
    uris = links_of(ats)
    assert MASKED_LINK_LABEL not in text and "lien-secret" not in text
    assert MASKED_PROJECT_NAME not in text and "projet-fantome" not in text
    assert not any("masque-ats.example.org" in uri for uri in uris)
    assert uris, "the other links of the ATS CV stay clickable"


def test_masked_link_and_project_are_present_in_the_graphic_pdf(printed):
    graphic = printed["visuel"]
    text = text_of(graphic)
    uris = links_of(graphic)
    assert MASKED_LINK_LABEL in text
    assert MASKED_PROJECT_NAME in text
    assert MASKED_LINK_URL in uris
    assert MASKED_PROJECT_URL in uris


def test_ats_pdf_is_plain_text_without_image_or_banner(printed):
    ats, graphic = printed["ats"], printed["visuel"]
    for page in ats.pages:
        resources = page["/Resources"]
        assert not resources.get("/XObject")  # no image, no form: only text and lines
        assert not page.images
    assert BANNER_TEXT not in text_of(ats)
    assert BANNER_TEXT in text_of(graphic)


def test_what_is_hidden_in_the_graphic_format_is_absent_from_the_graphic_pdf_only(printed):
    graphic, ats = printed["visuel"], printed["ats"]
    assert GRAPHIC_HIDDEN_LABEL not in text_of(graphic) and GRAPHIC_HIDDEN_PROJECT not in text_of(graphic)
    assert not any("masque-graphique.example.org" in uri for uri in links_of(graphic))
    assert GRAPHIC_HIDDEN_PROJECT in text_of(ats)
    assert GRAPHIC_HIDDEN_URL in links_of(ats)


# ------------------------------------------------- the selections a CV makes per format (E4), proved on the PDF

CV_ONLY_ATS = "Projet Caché En ATS"
CV_ONLY_GRAPHIC = "Projet Caché En Graphique"
URL_ONLY_ATS = "https://selection.example.org/meteo-ats"
URL_ONLY_GRAPHIC = "https://selection.example.org/biblio-graphique"
CV_HIDDEN_FORMATION = "Diplôme Absent De L’ATS"
CV_HIDDEN_LANGUAGE = "Langue Absente Du Graphique"


@pytest.fixture
def selected(renderer, workspace):
    """The `web` CV printed in both formats, with items hidden in only one of them by the CV's own selections."""
    profile = model.load_profile(workspace)
    profile["projets"]["meteo"].update(nom=CV_ONLY_ATS, url=URL_ONLY_ATS)
    profile["projets"]["bibliotheque"].update(nom=CV_ONLY_GRAPHIC, url=URL_ONLY_GRAPHIC)
    profile["formations"][1]["titre"] = CV_HIDDEN_FORMATION
    profile["langues"][2]["nom"] = CV_HIDDEN_LANGUAGE
    cv = model.load_cv(workspace, "web")
    cv["projets"] = ["meteo", "bibliotheque"]
    model.make_separate(profile, cv, "projets")
    cv["formats"]["ats"]["projets"] = ["bibliotheque"]  # meteo: absent from the ATS PDF
    cv["formats"]["graphique"]["projets"] = ["meteo"]  # bibliotheque: absent from the graphic PDF
    cv["formats"]["ats"]["formations"] = [i for i in cv["formations"] if i != "for-2"]
    cv["formats"]["graphique"]["langues"] = [i for i in cv["langues"] if i != "lan-3"]
    cvs = {cv_id: model.load_cv(workspace, cv_id) for cv_id in model.cv_ids(workspace)} | {"web": cv}
    model.save_model(workspace, profile, cvs)

    jobs = {
        layout: (engine.render_profile("web", layout=layout), workspace / "output" / f"selection_{layout}.pdf")
        for layout in ("visuel", "ats")
    }
    answers = renderer.print_all(list(jobs.values()))
    assert all(ok for ok, _ in answers), answers
    readers = {layout: PdfReader(pdf) for layout, (_, pdf) in jobs.items()}
    return {layout: text_of(reader) + "\n" + "\n".join(links_of(reader)) for layout, reader in readers.items()}


def test_a_project_hidden_only_in_the_ats_selection_is_absent_from_the_ats_pdf_only(selected):
    assert CV_ONLY_ATS not in selected["ats"] and CV_ONLY_ATS in selected["visuel"]
    assert URL_ONLY_ATS not in selected["ats"] and URL_ONLY_ATS in selected["visuel"]  # nor is its link clickable


def test_a_project_hidden_only_in_the_graphic_selection_is_absent_from_the_graphic_pdf_only(selected):
    assert CV_ONLY_GRAPHIC not in selected["visuel"] and CV_ONLY_GRAPHIC in selected["ats"]
    assert URL_ONLY_GRAPHIC not in selected["visuel"] and URL_ONLY_GRAPHIC in selected["ats"]


def test_a_formation_and_a_language_chosen_per_format_are_printed_in_that_format_only(selected):
    assert CV_HIDDEN_FORMATION not in selected["ats"] and CV_HIDDEN_FORMATION in selected["visuel"]
    assert CV_HIDDEN_LANGUAGE not in selected["visuel"] and CV_HIDDEN_LANGUAGE in selected["ats"]
