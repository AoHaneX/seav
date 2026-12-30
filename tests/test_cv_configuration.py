"""Tests for dual layouts, editable competency groups and section ordering."""

from __future__ import annotations

import copy
import re
from html.parser import HTMLParser

import pytest

from seav import engine, model
from seav.engine import load_documents, read_text_scale, render_html, render_profile, scale_font_sizes
from seav.workspace import STYLES


class DocumentInspector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_main = False
        self.in_heading = False
        self.headings = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "main":
            self.in_main = True
        elif self.in_main and tag == "h2":
            self.in_heading = True
            self.headings.append("")
        elif tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)

    def handle_endtag(self, tag):
        if tag == "main":
            self.in_main = False
        elif tag == "h2":
            self.in_heading = False

    def handle_data(self, data):
        if self.in_heading:
            self.headings[-1] += data.strip()


def test_legacy_competency_text_is_migrated_to_editable_items():
    profile = model.normalise_profile({"competences": {"#1": {"titre": "Exemple", "texte": "Python, pytest, SQL"}}})

    assert profile["competences"]["#1"]["elements"] == []  # v2 has no "texte": the v1 -> v2 migration converts it
    assert profile["competences"]["#1"]["texte"] == "Python, pytest, SQL"  # and nothing is dropped silently


def test_multiline_competency_string_becomes_a_list():
    profile = model.normalise_profile(
        {"competences": {"#1": {"titre": "Exemple", "elements": "Python\n\n pytest \nSQL"}}}
    )

    assert [chip["texte"] for chip in profile["competences"]["#1"]["elements"]] == ["Python", "pytest", "SQL"]


def test_saved_groups_are_numbered_and_keep_ordered_item_lists(workspace):
    groups = model.load_profile(workspace)["competences"]

    assert list(groups) == [f"#{index}" for index in range(1, len(groups) + 1)]
    assert all(isinstance(group["elements"], list) for group in groups.values())
    assert all(group["elements"] for group in groups.values())


def test_default_ats_order_is_independent_and_validated(workspace):
    cv = model.normalise_cv({"id": "x"})

    assert tuple(cv["formats"]["ats"]["rubriques"]) == model.DEFAULT_ATS_SECTIONS
    assert tuple(cv["formats"]["graphique"]["rubriques"]) == model.DEFAULT_GRAPHIC_SECTIONS
    profile = model.load_profile(workspace)
    for sections, wording in ((["profil", "profil"], "dupliquées"), (["profil", "inconnue"], "inconnues")):
        broken = copy.deepcopy(cv) | {"id": "x"}
        broken["formats"]["ats"]["rubriques"] = sections
        assert any(wording in problem for problem in model.check(profile, {"x": broken}))


def test_rendered_ats_uses_configured_text_order_and_keeps_links(workspace):
    html_path = render_profile("generaliste", final=False, layout="ats", output_suffix="_ATS_test")
    inspector = DocumentInspector()
    inspector.feed(html_path.read_text(encoding="utf-8"))

    assert inspector.headings == [
        "Profil",
        "Compétences",
        "Expériences professionnelles",
        "Projets",
        "Formation",
        "Langues",
    ]
    assert any(link.startswith("https://") for link in inspector.links)


def test_project_can_be_hidden_from_ats_only(workspace):
    profile = model.load_profile(workspace)
    profile["projets"]["bibliotheque"]["masquer_ats"] = True
    cv = model.load_cv(workspace, "backend")
    documents = {"profil": profile, "cv": cv}

    graphic = engine.render_html("backend", documents, layout="visuel")
    ats = engine.render_html("backend", documents, layout="ats")

    assert "Bibliothèque de quartier" in graphic
    assert "Bibliothèque de quartier" not in ats
    assert "Station météo" in graphic
    assert "Station météo" in ats


