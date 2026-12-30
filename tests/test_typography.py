"""The sizes SeaV announces are the sizes the pages declare (ADR 0026): a stylesheet that drifts breaks these."""

from __future__ import annotations

import pytest

from seav import checks, engine, typography


def declared(workspace, fmt, **look):
    documents = engine.load_documents("generaliste")
    if look:
        documents["cv"]["apparence"] = look
    html = engine.render_html("generaliste", documents, layout="visuel" if fmt == "graphique" else "ats")
    theme = (engine.ROOT / "styles/theme.css").read_text(encoding="utf-8")
    return documents["cv"], theme, typography.rendered(html)


@pytest.mark.parametrize("fmt", ["graphique", "ats"])
@pytest.mark.parametrize(
    "look",
    [
        {},
        {"echelle": {"graphique": 0.85, "ats": 0.85}},
        {"densite": {"mode": "personnalise", "perso": {"texte": 120}}},
        {"densite": {"mode": "personnalise", "perso": {"texte": 90}}},
    ],
    ids=["base", "smaller-scale", "denser-text", "lighter-text"],
)
def test_configured_sizes_are_the_ones_the_page_declares(workspace, fmt, look):
    cv, theme, page = declared(workspace, fmt, **look)
    configured = checks.effective_sizes(cv, fmt, theme)
    assert set(configured) - set(page) <= {"surtitre"}  # only a CV that has a surtitre prints one
    for name, pt in page.items():
        assert pt == pytest.approx(configured[name], abs=0.006), name


def test_the_graphic_header_never_grows_with_the_density(workspace):
    cv, theme, _ = declared(workspace, "graphique", densite={"mode": "personnalise", "perso": {"texte": 128}})
    sizes = checks.effective_sizes(cv, "graphique", theme)
    scale = checks.text_scale(cv, "graphique", theme, with_density=False)
    assert sizes["nom"] == pytest.approx(typography.base("graphique")["nom"] * scale, abs=0.01)
    assert sizes["texte"] == pytest.approx(typography.base_pt("graphique") * scale * 1.28, abs=0.01)


def test_the_running_text_is_what_the_sheets_print():
    assert typography.base_pt("graphique") == 7.35
    assert typography.base_pt("ats") == 8.8
    assert "surtitre" not in typography.base("ats")


def test_the_print_script_reads_every_element_it_can_name():
    from seav import pdf_engine

    assert '"texte": "body"' in pdf_engine.MEASURE_SCRIPT and "__SELECTORS__" not in pdf_engine.MEASURE_SCRIPT
