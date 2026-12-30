"""The settings of `appearance_model.CHOICES` (spacing, sizes, decor, layout, header, photo), the ready-made looks and the
personal ones: nothing is written at the default, the ATS page only follows the neutral ones, and every value really
changes the printed page."""

from __future__ import annotations

import pytest

from seav import appearance_model as look
from seav import engine, recovery

PAIRS = [(part, key, value) for part, keys in look.CHOICES.items() for key, spec in keys.items() for value in spec[1]]


def html(apparence=None, layout="visuel", photo=False):
    documents = engine.load_documents("generaliste")
    if apparence is not None:
        documents["cv"]["apparence"] = apparence
    return engine.render_html("generaliste", documents, layout=layout)


def test_a_block_that_holds_only_defaults_prints_the_page_as_before(workspace):
    defaults = {part: {key: spec[2] for key, spec in keys.items()} for part, keys in look.CHOICES.items()}
    assert look.plan(defaults, "visuel").css == look.plan(None, "visuel").css == look.plan({}, "visuel").css
    assert look.plan(defaults, "ats").css == ""
    assert html(defaults) == html()


@pytest.mark.parametrize(("part", "key", "value"), PAIRS)
def test_every_value_is_valid_and_only_the_default_prints_nothing(part, key, value):
    block = {part: {key: value}}
    assert look.problems(look.normalise(block), "x") == []
    default, graphic_only = look.CHOICES[part][key][2:]
    changes = look.plan(block, "visuel", photo=True).css != look.plan(None, "visuel", photo=True).css
    # the skills change the template, not the CSS; the surtitre only prints when the CV has one (see the banner tests)
    assert changes == (value != default) or key in ("competences", "surtitre")
    # the ATS page only follows what is neutral: no setting that is not changes it
    assert look.plan(block, "ats", photo=True).css == "" or not graphic_only


def test_an_unknown_value_is_reported_in_french():
    found = look.problems(
        look.normalise({"decor": {"puces": "etoile"}, "disposition": {"colonne_droite": ["x"]}}), "CV"
    )
    assert any("puces" in text and "etoile" in text for text in found)
    assert any("colonne latérale" in text for text in found)


def test_the_side_column_can_be_inverted_and_resized(workspace):
    css = look.plan({"disposition": {"colonne": "gauche", "largeur": "etroite"}}, "visuel").css
    assert "grid-template-columns: 72mm 138mm" in css and "order: -1" in css and "border-right" in css


def test_a_section_moves_to_the_main_column(workspace):
    moved = [name for name in look.ASIDE_DEFAULT if name != "competences"]
    page = html({"disposition": {"colonne_droite": moved}})
    main, aside = page.split("<main>")[1].split("</main>")[0], page.split("<aside>")[1].split("</aside>")[0]
    assert 'data-section="competences"' in main and 'data-section="competences"' not in aside
    assert 'data-section="competences"' in html().split("<aside>")[1]


def test_skills_are_written_as_chips_or_a_list_in_the_graphic_page_only(workspace):
    assert '<ul class="chips">' in html({"decor": {"competences": "pastilles"}})
    assert '<ul class="chips">' not in html({"decor": {"competences": "pastilles"}}, layout="ats")
    plain = html({"decor": {"competences": "liste"}}).split('data-section="competences"')[1].split("</section>")[0]
    assert "<li>" in plain and "<p>" not in plain


def test_the_text_scale_still_applies_with_the_new_settings(workspace):
    big = html({"echelle": {"graphique": 1.2}, "espacement": {"interligne": "aere"}, "tailles": {"nom": "grand"}})
    assert "zoom: 1.15" in big and "line-height: 1.42" in big and "8.82pt" in big  # 7.35 pt x 1.2


def test_a_photo_too_big_for_the_header_is_warned_about():
    block = {"photo": {"afficher": True, "taille": "grande"}, "entete": {"hauteur": "compacte"}}
    assert any("photo" in text for text in look.warnings(block))
    assert not any("photo" in text for text in look.warnings({"photo": {"afficher": True}}))


@pytest.mark.parametrize("name", list(look.LOOKS))
def test_the_ready_made_looks_are_valid_and_change_the_page(name, workspace):
    block = look.LOOKS[name][2]
    assert look.problems(look.normalise(block), name) == []
    assert html(block) != html()


def test_a_personal_look_is_kept_without_its_picture_and_never_clashes_with_a_ready_made_one(tmp_path):
    block = {
        "couleurs": {"navy": "#123456"},
        "banniere": {"type": "image", "image": "img-" + "a" * 16, "moyenne": "#808080"},
    }
    kept = recovery.save_look_template(tmp_path, "  Mon  style ", block)
    assert kept == {"couleurs": {"navy": "#123456"}}  # the picture stays out
    assert list(recovery.look_templates(tmp_path)) == ["Mon style"]
    with pytest.raises(ValueError, match="modèle fourni"):
        recovery.save_look_template(tmp_path, "compact", block)
    with pytest.raises(ValueError, match="aucun réglage"):
        recovery.save_look_template(tmp_path, "Vide", {})
    assert recovery.delete_look_template(tmp_path, "Mon style") and not recovery.look_templates(tmp_path)
    assert not recovery.delete_look_template(tmp_path, "Mon style")
