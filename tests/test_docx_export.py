"""The Word export: a valid package, the CV's own content in the CV's order, real links, nothing hidden, never over a file."""

from __future__ import annotations

import io
import zipfile
from xml.etree import ElementTree

from seav import docx_export, engine, model
from seav.api import agent

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def context_of(cv_id="generaliste", change=None):
    documents = engine.load_documents(cv_id)
    profile, cv = model.normalise_profile(documents["profil"]), model.normalise_cv(documents["cv"])
    if change:
        change(profile, cv)
    return model.resolve_composed(profile, cv, "ats")


def parts(data: bytes) -> dict[str, ElementTree.Element]:
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        assert package.testzip() is None
        return {name: ElementTree.fromstring(package.read(name)) for name in package.namelist()}


def paragraphs(root) -> list[tuple[str, str]]:
    """(style, text) of every paragraph of the page."""
    rows = []
    for paragraph in root.iter(f"{W}p"):
        style = paragraph.find(f"{W}pPr/{W}pStyle")
        rows.append(
            (style.get(f"{W}val") if style is not None else "", "".join(t.text or "" for t in paragraph.iter(f"{W}t")))
        )
    return rows


def test_the_package_is_well_formed_and_uses_word_styles(workspace):
    context = context_of()
    xml = parts(docx_export.build(context))
    assert {"[Content_Types].xml", "_rels/.rels", "word/document.xml", "word/styles.xml", "word/numbering.xml"} <= set(
        xml
    )
    rows = paragraphs(xml["word/document.xml"])
    assert rows[0] == ("Title", context["nom"]) and rows[1][0] == "Subtitle"
    titles = [text for style, text in rows if style == "Heading1"]
    assert titles == [
        (context["titres"].get(name) or model.SECTION_LABELS[name])
        for name in context["sections"]
        if any(
            style == "Heading1" and text == (context["titres"].get(name) or model.SECTION_LABELS[name])
            for style, text in rows
        )
    ]
    assert any(style == "ListBullet" for style, _ in rows)  # the missions are real bullets, not typed dashes
    defined = {style.get(f"{W}styleId") for style in xml["word/styles.xml"].iter(f"{W}style")}
    assert {style for style, _ in rows if style} <= defined


def test_the_cv_content_is_what_the_cv_selected_and_nothing_else(workspace):
    context = context_of()
    kept = context["experiences"][0]["missions"][0]
    page = " ".join(text for _, text in paragraphs(parts(docx_export.build(context))["word/document.xml"]))
    assert kept in page and context["accroche"] in page
    hidden = context_of(
        change=lambda profile, cv: cv["experiences"][0].update(missions=cv["experiences"][0]["missions"][1:])
    )
    page = " ".join(text for _, text in paragraphs(parts(docx_export.build(hidden))["word/document.xml"]))
    assert kept not in page  # a mission the CV hides is not in the file


def test_custom_section_titles_and_the_section_order_follow_the_cv(workspace):
    def change(profile, cv):
        cv["titres_rubriques"] = {"competences": "Mes outils"}
        cv["formats"]["ats"]["rubriques"] = ["competences", "experiences"]

    context = context_of(change=change)
    titles = [
        text
        for style, text in paragraphs(parts(docx_export.build(context))["word/document.xml"])
        if style == "Heading1"
    ]
    assert titles == ["Mes outils", model.SECTION_LABELS["experiences"]]


def test_links_are_real_hyperlinks_and_odd_text_stays_valid_xml(workspace):
    context = context_of()
    context["experiences"][0]["missions"].append("Un <b>&</b> piège \x07 avec une cloche")
    xml = parts(docx_export.build(context))
    targets = {
        item.get("Id"): item.get("Target")
        for item in xml["word/_rels/document.xml.rels"]
        if item.get("TargetMode") == "External"
    }
    used = [link.get(f"{R}id") for link in xml["word/document.xml"].iter(f"{W}hyperlink")]
    assert used and set(used) <= set(targets) and all(target.startswith("http") for target in targets.values())
    assert "Un <b>&</b> piège  avec une cloche" in " ".join(text for _, text in paragraphs(xml["word/document.xml"]))


def test_the_api_writes_word_files_never_over_one_and_copies_them_where_asked(workspace, tmp_path):
    out = tmp_path / "copies"
    out.mkdir()

    def call(args, **envelope):
        return agent.handle({"api": 1, "op": "export.docx", "args": args, **envelope}, workspace)

    done = call({"cv": "generaliste", "dest_dir": str(out)}, allow_dirs=[str(out)])
    assert done["ok"], done
    row = done["result"]["files"][0]
    assert row["name"].endswith("_generaliste_Word.docx") and (workspace / "output" / row["name"]).is_file()
    assert (out / row["copied_as"]).is_file()
    again = call({"cv": "generaliste"})["result"]["files"][0]
    assert again["name"] != row["name"] and (workspace / "output" / row["name"]).is_file()  # never replaced
    assert call({"cv": "generaliste"}, dry_run=True)["result"]["would_write"] == ["generaliste"]
    assert call({"cv": "absent"})["error"]["code"] == "not_found"
    (tmp_path / "ailleurs").mkdir()
    assert call({"cv": "generaliste", "dest_dir": str(tmp_path / "ailleurs")})["error"]["code"] == "permission_denied"


def test_the_exports_page_creates_a_word_file_for_the_ticked_cvs(qt_app, workspace):
    from types import SimpleNamespace

    from seav.window import EXPORTS, MainWindow

    window = MainWindow()
    window._box = lambda icon, title, text: SimpleNamespace(exec=lambda: None)
    try:
        window.show_page(EXPORTS)
        for box in window.exports_page.cv_rows.values():
            box.setChecked(False)
        window.exports_page.set_formats(["word"])
        assert not window.exports_page.export_button.isEnabled()  # no CV ticked: nothing to do, nothing written
        window.export()  # (the menu or a shortcut could still ask)
        assert not list((workspace / "output").glob("*.docx"))
        window.exports_page.cv_rows["generaliste"].setChecked(True)
        assert window.exports_page.export_button.text() == "Exporter 1 fichier"
        window.exports_page.export_button.click()
        assert [path.name for path in (workspace / "output").glob("*.docx")] == ["CV_Prenom_generaliste_Word.docx"]
    finally:
        window.dirty = False
        window.close()
