"""The appearance through the real PDF engine: the ATS file stays free of images, the graphic one keeps its text and links."""

from __future__ import annotations

import copy

import pytest
from pypdf import PdfReader
from test_images import synthetic
from test_pdf import link_targets

from seav import appearance_model, engine, image_tools, model
from seav.crop import CropBox

pytestmark = pytest.mark.slow
CV = "generaliste"
PHOTO, BANNER = "img-0000aaaa", "img-0000bbbb"
EVERYTHING = {
    "modele": {"style": "professionnel", "colonnes": 2},
    "banniere": {"type": "image", "image": BANNER, "moyenne": "#2a5aa0"},
    "photo": {"afficher": True, "forme": "rond"},
    "couleurs": {"navy": "#123456"},
    "police": {"titres": "georgia", "texte": "calibri"},
    "echelle": {"graphique": 1.0, "ats": 1.1},
    "marges": {"graphique": "larges", "ats": "larges"},
}


def pictures(qt_app) -> dict[str, bytes]:
    def make(side_w, side_h, kind):
        image = synthetic(side_w, side_h)
        ratio = appearance_model.BANNER_ASPECT if kind == "banner" else appearance_model.PHOTO_ASPECT
        return image_tools.prepare(image, CropBox(side_w, side_h, ratio).rect, kind)[0]

    return {BANNER: make(1500, 400, "banner"), PHOTO: make(500, 500, "photo")}


def printed(renderer, workspace, qt_app, layout: str, look: dict | None, name: str, photo: bool = True) -> PdfReader:
    profile, cvs = model.load_model(workspace)
    if photo:
        profile["photo"] = PHOTO
    cv = copy.deepcopy(cvs[CV])
    if look:
        cv["apparence"] = copy.deepcopy(look)
    html = engine.render_html(CV, {"profil": profile, "cv": cv, "images": pictures(qt_app)}, layout=layout)
    html_path = workspace / "output" / f"{name}.html"
    html_path.write_text(html, encoding="utf-8")
    pdf_path = html_path.with_suffix(".pdf")
    [(ok, payload)] = renderer.print_all([(html_path, pdf_path)])
    assert ok, payload
    return PdfReader(pdf_path)


def image_count(reader: PdfReader) -> int:
    return sum(len(page.images) for page in reader.pages)


def test_the_ats_pdf_has_no_image_with_every_graphic_option_on(renderer, workspace, qt_app):
    reader = printed(renderer, workspace, qt_app, "ats", EVERYTHING, "ats_tout")
    assert image_count(reader) == 0  # (the page count is not the point: every formation's detail is printed now)
    assert "Prénom NOM" in reader.pages[0].extract_text()
    assert any(target.startswith("https://") for target in link_targets(reader))


def test_the_graphic_pdf_keeps_text_links_and_shows_the_banner_and_photo(renderer, workspace, qt_app):
    look = copy.deepcopy(EVERYTHING)
    look["modele"]["colonnes"] = 2
    look["echelle"]["graphique"] = 0.9  # never auto-shrunk: a smaller text is the user's choice
    reader = printed(renderer, workspace, qt_app, "visuel", look, "visuel_tout")
    assert len(reader.pages) == 1 and image_count(reader) == 2
    assert "Prénom NOM" in reader.pages[0].extract_text()
    assert any(target.startswith("https://") for target in link_targets(reader))


@pytest.mark.parametrize(
    "banner",
    [
        {"type": "aucune"},
        {"type": "unie", "couleur": "#0b3d5c"},
        {"type": "modele", "modele": "corail"},
        {"type": "modele", "modele": "sable"},
    ],
)
def test_every_banner_without_a_picture_prints_without_any_image_and_keeps_its_text(
    renderer, workspace, qt_app, banner
):
    reader = printed(renderer, workspace, qt_app, "visuel", {"banniere": banner}, "banniere", photo=False)
    assert len(reader.pages) == 1 and image_count(reader) == 0
    assert "Prénom NOM" in reader.pages[0].extract_text()
    assert any(target.startswith("https://") for target in link_targets(reader))


def test_a_cv_without_appearance_prints_a_pdf_of_the_same_size_class_as_before(renderer, workspace, qt_app):
    reader = printed(renderer, workspace, qt_app, "visuel", None, "defaut", photo=False)
    path = workspace / "output" / "defaut.pdf"
    assert len(reader.pages) == 1 and image_count(reader) == 0
    assert 20_000 < path.stat().st_size < 400_000  # the PDF stays light (about 105 KB measured)


def left_edge(reader: PdfReader) -> float:
    """The smallest x (in points) at which some text starts on the first page."""
    found: list[float] = []

    def visit(text, cm, tm, font, size):
        if text.strip():
            found.append(cm[4] + tm[4] * cm[0])

    reader.pages[0].extract_text(visitor_text=visit)
    return min(found)


def test_the_ats_margins_of_the_appearance_apply_to_the_page(renderer, workspace, qt_app):
    wide = printed(renderer, workspace, qt_app, "ats", {"marges": {"ats": "larges"}}, "ats_larges", photo=False)
    narrow = printed(renderer, workspace, qt_app, "ats", {"marges": {"ats": "etroites"}}, "ats_etroites", photo=False)
    assert len(wide.pages) == 1 and len(narrow.pages) == 1
    assert left_edge(wide) == pytest.approx(18 / 25.4 * 72, abs=3)  # 18 mm
    assert left_edge(narrow) == pytest.approx(10 / 25.4 * 72, abs=3)  # 10 mm
