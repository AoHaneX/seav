"""The settings a banner adds to its type: gradient, veil, top rule, ornaments, text colours, surtitre (ADR 0024)."""

from __future__ import annotations

import pytest

from seav import appearance_model as look
from seav import engine, model


def css(block, **options) -> str:
    return look.plan(block, "visuel", image_uri=lambda _id: "data:image/jpeg;base64,AAAA", **options).css


def test_a_band_with_nothing_added_prints_what_it_always_printed():
    assert look.plan({"banniere": {"type": "modele", "modele": "classique"}}, "visuel").css == ""


def test_the_top_rule_of_the_original_band_can_be_removed_without_moving_the_text():
    off = css({"banniere": {"type": "modele", "modele": "classique", "filet": {"actif": False}}})
    assert "header { border-top: 0; padding-top: 8.5mm; }" in off  # the 2.5 mm the rule took is given back as padding
    thick = css({"banniere": {"type": "modele", "filet": {"epaisseur": 4, "couleur": "#ff0000"}}})
    assert "border-top: 4mm solid #ff0000; padding-top: 4.5mm;" in thick


def test_a_gradient_banner_has_two_colours_an_angle_and_a_readable_text():
    banner = {"type": "degrade", "couleur": "#00192d", "couleur2": "#021426", "angle": 90}
    assert look.problems({"banniere": banner}, "x") == []
    text = css({"banniere": banner})
    assert "linear-gradient(90deg, #00192d, #021426)" in text
    assert "color: #ffffff" in text  # white on navy
    light = css({"banniere": {"type": "degrade", "couleur": "#fff1d0", "couleur2": "#ffc9a8"}})
    assert "linear-gradient(135deg, #fff1d0, #ffc9a8)" in light and "color: #0b1620" in light  # dark on light
    assert look.problems({"banniere": {"type": "degrade", "couleur": "#00192d"}}, "x")  # the second colour is needed


def test_the_veil_of_a_picture_is_a_setting_and_the_text_follows_it():
    picture = {"type": "image", "image": "img-0a0b0c0d", "moyenne": "#707070"}
    assert "rgba(0,0,0,0.5)" in css({"banniere": picture}) or "rgba(255,255,255,0.5)" in css({"banniere": picture})
    assert "0.8)" in css({"banniere": {**picture, "voile": 80}})
    assert look.problems({"banniere": {**picture, "voile": 95}}, "x")
    assert look.problems({"banniere": {**picture, "voile": 0}}, "x") == []


def test_the_ornaments_have_a_colour_an_opacity_a_size_a_side_and_can_be_turned_off():
    base = {"type": "degrade", "couleur": "#00192d", "couleur2": "#021426"}
    assert ".bubble { display: none; }" in css({"banniere": base})  # a gradient has none unless asked
    on = css({"banniere": {**base, "decorations": {"couleur": "#27e0ff", "opacite": 50, "taille": "grande"}}})
    assert "rgba(39,224,255,0.4)" in on and "width: 10.5mm" in on  # 0.8 x 50 % ; 7 mm x 1.5
    left = css({"banniere": {**base, "decorations": {"position": "gauche"}}})
    assert "left: 27mm; right: auto" in left
    off = css({"banniere": {"type": "modele", "decorations": {"actif": False}}})
    assert "header::after, body.visuel .bubble { display: none; }" in off
    assert look.problems({"banniere": {"decorations": {"taille": "enorme", "opacite": 120, "couleur": "bleu"}}}, "x")


def test_the_header_texts_can_be_coloured_one_by_one_and_a_poor_contrast_is_said():
    banner = {"type": "degrade", "couleur": "#00192d", "couleur2": "#021426"}
    texts = {"nom": "#ffffff", "poste": "#1bc5eb", "contact": "#e8edff", "liens": "#ffffff", "soulignement": "#1bc5eb"}
    text = css({"banniere": {**banner, "textes": texts}})
    assert "header h1 { color: #ffffff; }" in text and "header nav a { border-bottom-color: #1bc5eb; }" in text
    assert look.warnings({"banniere": {**banner, "textes": texts}}) == []
    poor = look.warnings({"banniere": {**banner, "textes": {"poste": "#0b2a45"}}})
    assert any("l’intitulé du poste" in line for line in poor)
    assert look.problems({"banniere": {"textes": {"nom": "blanc", "inconnu": "#ffffff"}}}, "x")


def test_a_gradient_from_dark_to_light_that_no_one_text_colour_can_read_on_is_flagged():
    found = look.warnings({"banniere": {"type": "degrade", "couleur": "#00192d", "couleur2": "#ffffff"}})
    assert any("difficile à lire" in line for line in found)


def test_the_surtitre_prints_only_when_the_cv_has_one_and_never_in_ats():
    block = {"banniere": {"type": "modele"}}
    assert ".kicker" not in look.plan(block, "visuel").css
    shown = look.plan(block, "visuel", kicker=True).css
    assert "text-transform: uppercase" in shown and "color: var(--turquoise)" in shown
    assert (
        ".kicker { display: none; }" in look.plan({**block, "entete": {"surtitre": "non"}}, "visuel", kicker=True).css
    )
    custom = look.plan(
        {"banniere": {"type": "unie", "couleur": "#0b6e99", "textes": {"surtitre": "#ffffff"}}}, "visuel", kicker=True
    )
    assert "color: #ffffff; position: relative" in custom.css


def test_the_header_text_can_be_aligned_to_the_right_but_not_under_a_right_hand_photo():
    assert "text-align: right" in css({"entete": {"alignement": "droite"}})
    found = look.warnings({"entete": {"alignement": "droite"}, "photo": {"afficher": True}})
    assert any("sous la photo" in line for line in found)


def test_the_page_colour_is_one_of_the_colours_and_the_new_settings_survive_normalising():
    assert "paper" in look.COLORS and "--paper: #faf7f2" in css({"couleurs": {"paper": "#faf7f2"}})
    block = look.normalise(
        {
            "banniere": {
                "type": "unie",
                "couleur": " #0b6e99 ",
                "filet": {"epaisseur": 2.456, "couleur": ""},
                "textes": {},
            }
        }
    )
    assert block["banniere"] == {"type": "unie", "couleur": "#0b6e99", "filet": {"epaisseur": 2.46}}


@pytest.fixture
def cv_and_profile():
    profile = model.normalise_profile({"nom": "Ada Test", "email": "ada@example.org"})
    cv = model.normalise_cv({"id": "x", "nom": "X", "template": "visuel.html", "titre": "Développeuse"})
    return profile, cv


def test_the_surtitre_of_a_cv_is_kept_trimmed_checked_and_printed_in_the_header(cv_and_profile):
    profile, cv = cv_and_profile
    assert "surtitre" not in model.normalise_cv(cv)  # a CV that never wrote one has the file it always had
    cv["surtitre"] = "  Python ·  Backend "
    cv = model.normalise_cv(cv)
    assert cv["surtitre"] == "Python · Backend"
    page = engine.render_html("x", {"profil": profile, "cv": cv}, theme="", layout="visuel")
    assert '<p class="kicker">Python · Backend</p>' in page
    assert "kicker" not in engine.render_html("x", {"profil": profile, "cv": cv}, theme="", layout="ats")
    too_long = model.normalise_cv({**cv, "surtitre": "x" * (model.SURTITRE_MAX + 1)})
    with pytest.raises(model.ModelError):
        model.validate(profile, {"x": too_long})
