"""What an exported PDF gives to another tool (a reader, a PDF editor, an ATS parser): real text, the fonts it uses, its
links, its language and title, in reading order. It checks what can be checked; it does NOT promise that every editor
rebuilds the layout (see docs/decisions/0019-personnalisation-modulaire-et-exports.md): Chromium writes the text glyph by glyph, with subset fonts."""

from __future__ import annotations

import pytest
from pypdf import PdfReader

from seav.api import agent

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def printed(tmp_path_factory, qt_app):
    """The two PDFs of the example CV, printed for real through the API."""
    from seav import engine, workspace

    base = tmp_path_factory.mktemp("editable")
    previous = engine.ROOT
    root = workspace.ensure_workspace(base / "SeaV", workspace.DEMO)
    engine.set_root(root)
    out = base / "pdf"
    out.mkdir()
    try:
        answer = agent.handle(
            {
                "api": 1,
                "op": "export.pdf",
                "args": {"cv": "generaliste", "formats": ["graphique", "ats"], "dest_dir": str(out)},
                "allow_dirs": [str(out)],
            },
            root,
        )
        assert answer["ok"], answer
    finally:
        engine.ROOT = previous
    files = sorted(out.glob("*.pdf"))
    assert len(files) == 2
    return {"ats" if "ats" in file.name.lower() else "graphique": PdfReader(file) for file in files}


def fonts(reader):
    for page in reader.pages:
        for font in (page["/Resources"].get("/Font") or {}).values():
            yield font.get_object()


@pytest.mark.parametrize("kind", ["graphique", "ats"])
def test_the_text_is_real_and_every_font_is_embedded_with_its_unicode_map(printed, kind):
    reader = printed[kind]
    assert "/Encrypt" not in reader.trailer  # nothing prevents editing, copying or extracting
    listed = list(fonts(reader))
    assert listed
    for font in listed:
        descendant = font["/DescendantFonts"][0].get_object() if "/DescendantFonts" in font else font
        descriptor = descendant["/FontDescriptor"]
        assert "/FontFile2" in descriptor or "/FontFile3" in descriptor or "/FontFile" in descriptor  # embedded
        assert "/ToUnicode" in font  # the glyphs map back to characters: the text can be copied and searched
    text = " ".join(page.extract_text() for page in reader.pages)
    assert "Prénom NOM" in text
    assert "compétences" in text.casefold() and "expériences" in text.casefold()  # (the graphic titles are uppercase)


def test_the_ats_page_is_text_only_in_reading_order_with_its_links(printed):
    reader = printed["ats"]
    for page in reader.pages:
        resources = page["/Resources"]
        assert "/XObject" not in resources or not any(
            item.get_object().get("/Subtype") == "/Image" for item in resources["/XObject"].values()
        )
    text = " ".join(" ".join(page.extract_text().split()) for page in reader.pages)
    order = [text.index(word) for word in ("Prénom NOM", "Profil", "Compétences", "Expériences", "Formation")]
    assert order == sorted(order)
    links = [
        annotation.get_object()["/A"]["/URI"]
        for page in reader.pages
        for annotation in page.get("/Annots", [])
        if annotation.get_object().get("/Subtype") == "/Link"
    ]
    assert links and all(link.startswith(("http", "mailto:")) for link in links)


@pytest.mark.parametrize("kind", ["graphique", "ats"])
def test_the_document_says_what_and_in_which_language_it_is(printed, kind):
    reader = printed[kind]
    assert reader.metadata.title.startswith("Prénom NOM")
    assert reader.metadata.author == "Prénom NOM" and reader.metadata.subject
    assert reader.trailer["/Root"]["/Lang"] == "fr"
