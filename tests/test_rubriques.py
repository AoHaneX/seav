"""The four sections of V2 (certifications, centres d'intérêt, compétences transversales, informations
complémentaires) printed by both layouts: structure, escaping, styles joined only when used, one A4 page."""

from __future__ import annotations

import re

import pytest
from pypdf import PdfReader

from seav import engine, model

NEW = model.EXTRA_SECTION_IDS
HOSTILE = '<script>alert("x")</script> & "citation" \'apostrophe\''
ESCAPED = "&lt;script&gt;alert(&#34;x&#34;)&lt;/script&gt; &amp; &#34;citation&#34; &#39;apostrophe&#39;"
MARKER = "Rubriques ajoutées en V2"  # first words of the comment of the *-rubriques.css files


def hostile_profile(profile):
    profile["certifications"] = [
        {
            "id": "cer-1",
            "titre": "Titre " + HOSTILE,
            "organisme": "Org " + HOSTILE,
            "date": "Date " + HOSTILE,
            "url": "",
        },
        {
            "id": "cer-2",
            "titre": "Avec lien",
            "organisme": "Org",
            "date": "2024",
            "url": 'https://example.com/?a=1&b="2"',
        },
    ]
    profile["centres_interet"] = [{"id": "cen-1", "texte": "Intérêt " + HOSTILE}]
    profile["competences_transversales"] = [{"id": "tra-1", "texte": "Transversale " + HOSTILE}]
    profile["complements"] = [{"id": "cpl-1", "titre": "Titre c " + HOSTILE, "texte": "Texte c " + HOSTILE}]
    return profile


@pytest.fixture
def full(workspace):
    """A workspace whose profile holds items of every new kind and whose CVs "web" (ATS) and "generaliste"
    (graphic) list all four sections, at the end of both formats."""
    model.save_profile(workspace, hostile_profile(model.load_profile(workspace)))
    for name in ("web", "generaliste"):
        cv = model.load_cv(workspace, name)
        for layout in model.FORMATS:
            cv["formats"][layout]["rubriques"] = [*cv["formats"][layout]["rubriques"], *NEW]
        model.save_cv(workspace, cv)
    return workspace


@pytest.mark.parametrize("name", ["web", "generaliste"])
@pytest.mark.parametrize("layout", ["visuel", "ats"])
def test_each_new_section_is_printed_once_in_both_layouts_in_the_order_of_the_cv(full, name, layout):
    html = engine.render_html(name, layout=layout)

    found = re.findall(r'data-section="([a-z_]+)"', html)
    assert [section for section in found if section in NEW] == list(NEW)
    for section in NEW:
        assert html.count(f'data-section="{section}"') == 1
        assert f"<h2>{model.SECTION_LABELS[section]}</h2>" in html


def test_the_graphic_layout_puts_them_in_the_side_column_and_the_ats_layout_in_the_single_column(full):
    graphic = engine.render_html("generaliste", layout="visuel")
    ats = engine.render_html("web", layout="ats")

    aside = graphic[graphic.index("<aside>") :]
    main = graphic[graphic.index("<main>") : graphic.index("<aside>")]
    assert all(f'data-section="{section}"' in aside and f'data-section="{section}"' not in main for section in NEW)
    assert "<aside>" not in ats
    assert all(f'data-section="{section}"' in ats for section in NEW)


@pytest.mark.parametrize("layout", ["visuel", "ats"])
def test_every_field_is_escaped(full, layout):
    html = engine.render_html("generaliste" if layout == "visuel" else "web", layout=layout)

    assert "<script>" not in html
    assert html.count(ESCAPED) == 7  # every one of the seven text fields
    for prefix in ("Titre ", "Org ", "Date ", "Intérêt ", "Transversale ", "Titre c ", "Texte c "):
        assert prefix + ESCAPED in html


@pytest.mark.parametrize("layout", ["visuel", "ats"])
def test_a_certification_link_is_an_escaped_http_address_and_an_empty_one_is_plain_text(full, layout):
    html = engine.render_html("generaliste" if layout == "visuel" else "web", layout=layout)

    assert '<a href="https://example.com/?a=1&amp;b=&#34;2&#34;">Avec lien</a>' in html
    assert "<strong>Titre " in html  # without an address: no link around the title


def test_ats_text_is_a_plain_headed_list_that_reads_in_order(full):
    html = engine.render_html("web", layout="ats")
    text = re.sub(r"<[^>]+>", "\n", html[html.index('data-section="certifications"') :])
    lines = [line.strip() for line in text.splitlines() if line.strip()]

    assert lines.index("Certifications") < lines.index("Avec lien") < lines.index("Centres d’intérêt")
    assert lines.index("Centres d’intérêt") < lines.index("Compétences transversales")
    assert lines.index("Compétences transversales") < lines.index("Informations complémentaires")


