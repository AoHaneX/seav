"""The themes through the engine: the ATS page only follows what it always followed, Bubble paints its own banner, and
every theme prints (real PDF engine, slow)."""

from __future__ import annotations

import copy

import pytest
from pypdf import PdfReader

from seav import engine, model, themes

CV = "generaliste"
FULL = [item for item in themes.builtin_themes() if item.scope == themes.FULL]
ATS_PARTS = ("police", "echelle", "marges", "espacement", "densite")  # what the ATS page follows (and the breaks)


def html(workspace, layout: str, block: dict | None) -> str:
    profile, cvs = model.load_model(workspace)
    cv = copy.deepcopy(cvs[CV])
    if block:
        cv["apparence"] = block
    return engine.render_html(CV, {"profil": profile, "cv": cv, "images": {}}, layout=layout)


@pytest.mark.parametrize("item", FULL, ids=lambda item: item.id)
def test_a_theme_changes_the_ats_page_only_through_what_it_follows(workspace, item):
    block, _ = themes.apply_to_block(None, item)
    followed = {key: value for key, value in block.items() if key in ATS_PARTS}
    assert html(workspace, "ats", block) == html(workspace, "ats", followed)


def test_bubble_paints_its_gradient_without_the_top_rule_and_a_cv_without_theme_does_not(workspace):
    block, _ = themes.apply_to_block(None, themes.find(workspace, "bubble"))
    page = html(workspace, "visuel", block)
    assert "linear-gradient(135deg, #00192d, #021426)" in page and "header { background: linear-gradient" in page
    assert "border-top: 0" in page
    assert "header { background: linear-gradient" not in html(workspace, "visuel", None)


def test_the_surtitre_is_printed_by_the_graphic_page_only(workspace):
    profile, cvs = model.load_model(workspace)
    cv = {**copy.deepcopy(cvs[CV]), "surtitre": "PYTHON · BACKEND"}
    page = engine.render_html(CV, {"profil": profile, "cv": cv, "images": {}}, layout="visuel")
    assert 'class="kicker"' in page and "PYTHON · BACKEND" in page
    assert "PYTHON · BACKEND" not in engine.render_html(CV, {"profil": profile, "cv": cv, "images": {}}, layout="ats")


@pytest.mark.slow
@pytest.mark.parametrize("item", FULL, ids=lambda item: item.id)
def test_every_theme_prints_in_both_formats_without_an_image_in_the_ats_file(renderer, workspace, item):
    block, _ = themes.apply_to_block(None, item)
    jobs, names = [], {}
    for layout in ("visuel", "ats"):
        path = workspace / "output" / f"theme_{item.id}_{layout}.html"
        path.write_text(html(workspace, layout, block), encoding="utf-8")
        jobs.append((path, path.with_suffix(".pdf")))
        names[layout] = path.with_suffix(".pdf")
    answers = renderer.print_all(jobs)
    assert all(ok for ok, _payload in answers), answers
    graphic, ats = PdfReader(names["visuel"]), PdfReader(names["ats"])
    assert "Prénom NOM" in graphic.pages[0].extract_text() and "Prénom NOM" in ats.pages[0].extract_text()
    assert sum(len(page.images) for page in ats.pages) == 0
