"""The pure halves of the engine: HTML from in-memory documents, and PDF validation without any browser."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from pypdf import PdfWriter

from seav import engine, model


def test_render_html_uses_unsaved_documents_and_touches_nothing(workspace):
    documents = engine.load_documents("generaliste")
    assert set(documents) == {"profil", "cv"}
    documents["profil"]["nom"] = "Camille Modifiée"
    before = copy.deepcopy(documents)
    files_before = sorted(path.name for path in (workspace / "output").iterdir())

    html = engine.render_html("generaliste", documents, layout="ats")

    assert "Camille Modifiée" in html and "Prénom NOM" not in html
    assert documents == before  # the caller's edits are neither normalised nor changed
    assert sorted(path.name for path in (workspace / "output").iterdir()) == files_before
    assert "Prénom NOM" in engine.load_yaml(workspace / "profil.yaml")["nom"]  # nothing saved


def test_render_html_theme_argument_replaces_theme_file(workspace):
    html = engine.render_html("web", theme=":root { --text-scale-ats: 1.2; --marqueur: #123456; }", layout="ats")
    assert "--marqueur: #123456" in html


def test_render_html_final_mode_still_blocks(workspace):
    documents = engine.load_documents("web")
    documents["profil"]["a_confirmer"] = ["Vérifier le numéro"]
    with pytest.raises(ValueError, match="Export final bloqué"):
        engine.render_html("web", documents, final=True)


def final_message(workspace, edit):
    documents = engine.load_documents("web")
    edit(documents["profil"])
    with pytest.raises(ValueError) as caught:
        engine.render_html("web", documents, final=True)
    return str(caught.value)


def test_final_gate_lists_the_to_do_notes_the_missing_contacts_and_the_marked_pages(workspace):
    def edit(profile):
        profile["a_confirmer"] = ["Vérifier le numéro"]
        profile["email"] = ""
        profile["experiences"][1]["description"] = "Stage à compléter"
        profile["competences"]["#1"]["titre"] = "À confirmer"
        profile["projets"]["meteo"]["nom"] = "Station à CONFIRMER"
        profile["methode"] = "à compléter"

    message = final_message(workspace, edit)

    assert message.startswith("Export final bloqué :\n- Vérifier le numéro\n- Renseigner email et telephone\n- ")
    assert "(à chercher dans : Expériences, Compétences, Projets, À confirmer)" in message


def test_final_gate_passes_on_complete_data_and_ignores_the_cv_hook_sentence(workspace):
    documents = engine.load_documents("web")
    documents["profil"]["a_confirmer"] = []
    documents["cv"]["accroche"] = "à compléter plus tard"  # as before, only the profile pages are scanned

    html = engine.render_html("web", documents, final=True, layout="ats")

    assert "<title>" in html and "Brouillon" not in html.split("<style>")[0]


def test_an_unknown_cv_and_a_dangling_reference_are_refused_in_french(workspace):
    with pytest.raises(ValueError, match="Version inconnue"):
        engine.render_html("fantome")
    with pytest.raises(ValueError, match="Version inconnue"):
        engine.load_documents("../profil")
    documents = engine.load_documents("web")
    documents["cv"]["projets"].append("inconnu")
    with pytest.raises(ValueError, match="cvs/web.yaml : le projet « inconnu » n’existe pas dans le profil"):
        engine.render_html("web", documents)
    with pytest.raises(ValueError, match="Format inconnu"):
        engine.render_html("web", layout="graphique")


def test_the_cv_list_comes_from_the_workspace_files(workspace):
    assert model.cv_ids(workspace) == ["generaliste", "backend", "logiciel", "web"]
    (workspace / "cvs" / "web.yaml").rename(workspace / "cvs" / "mobile.yaml")
    text = (workspace / "cvs" / "mobile.yaml").read_text(encoding="utf-8").replace("id: web", "id: mobile")
    (workspace / "cvs" / "mobile.yaml").write_text(text, encoding="utf-8")

    assert model.cv_ids(workspace) == ["generaliste", "backend", "logiciel", "mobile"]
    assert engine.render_profile("mobile").name == "CV_Prenom_mobile.html"
    assert engine.render_profile("mobile", layout="ats").name == "CV_Prenom_mobile_ATS.html"


def test_the_command_line_lists_the_cvs_of_the_workspace(workspace, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["seav", "--version", "all", "--also-ats"])
    engine.main()
    printed = capsys.readouterr().out
    assert printed.count("HTML : ") == 8 and "CV_Prenom_web_ATS.html" in printed
    monkeypatch.setattr("sys.argv", ["seav", "--version", "inconnu"])
    with pytest.raises(SystemExit):
        engine.main()


def test_engine_source_imports_no_qt_and_no_playwright():
    text = Path(engine.__file__).read_text(encoding="utf-8")
    assert "playwright" not in text.lower() and "PySide6" not in text


def blank_pdf(path, pages):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(595, 842)
    with path.open("wb") as stream:
        writer.write(stream)
    return path


def test_check_pdf_refuses_too_many_pages_and_deletes_the_file(tmp_path):
    pdf = blank_pdf(tmp_path / "deux.pdf", 2)
    with pytest.raises(ValueError, match=r"CV_test dépasse 1 page\(s\) A4 : raccourcir le contenu\."):
        engine.check_pdf(pdf, "CV_test", max_pages=1)
    assert not pdf.exists()


def test_check_pdf_refuses_missing_sections_and_deletes_the_file(tmp_path):
    pdf = blank_pdf(tmp_path / "vide.pdf", 1)
    with pytest.raises(ValueError, match="Rubriques absentes : Profil, Langues"):
        engine.check_pdf(pdf, "CV_test", required_sections=("profil", "langues"))
    assert not pdf.exists()


def test_check_pdf_accepts_a_blank_page_without_required_sections(tmp_path):
    pdf = blank_pdf(tmp_path / "ok.pdf", 1)
    assert engine.check_pdf(pdf, "CV_test") == 1 and pdf.exists()


def test_check_pdf_reads_the_sections_on_every_page(tmp_path):
    pdf = blank_pdf(tmp_path / "trois.pdf", 3)
    with pytest.raises(ValueError, match="Rubriques absentes"):
        engine.check_pdf(pdf, "CV_test", max_pages=3, required_sections=("profil",))


def test_check_pdf_reports_an_unreadable_file_in_french(tmp_path):
    pdf = tmp_path / "casse.pdf"
    pdf.write_bytes(b"pas un pdf")
    with pytest.raises(ValueError, match="illisible"):
        engine.check_pdf(pdf, "CV_test")
    assert not pdf.exists()


def test_a_theme_with_markup_is_refused(workspace):
    """The theme is put in the page as it is: a closing tag would let a tampered file run a script."""
    theme = ":root { --x: #123456; }</style><script>document.title = 1</script><style>"
    with pytest.raises(ValueError, match="theme.css"):
        engine.render_html("web", theme=theme, layout="ats")


def test_discard_never_raises_even_when_the_file_cannot_be_deleted(tmp_path):
    folder = tmp_path / "pas-un-fichier.pdf"
    folder.mkdir()
    (folder / "dedans").write_text("x")  # a non-empty folder cannot be unlinked: OSError
    engine.discard(folder)
    engine.discard(tmp_path / "absent.pdf")
    assert folder.exists()


def test_set_pdf_title_reads_the_html_title_and_keeps_the_pdf_valid(tmp_path):
    pdf = blank_pdf(tmp_path / "t.pdf", 1)
    html = tmp_path / "t.html"
    html.write_text('<html lang="fr"><title>Camille &amp; Co — Développeur</title>', encoding="utf-8")
    engine.set_pdf_title(pdf, html)
    from pypdf import PdfReader

    reader = PdfReader(pdf)
    assert reader.metadata.title == "Camille & Co — Développeur"
    assert reader.metadata.author == "Camille & Co" and reader.metadata.subject == "Développeur"
    assert reader.trailer["/Root"]["/Lang"] == "fr"  # what a screen reader or a PDF editor reads
    assert not list(tmp_path.glob("*.title"))
    engine.set_pdf_title(pdf, tmp_path / "absent.html")  # a best effort: nothing raised, PDF untouched
    assert engine.count_pdf_pages(pdf) == 1