def test_a_cv_without_a_new_section_keeps_the_exact_sheet_and_one_with_it_gets_the_extra_styles(full, workspace):
    for layout, name in (("visuel", "generaliste"), ("ats", "web")):
        assert MARKER in engine.render_html(name, layout=layout)
        assert MARKER not in engine.render_html("backend", layout=layout)
        assert MARKER not in engine.render_html("logiciel", layout=layout)  # (their lists are the historical six)


def test_the_extra_styles_follow_the_text_size_setting(full):
    scaled = engine.render_html("generaliste", layout="visuel", text_scale=1.25)
    plain = engine.render_html("generaliste", layout="visuel", text_scale=1.0)

    assert ".tags li" in plain and "font-size: 6.8pt" in plain
    assert "font-size: 8.5pt" in scaled and "font-size: 6.8pt" not in scaled


def test_a_section_switched_on_with_nothing_to_print_has_no_title_but_keeps_its_setting(workspace):
    cv = model.load_cv(workspace, "web")
    cv["formats"]["ats"]["rubriques"].append("centres_interet")
    model.save_cv(workspace, cv)

    html = engine.render_html("web", layout="ats")

    assert 'data-section="centres_interet"' not in html and "Centres d’intérêt" not in html
    assert "centres_interet" in model.load_cv(workspace, "web")["formats"]["ats"]["rubriques"]  # the setting stays
    profile = model.load_profile(workspace)
    assert "centres_interet" not in model.printed_sections(profile, model.load_cv(workspace, "web"), "ats")
    assert "formation" in model.printed_sections(profile, model.load_cv(workspace, "web"), "ats")


def test_an_address_that_is_not_http_is_refused_before_anything_is_printed(full):
    profile = model.load_profile(full)
    profile["certifications"][0]["url"] = "javascript:alert(1)"
    with pytest.raises(model.ModelError, match="https:// ou http://"):
        engine.render_html("web", documents={"profil": profile, "cv": model.load_cv(full, "web")}, layout="ats")


def test_the_final_export_lists_a_new_section_item_marked_to_confirm(full):
    profile = model.load_profile(full)
    profile["a_confirmer"] = []
    profile["complements"][0]["texte"] = "à confirmer"
    model.save_profile(full, profile)

    with pytest.raises(ValueError, match="mentions à confirmer"):
        engine.render_html("web", final=True, layout="ats")


# ------------------------------------------------------------------------------------------ real PDFs


@pytest.fixture
def sensible(full):
    """All four sections enabled on a CV that keeps a sensible amount of content (3 skill groups, 2 projects)."""
    profile = model.load_profile(full)
    profile["certifications"] = [
        {"id": "cer-1", "titre": "Certification Python", "organisme": "Organisme", "date": "2025", "url": ""},
        {
            "id": "cer-2",
            "titre": "Certification réseau",
            "organisme": "Autre organisme",
            "date": "2024",
            "url": "https://example.com/certif",
        },
    ]
    profile["centres_interet"] = [
        {"id": f"cen-{n}", "texte": text} for n, text in enumerate(("Escalade", "Photo", "Échecs"))
    ]
    profile["competences_transversales"] = [
        {"id": f"tra-{n}", "texte": text} for n, text in enumerate(("Esprit d’équipe", "Rigueur", "Curiosité"))
    ]
    profile["complements"] = [{"id": "cpl-1", "titre": "Mobilité", "texte": "Permis B, véhicule personnel."}]
    model.save_profile(full, profile)
    for name in ("web", "generaliste"):
        cv = model.load_cv(full, name)
        cv["competences"] = cv["competences"][:3]
        cv["projets"] = cv["projets"][:2]
        model.save_cv(full, cv)
    return full


@pytest.mark.slow
@pytest.mark.parametrize(("name", "layout"), [("generaliste", "visuel"), ("web", "ats")])
def test_a_cv_with_all_the_new_sections_prints_to_one_extractable_a4_page(renderer, sensible, name, layout):
    html_path = engine.render_profile(name, final=False, layout=layout)
    cv = model.load_cv(sensible, name)
    pdf_path = html_path.with_suffix(".pdf")

    [(ok, payload)] = renderer.print_all([(html_path, pdf_path)])
    assert ok, payload
    engine.check_pdf(
        pdf_path,
        html_path.stem,
        max_pages=cv["max_pages"],
        required_sections=cv["formats"][model.LAYOUT_ALIASES[layout]]["rubriques"],
    )

    reader = PdfReader(pdf_path)
    assert len(reader.pages) == 1
    assert [round(float(side)) for side in reader.pages[0].mediabox[2:]] == [595, 842]
    text = reader.pages[0].extract_text()
    for wanted in (
        "Certification Python",
        "Certification réseau",
        "Organisme",
        "Escalade",
        "Échecs",
        "Esprit d’équipe",
    ):
        assert wanted in text
    assert "Mobilité" in text and "Permis B" in text
