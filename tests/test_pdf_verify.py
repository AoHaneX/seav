"""The read-back of a freshly written PDF (E6): text, headings, hidden items, pictures; and the export that uses it."""

from __future__ import annotations

from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
    TextStringObject,
)

from seav import checks, engine, model, pdf_verify
from seav.export import ExportController

SECTIONS = ["profil", "competences", "experiences", "formation", "projets", "langues"]
LINES = ["Ada Martin", *(engine.SECTION_LABELS[section] for section in SECTIONS)]


def sheet(
    path: Path, lines=LINES, *, uris: tuple[str, ...] = (), image: bool = False, nested_image: bool = False
) -> Path:
    """A one-page PDF with the given lines of text, link annotations and (optionally) a picture XObject."""
    writer = PdfWriter()
    page = writer.add_blank_page(595, 842)
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
                NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
            }
        )
    )
    body = "BT /F1 11 Tf 14 TL 40 780 Td " + " ".join(f"({line}) Tj T*" for line in lines) + " ET"
    content = DecodedStreamObject()
    content.set_data(body.encode("cp1252"))
    page[NameObject("/Contents")] = writer._add_object(content)
    resources = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})

    def picture() -> DictionaryObject:
        stream = DecodedStreamObject()
        stream.set_data(b"\x00")
        stream.update(
            {
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Image"),
                NameObject("/Width"): NumberObject(1),
                NameObject("/Height"): NumberObject(1),
                NameObject("/ColorSpace"): NameObject("/DeviceGray"),
                NameObject("/BitsPerComponent"): NumberObject(8),
            }
        )
        return writer._add_object(stream)

    if image:
        resources[NameObject("/XObject")] = DictionaryObject({NameObject("/Im1"): picture()})
    if nested_image:
        form = DecodedStreamObject()
        form.set_data(b"")
        form.update(
            {
                NameObject("/Type"): NameObject("/XObject"),
                NameObject("/Subtype"): NameObject("/Form"),
                NameObject("/BBox"): ArrayObject([FloatObject(0), FloatObject(0), FloatObject(10), FloatObject(10)]),
                NameObject("/Resources"): DictionaryObject(
                    {NameObject("/XObject"): DictionaryObject({NameObject("/Im2"): picture()})}
                ),
            }
        )
        resources[NameObject("/XObject")] = DictionaryObject({NameObject("/Fm1"): writer._add_object(form)})
    page[NameObject("/Resources")] = resources
    annotations = ArrayObject()
    for uri in uris:
        action = DictionaryObject({NameObject("/S"): NameObject("/URI"), NameObject("/URI"): TextStringObject(uri)})
        annotations.append(
            writer._add_object(
                DictionaryObject(
                    {
                        NameObject("/Type"): NameObject("/Annot"),
                        NameObject("/Subtype"): NameObject("/Link"),
                        NameObject("/Rect"): ArrayObject(
                            [FloatObject(0), FloatObject(0), FloatObject(50), FloatObject(10)]
                        ),
                        NameObject("/A"): action,
                    }
                )
            )
        )
    if uris:
        page[NameObject("/Annots")] = annotations
    with path.open("wb") as stream:
        writer.write(stream)
    return path


def hidden(**kwargs) -> checks.HiddenItems:
    return checks.HiddenItems(
        (checks.HiddenItem("le lien « Secret »", kwargs.get("texts", ()), kwargs.get("urls", ())),)
    )


# ------------------------------------------------------------------------------------------------ verify_pdf


def test_a_good_ats_pdf_passes_and_says_what_was_verified(tmp_path):
    pdf = sheet(tmp_path / "ok.pdf", uris=("https://ada-martin.fr",))
    result = pdf_verify.verify_pdf(
        pdf,
        layout="ats",
        required_sections=SECTIONS,
        hidden=hidden(texts=("Lien Secret Prive",), urls=("https://secret.example.org",)),
        expected_text=["Ada Martin"],
    )
    assert result.ok and result.problems == ()
    assert result.summary.startswith("Vérifié : texte extractible")
    assert "6 titres de rubrique présents" in result.summary
    assert "aucun élément masqué" in result.summary and "aucune image" in result.summary
    assert "ATS" not in result.summary.replace("CV ATS", "")  # no claim about any particular software


