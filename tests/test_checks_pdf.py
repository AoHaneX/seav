"""Layout checks on real print runs (Qt WebEngine): the culprit of a refusal is named, the measure is reported."""

from __future__ import annotations

from dataclasses import replace

import pytest
from pypdf import PdfReader

from seav import checks, engine, model, pdf_engine

pytestmark = pytest.mark.slow


@pytest.fixture
def measures(renderer):
    got: list[tuple] = []
    renderer.measured.connect(lambda html, measure: got.append((html, measure)))
    return got


def write_html(path, body, style=""):
    path.write_text(f"<!doctype html><meta charset=utf-8><style>{style}</style>{body}", encoding="utf-8")
    return path


def entry(title, lines=1):
    return f'<div class="entry"><h3>{title}</h3>' + "<p>ligne</p>" * lines + "</div>"


def test_a_clipped_column_refusal_names_the_entry_and_the_section(renderer, measures, tmp_path):
    body = (
        '<article class="page"><div class="columns"><main></main><aside>'
        '<section data-section="projets"><h2>Projets</h2>'
        + entry("Premier projet", 3)
        + entry("Météo locale", 60)
        + "</section>"
        + '<section data-section="langues"><h2>Langues</h2>'
        + entry("Français", 5)
        + "</section></aside></div></article>"
    )
    html = write_html(tmp_path / "coupe.html", body, ".columns{height:40mm;overflow:hidden}")

    [(ok, payload)] = renderer.print_all([(html, tmp_path / "coupe.pdf")])

    assert not ok and payload.startswith(pdf_engine.MESSAGE_CLIPPED)
    assert "À l’origine :" in payload
    assert "colonne de droite" in payload and "« Météo locale »" in payload and "« Langues »" in payload
    [(path, measure)] = measures
    assert path == html and measure.verdict == "clipped" and measure.layout == checks.GRAPHIQUE
    assert {b.title for b in measure.boxes} >= {"Projets", "Météo locale", "Langues"}
    [finding] = checks._measure_findings({"id": "x", "max_pages": 1}, checks.GRAPHIQUE, measure, {})
    assert finding.id.startswith("colonne-coupee") and finding.target == checks.Target(
        checks.SPACE_CVS, cv="x", section="projets"
    )
    assert not (tmp_path / "coupe.pdf").exists()


def test_a_cut_header_refusal_names_the_header_part(renderer, measures, tmp_path):
    style = "header{height:10mm;overflow:hidden}h1,p{margin:0;font-size:10px}"
    body = '<article class="page"><header><h1>Nom</h1>' + '<p class="contacts">contact</p>' * 30 + "</header></article>"
    [(ok, payload)] = renderer.print_all([(write_html(tmp_path / "e.html", body, style), tmp_path / "e.pdf")])
    assert not ok and payload.startswith(pdf_engine.MESSAGE_HEADER)
    assert "Dans l’en-tête, la bande de l’en-tête coupe vos coordonnées." in payload
    assert measures[0][1].verdict == "header"


def test_a_wide_entry_refusal_names_the_entry(renderer, measures, tmp_path):
    body = (
        '<article class="page"><section data-section="projets"><h2>Projets</h2>'
        '<div class="entry"><h3>Météo locale</h3><p>' + "x" * 400 + "</p></div></section></article>"
    )
    style = ".page{width:50mm;word-break:keep-all;white-space:nowrap}"
    [(ok, payload)] = renderer.print_all([(write_html(tmp_path / "l.html", body, style), tmp_path / "l.pdf")])
    assert not ok and payload.startswith(pdf_engine.MESSAGE_OVERFLOW)
    assert "le projet « Météo locale »" in payload


def test_a_refusal_with_nothing_to_name_keeps_the_plain_message(renderer, tmp_path):
    body = '<article class="page">' + "x" * 400 + "</article>"
    html = write_html(tmp_path / "t.html", body, ".page{width:50mm;white-space:nowrap}")
    [(ok, payload)] = renderer.print_all([(html, tmp_path / "t.pdf")])
    assert not ok and payload == pdf_engine.MESSAGE_OVERFLOW


def test_a_fitting_page_is_measured_without_any_refusal(renderer, measures, tmp_path):
    body = (
        '<article class="page"><section data-section="projets"><h2>Projets</h2>'
        + entry("Un projet")
        + "</section></article>"
    )
    [(ok, payload)] = renderer.print_all([(write_html(tmp_path / "ok.html", body), tmp_path / "ok.pdf")])
    assert ok, payload
    assert len(measures) == 1 and measures[0][1].verdict == "ok"


def test_an_ats_cv_over_its_page_count_names_the_section_that_runs_over(renderer, measures, workspace):
    profile = model.load_profile(workspace)
    for number in range(14):
        profile["experiences"].append(
            {
                "id": f"exp-extra-{number}",
                "poste": f"Poste numéro {number}",
                "entreprise": "Atelier",
                "periode": "2020",
                "affichage": "description",
                "description": "Une description assez longue pour prendre de la place sur la page. " * 3,
                "missions": {},
            }
        )
    cv = model.load_cv(workspace, "generaliste")
    cv["experiences"] += [{"id": f"exp-extra-{n}", "missions": []} for n in range(14)]
    model.save_profile(workspace, profile)
    model.save_cv(workspace, cv)

    html = engine.render_profile("generaliste", layout="ats")
    pdf = html.with_suffix(".pdf")
    [(ok, payload)] = renderer.print_all([(html, pdf)])
    assert ok, payload
    pages = len(PdfReader(pdf).pages)
    assert pages > 1
    measure = replace(measures[0][1], pages=pages)

    findings = checks._measure_findings(model.load_cv(workspace, "generaliste"), checks.ATS, measure, {})
    [finding] = [f for f in findings if f.id.startswith("depasse-pages")]
    assert finding.severity == checks.BLOQUANT
    assert f"il en fait {pages}" in finding.title
    assert "continue sur la page 2" in finding.explanation or "se trouve entièrement sur la page" in finding.explanation
    assert "Expériences professionnelles" in finding.explanation or "Projets" in finding.explanation
    assert finding.target and finding.target.space == checks.SPACE_CVS


def test_the_starter_graphic_page_is_measured_in_its_columns_and_header(renderer, measures, workspace):
    html = engine.render_profile("generaliste", layout="visuel")
    [(ok, payload)] = renderer.print_all([(html, html.with_suffix(".pdf"))])
    assert ok, payload
    measure = measures[0][1]
    assert measure.layout == checks.GRAPHIQUE and measure.verdict == "ok"
    assert measure.column_bottom and measure.column_content and 0.2 < (checks.fill_ratio(measure) or 0) < 1.0
    assert {part.part for part in measure.header} >= {"nom", "contacts"}
    assert not any(part.cut or part.wide for part in measure.header)
    assert any(box.title == "Projets" and box.kind == "section" for box in measure.boxes)


def test_measuring_leaves_the_printed_page_and_the_text_scale_alone(renderer, measures, workspace):
    """The measure reads the page in a temporary A4 state and restores it: the PDF is the same size as the sheet says."""
    html = engine.render_profile("generaliste", layout="ats")
    pdf = html.with_suffix(".pdf")
    [(ok, payload)] = renderer.print_all([(html, pdf)])
    assert ok, payload
    assert [round(float(side)) for side in PdfReader(pdf).pages[0].mediabox[2:]] == [595, 842]
    assert measures