def test_project_and_link_can_be_hidden_from_the_graphic_format_only(workspace):
    profile = model.load_profile(workspace)
    profile["projets"]["meteo"]["masquer_graphique"] = True
    profile["liens"][1]["masquer_graphique"] = True  # LinkedIn
    documents = {"profil": profile, "cv": model.load_cv(workspace, "backend")}

    graphic = engine.render_html("backend", documents, layout="visuel")
    ats = engine.render_html("backend", documents, layout="ats")

    assert "Station météo" not in graphic and "Station météo" in ats
    assert "linkedin.com" not in graphic and "linkedin.com" in ats


def test_visual_font_sizes_follow_the_readable_design():
    css = (STYLES / "visuel.css").read_text(encoding="utf-8")

    for declaration in (
        "font-size: 21.5pt",
        "font-size: 13pt",
        "font-size: 9.4pt",
        "font-size: 7.8pt",
        "font-size: 6.9pt",
    ):
        assert declaration in css


def test_the_density_grows_the_text_of_the_graphic_page_but_never_its_fixed_height_header():
    css = "h1 { font-size: 20pt; }\nheader nav, .contacts { font-size: 10pt; }\nmain p { font-size: 10pt; }\n.job, h2 { font-size: 10pt; }"
    grown = scale_font_sizes(css, 1.2, 1.0)
    assert "h1 { font-size: 20pt; }" in grown and "header nav, .contacts { font-size: 10pt; }" in grown
    assert "main p { font-size: 12pt; }" in grown
    assert ".job, h2 { font-size: 12pt; }" in grown  # a rule shared with the body follows the body
    assert scale_font_sizes(css, 1.2) == scale_font_sizes(css, 1.2, 1.2)  # no separate header scale: one scale for all


def test_a_header_shrinks_with_the_text_but_does_not_grow_with_it(workspace):
    documents = load_documents("web")
    sizes = {}
    for percent in (85, 100, 130):
        cv = {**documents["cv"], "apparence": {"densite": {"mode": "personnalise", "perso": {"texte": percent}}}}
        html = render_html("web", {**documents, "cv": cv}, layout="visuel")
        sizes[percent] = (
            re.search(r"h1 \{[^}]*font-size: ([0-9.]+)pt", html),
            re.search(r"body \{[^}]*font: ([0-9.]+)pt", html),
        )
    h1 = {percent: float(found[0].group(1)) for percent, found in sizes.items()}
    body = {percent: float(found[1].group(1)) for percent, found in sizes.items()}
    assert h1[130] == h1[100] and h1[85] < h1[100]  # shrinks, never grows
    assert body[130] > body[100] > body[85]  # the page's text follows the setting


def test_the_header_keeps_its_line_height_when_the_density_opens_the_lines_of_the_page(workspace):
    documents = load_documents("web")

    def printed(layout, line):
        cv = {**documents["cv"], "apparence": {"densite": {"mode": "personnalise", "perso": {"interligne": line}}}}
        return render_html("web", {**documents, "cv": cv}, layout=layout)

    assert "header { line-height: 1.25; }" in printed("visuel", 120)  # the band has a fixed height
    assert "header { line-height" not in printed("visuel", 100) and "header { line-height" not in printed("visuel", 92)
    assert "header { line-height" not in printed("ats", 120)  # the ATS header is not a fixed band


def test_global_text_scale_changes_point_sizes():
    assert read_text_scale(":root { --text-scale: 1.10; }") == 1.10
    theme = ":root { --text-scale-visuel: 0.90; --text-scale-ats: 1.15; }"
    assert read_text_scale(theme, "visuel") == 0.90
    assert read_text_scale(theme, "ats") == 1.15
    assert "font-size: 11pt" in scale_font_sizes("font-size: 10pt", 1.10)
    with pytest.raises(ValueError):
        read_text_scale(":root { --text-scale: 1.70; }")


def test_starter_theme_keeps_the_variables_the_editor_relies_on(workspace):
    theme = (workspace / "styles" / "theme.css").read_text(encoding="utf-8")

    assert read_text_scale(theme, "visuel") == 1.10
    assert read_text_scale(theme, "ats") == 1.00