def test_the_graphic_format_may_hold_a_picture(tmp_path):
    result = pdf_verify.verify_pdf(sheet(tmp_path / "g.pdf", image=True), layout="visuel", required_sections=SECTIONS)
    assert result.ok and "aucune image" not in result.summary


@pytest.mark.parametrize("flags", [{"image": True}, {"nested_image": True}])
def test_a_picture_in_an_ats_pdf_fails_even_inside_a_nested_form(tmp_path, flags):
    result = pdf_verify.verify_pdf(sheet(tmp_path / "i.pdf", **flags), layout="ats", required_sections=SECTIONS)
    assert not result.ok and "image" in result.problems[0]


def test_a_hidden_text_in_the_pdf_fails_and_names_the_item(tmp_path):
    pdf = sheet(tmp_path / "t.pdf", [*LINES, "Lien Secret Prive"])
    result = pdf_verify.verify_pdf(
        pdf, layout="ats", required_sections=SECTIONS, hidden=hidden(texts=("Lien Secret Prive",))
    )
    assert not result.ok and "le lien « Secret »" in result.problems[0]


def test_a_hidden_address_in_a_link_annotation_fails(tmp_path):
    pdf = sheet(tmp_path / "u.pdf", uris=("http://secret.example.org/",))
    result = pdf_verify.verify_pdf(
        pdf, layout="ats", required_sections=SECTIONS, hidden=hidden(urls=("https://secret.example.org",))
    )
    assert not result.ok and "masqué" in result.problems[0]
    assert pdf_verify.link_addresses(__import__("pypdf").PdfReader(pdf)) == ["http://secret.example.org/"]


def test_a_missing_heading_and_missing_text_fail(tmp_path):
    pdf = sheet(tmp_path / "h.pdf", [line for line in LINES if line != engine.SECTION_LABELS["formation"]])
    result = pdf_verify.verify_pdf(pdf, layout="ats", required_sections=SECTIONS)
    assert not result.ok and "Formation" in result.problems[0]
    empty = sheet(tmp_path / "e.pdf", ["x"])
    result = pdf_verify.verify_pdf(empty, layout="ats", required_sections=())
    assert not result.ok and "extrait" in result.problems[0]
    named = pdf_verify.verify_pdf(sheet(tmp_path / "n.pdf"), layout="ats", expected_text=["Grace Hopper"])
    assert not named.ok and "Grace Hopper" in named.problems[0]


def test_a_damaged_file_raises_like_the_page_count_check(tmp_path):
    broken = tmp_path / "x.pdf"
    broken.write_bytes(b"not a pdf")
    with pytest.raises(Exception):  # noqa: B017 - pypdf's own error type
        pdf_verify.verify_pdf(broken, layout="ats")


def test_refusal_text_names_the_format_and_the_problems():
    verification = pdf_verify.Verification((), ("Un problème.", "Un autre."))
    text = pdf_verify.refusal("CV ATS demo", verification)
    assert text.startswith("Le PDF créé (CV ATS demo) n’a pas passé la vérification") and "Un autre." in text


# ------------------------------------------------------------------------------------------------ the export


@pytest.fixture
def jobs(workspace):
    version = model.load_cv(workspace, "generaliste")
    profile = model.load_profile(workspace)
    jobs = [
        (engine.render_profile("generaliste", layout="visuel", output_suffix="_graphique"), "visuel"),
        (engine.render_profile("generaliste", layout="ats", output_suffix="_ATS"), "ats"),
    ]
    return jobs, version, profile


def run(controller, pump):
    results = []
    controller.done.connect(lambda success, result: results.append((success, result)))
    controller.start()
    assert pump(lambda: bool(results), 90)
    return results


@pytest.mark.slow
def test_a_real_export_is_read_back_and_summarised(renderer, workspace, jobs, pump):
    todo, version, profile = jobs
    controller = ExportController(todo, version, renderer, profile=profile)
    [(success, result)] = run(controller, pump)
    assert success, result
    assert len(controller.summaries) == 2
    assert all(text.startswith("Vérifié : texte extractible") for text in controller.summaries)
    assert any("aucune image" in text for text in controller.summaries)
    assert any("aucun élément masqué" in text for text in controller.summaries)


@pytest.mark.slow
def test_an_export_whose_pdf_leaks_a_hidden_item_is_refused_and_leaves_nothing(renderer, workspace, jobs, pump):
    todo, version, profile = jobs
    # The pages were generated while "Portfolio" was visible; the check is told that it is hidden in the ATS format.
    hidden_profile = model.normalise_profile(profile)
    for link in hidden_profile["liens"]:
        if link["label"] == "LinkedIn":
            link["masquer_ats"] = True
    output = workspace / "output"
    before = sorted(output.glob("*"))

    [(success, message)] = run(ExportController(todo, version, renderer, profile=hidden_profile), pump)

    assert not success and "n’a pas passé la vérification" in message and "LinkedIn" in message
    assert sorted(output.glob("*")) == before  # no final PDF, no pending file
    assert not list(output.glob("*.pdf"))


@pytest.mark.slow
def test_a_mutated_pdf_is_refused_by_the_ats_self_check(renderer, workspace, jobs, pump, monkeypatch):
    """The same export, but the printed ATS PDF is swapped for one holding a picture: refused, nothing kept."""
    todo, version, profile = jobs
    original = engine.check_pdf

    def swapped(pdf_path, label, *args, **kwargs):
        if str(label).endswith("ATS"):
            sheet(Path(pdf_path), image=True)
            kwargs["required_sections"] = ()  # the stand-in has no accents: let the read-back be the one to speak
        return original(pdf_path, label, *args, **kwargs)

    monkeypatch.setattr(engine, "check_pdf", swapped)
    [(success, message)] = run(ExportController(todo, version, renderer, profile=profile), pump)
    assert not success and "image" in message
    assert not list((workspace / "output").glob("*.pdf"))
    assert not list((workspace / "output").glob("*.pending*"))


TITLES = {"experiences": "Parcours professionnel", "formation": "Cursus", "competences": "Outils maîtrisés"}


def _with_titles(workspace):
    cv = model.load_cv(workspace, "generaliste")
    cv["titres_rubriques"] = dict(TITLES)
    model.save_cv(workspace, cv)
    return model.load_cv(workspace, "generaliste")


@pytest.mark.slow
def test_a_custom_section_title_is_printed_and_the_export_verifies_it_in_both_formats(renderer, workspace, jobs, pump):
    version = _with_titles(workspace)
    profile = model.load_profile(workspace)
    todo = [
        (engine.render_profile("generaliste", layout="visuel", output_suffix="_graphique"), "visuel"),
        (engine.render_profile("generaliste", layout="ats", output_suffix="_ATS"), "ats"),
    ]
    controller = ExportController(todo, version, renderer, profile=profile)
    [(success, result)] = run(controller, pump)
    assert success, result
    assert all("titre" in text for text in controller.summaries)
    pdfs = sorted((workspace / "output").glob("*.pdf"))
    assert len(pdfs) == 2
    for pdf in pdfs:
        text = " ".join(engine.pdf_text(pdf).split()).casefold()  # (the stylesheet may print headings in capitals)
        assert all(title.casefold() in text for title in TITLES.values()), pdf.name
        assert "expériences professionnelles" not in text  # the standard title was replaced
    assert pdf_verify.verify_pdf(
        pdfs[0], layout="ats", required_sections=list(TITLES), titles=TITLES
    ).ok  # and the read-back asks for the effective titles


@pytest.mark.slow
def test_an_export_whose_pdf_lacks_the_custom_title_is_refused_and_leaves_nothing(renderer, workspace, jobs, pump):
    todo, version, profile = jobs  # the pages were printed with the standard titles...
    version = {**version, "titres_rubriques": dict(TITLES)}  # ...but the CV now asks for custom ones

    [(success, message)] = run(ExportController(todo, version, renderer, profile=profile), pump)

    assert not success and "Parcours professionnel" in message
    assert not list((workspace / "output").glob("*.pdf")) and not list((workspace / "output").glob("*.pending*"))
