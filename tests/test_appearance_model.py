"""The appearance of a CV (pure): schema, validation, contrast rules, generated CSS, and what the page really prints."""

from __future__ import annotations

import copy
import re

import pytest

from seav import appearance_model as look
from seav import engine, images, model

PICTURE = b"\xff\xd8\xff\xe0" + b"synthetic" * 20  # only the first bytes matter to the data address


def fake_uri(identifier: str) -> str:
    return f"data:image/jpeg;base64,FAKE{identifier}"


def render(workspace, cv_id="generaliste", layout="visuel", apparence=None, profile_change=None, supplied=None):
    documents = engine.load_documents(cv_id)
    if apparence is not None:
        documents["cv"]["apparence"] = apparence
    if profile_change:
        documents["profil"].update(profile_change)
    if supplied is not None:
        documents["images"] = supplied
    return engine.render_html(cv_id, documents, layout=layout)


# ------------------------------------------------------------------------------------------ colours


def test_contrast_is_the_wcag_ratio():
    assert look.contrast("#000000", "#ffffff") == pytest.approx(21)
    assert look.contrast("#ffffff", "#ffffff") == pytest.approx(1)
    assert look.contrast("#777777", "#ffffff") == pytest.approx(4.48, abs=0.02)


def test_the_text_colour_always_reads_on_any_solid_banner():
    # a grid across the whole colour cube: the chosen text colour never falls under 4.5 : 1
    steps = range(0, 256, 15)
    for red in steps:
        for green in steps:
            for blue in steps:
                background = f"#{red:02x}{green:02x}{blue:02x}"
                text = look.readable_text(background)
                assert look.contrast(text, background) >= look.MIN_CONTRAST, background


def test_dark_backgrounds_get_light_text_and_light_ones_dark_text():
    assert look.readable_text("#00192d") == "#ffffff"
    assert look.readable_text("#fff1d0") == look.DARK_TEXT
    assert look.readable_text("#e8a33d") != "#ffffff"  # mid orange: dark text is the better one


@pytest.mark.parametrize("name", list(look.PRESETS))
def test_every_preset_reads_on_every_stop_of_its_gradient(name):
    preset = look.PRESETS[name]
    for stop in preset["stops"]:
        assert look.contrast(preset["text"], stop) >= look.MIN_CONTRAST, (name, stop)
        assert look.contrast(preset["accent"], stop) >= look.MIN_CONTRAST, (name, stop, "accent")


def test_a_banner_picture_gets_a_veil_that_makes_its_average_readable():
    steps = range(0, 256, 15)
    for red in steps:
        for green in steps:
            for blue in steps:
                average = f"#{red:02x}{green:02x}{blue:02x}"
                text, veil = look.picture_text(average)
                assert look.contrast(text, look.blend(average, veil, look.SCRIM)) >= look.MIN_CONTRAST, average


def test_warnings_name_a_text_colour_that_does_not_read_on_the_page():
    assert look.warnings({}) == []
    found = look.warnings({"couleurs": {"ink": "#c0c0c0"}})
    assert any("texte principal" in line and "pour 1" in line for line in found)
    assert not look.warnings({"couleurs": {"ink": "#000000"}})


# ----------------------------------------------------------------------------- normalise and validate


def test_normalise_keeps_a_canonical_sparse_block():
    block = {
        "marges": {"ats": " larges ", "graphique": ""},
        "couleurs": {"navy": "#123abc", "ink": None},
        "echelle": {"graphique": 1.1000001},
        "modele": {},
        "inconnu": {"x": 1},
    }
    assert look.normalise(block) == {
        "couleurs": {"navy": "#123abc"},
        "echelle": {"graphique": 1.1},
        "marges": {"ats": "larges"},
        "inconnu": {"x": 1},
    }
    assert look.normalise({}) == {} and look.normalise(None) is None
    assert look.normalise(look.normalise(block)) == look.normalise(block)  # idempotent: saved files do not drift


def test_a_cv_without_appearance_stays_without_one_and_an_empty_block_disappears(workspace):
    cv = engine.load_documents("web")["cv"]
    assert "apparence" not in model.normalise_cv(cv)
    assert "apparence" not in model.normalise_cv({**cv, "apparence": {"modele": {}, "photo": {}}})
    assert "apparence" not in model.normalise_cv({**cv, "apparence": None})


def test_the_block_is_written_after_the_selections_and_survives_a_save_and_reload(workspace):
    profile, cvs = model.load_model(workspace)
    cvs["web"]["apparence"] = {"modele": {"style": "sobre"}, "couleurs": {"navy": "#123abc"}}
    model.save_model(workspace, profile, cvs)
    text = (workspace / "cvs" / "web.yaml").read_text(encoding="utf-8")
    assert text.index("formats:") < text.index("apparence:")
    assert model.load_model(workspace)[1]["web"]["apparence"] == {
        "modele": {"style": "sobre"},
        "couleurs": {"navy": "#123abc"},
    }
    other = (workspace / "cvs" / "generaliste.yaml").read_text(encoding="utf-8")
    assert "apparence" not in other


@pytest.mark.parametrize(
    ("block", "words"),
    [
        ({"modele": {"style": "baroque"}}, "le modèle « baroque » est inconnu"),
        ({"modele": {"colonnes": 3}}, "le nombre de colonnes"),
        ({"banniere": {"type": "neon"}}, "le type de bannière"),
        ({"banniere": {"type": "modele", "modele": "volcan"}}, "le modèle de bannière"),
        ({"banniere": {"type": "unie"}}, "demande une couleur"),
        ({"banniere": {"type": "unie", "couleur": "rouge"}}, "#123ABC"),
        ({"banniere": {"type": "image"}}, "demande une image"),
        ({"banniere": {"type": "image", "image": "../../secret"}}, "référence de l’image"),
        ({"photo": {"forme": "triangle"}}, "la forme de la photo"),
        ({"photo": {"afficher": "oui"}}, "oui ou non"),
        ({"couleurs": {"navy": "bleu"}}, "Titres et en-tête"),
        ({"police": {"titres": "comic"}}, "la police des titres"),
        ({"police": {"texte": "chakra"}}, "la police du texte"),
        ({"echelle": {"ats": 2}}, "entre 75% et 160%"),
        ({"echelle": {"graphique": "grand"}}, "entre 75% et 160%"),
        ({"marges": {"ats": "immenses"}}, "la marge du CV ats"),
        ({"couleurs": "tout"}, "n’a pas le bon format"),
        # typed by hand as a list, a mapping or `true`: a French refusal, never a crash (these are not hashable / not a number)
        ({"modele": {"style": ["sobre"]}}, "le modèle"),
        ({"modele": {"style": {"a": 1}}}, "le modèle"),
        ({"modele": {"colonnes": True}}, "le nombre de colonnes"),
        ({"banniere": {"type": ["unie"]}}, "le type de bannière"),
        ({"banniere": {"type": "modele", "modele": ["lagon"]}}, "le modèle de bannière"),
        ({"photo": {"forme": ["rond"]}}, "la forme de la photo"),
        ({"marges": {"graphique": ["larges"]}}, "la marge du CV graphique"),
    ],
)
def test_validation_names_the_file_and_the_problem_in_french(workspace, block, words):
    profile, cvs = model.load_model(workspace)
    cvs["web"]["apparence"] = block
    with pytest.raises(model.ModelError) as error:
        model.validate(profile, {key: model.normalise_cv(cv) for key, cv in cvs.items()})
    assert "cvs/web.yaml" in str(error.value) and words in str(error.value)


def test_a_bad_photo_reference_in_the_profile_is_refused(workspace):
    profile, cvs = model.load_model(workspace)
    profile["photo"] = "C:/Users/moi/photo.jpg"
    with pytest.raises(model.ModelError, match="référence de la photo"):
        model.validate(model.normalise_profile(profile), cvs)
    profile["photo"] = ""
    assert "photo" not in model.normalise_profile(profile)


@pytest.mark.parametrize(("average", "veil"), [("#f0f0f0", "255,255,255"), ("#101010", "0,0,0")])
def test_no_generated_gradient_has_transparency_and_the_picture_veil_is_a_flat_layer(average, veil):
    """Skia prints `linear-gradient(rgba(255,255,255,.5), …)` as a mid-grey veil (measured on the PDF pixels: the picture came
    out as 0.5 x picture + 64 instead of 0.5 x picture + 128), so the contrast worked out from the veil colour was wrong."""
    kinds = [{"type": "modele", "modele": name} for name in look.PRESETS]
    kinds += [{"type": "unie", "couleur": "#0b6e99"}, {"type": "image", "image": "img-0000aaaa", "moyenne": average}]
    for banner in kinds:
        css = look.plan({"banniere": banner}, "visuel", image_uri=fake_uri).css
        assert not re.search(r"gradient\([^;]*(rgba|transparent)", css), banner
    assert 'header::before { content: ""; position: absolute;' in css and f"background: rgba({veil},0.5); }}" in css


def test_an_unknown_colour_key_is_ignored_and_never_breaks_the_page(workspace):
    block = {"couleurs": {"navy": "#123456", "inconnue": "rouge;} </style>"}}
    assert "inconnue" not in look.effective(block)["couleurs"]
    html = render(workspace, apparence=block)
    assert "--navy: #123456;" in html and "inconnue" not in html and "</style><" not in html.split("<body")[0][-30:]


CLASSIC = {"type": "modele", "modele": "classique"}


def test_warnings_name_a_turquoise_that_does_not_read_in_the_original_header():
    assert not look.warnings({"couleurs": {"turquoise": "#1bc5eb"}, "banniere": CLASSIC})
    found = look.warnings({"couleurs": {"turquoise": "#0b6e99"}, "banniere": CLASSIC})
    assert any("poste" in line and "en-tête" in line for line in found)
    # another banner paints its own text colours: nothing to say
    assert not look.warnings({"couleurs": {"turquoise": "#0b6e99"}, "banniere": {"type": "aucune"}})


# -------------------------------------------------------------------------------------- effective + plan


def test_the_effective_appearance_fills_the_defaults():
    effective = look.effective(None)
    assert effective["style"] == "moderne" and effective["colonnes"] == 2
    assert effective["banniere"]["type"] == "aucune"
    assert effective["photo"] == {"afficher": False, "forme": "rond", "taille": "normale", "position": "droite"}
    assert effective["marges"] == {"graphique": "normales", "ats": "normales"}
    assert look.effective({"modele": {"style": "sobre"}})["style"] == "sobre"


def test_no_block_and_the_default_choices_change_nothing_in_the_page():
    for block in (None, {}):
        assert look.plan(block, "ats") == look.Plan()
        assert look.plan(block, "visuel").css == look.plan({"banniere": {"type": "aucune"}}, "visuel").css
    explicit_defaults = {
        "modele": {"style": "moderne", "colonnes": 2},
        "banniere": {"type": "modele", "modele": "classique"},
        "marges": {"graphique": "normales", "ats": "normales"},
        "photo": {"afficher": False},
    }
    for layout in ("visuel", "ats"):
        assert (
            look.plan(explicit_defaults, layout).css == "" and look.plan(explicit_defaults, layout).body_classes == ""
        )


def test_the_template_the_columns_and_the_photo_become_classes_of_the_graphic_page_only():
    block = {"modele": {"style": "professionnel", "colonnes": 1}, "photo": {"afficher": True}}
    graphic = look.plan(block, "visuel", photo=True)
    assert graphic.body_classes == " tpl-pro cols-1 has-photo" and graphic.models_css and graphic.single_column
    plain = look.plan(block, "ats", photo=True)
    assert plain.body_classes == "" and not plain.models_css and not plain.single_column
    assert "photo" not in plain.css and "header" not in plain.css


def test_colours_are_variables_of_the_graphic_page_only():
    block = {"couleurs": {"navy": "#123abc", "copper": "#aa5500"}}
    assert "body.visuel { --navy: #123abc; --copper: #aa5500; }" in look.plan(block, "visuel").css
    assert look.plan(block, "ats").css == ""


def test_fonts_scale_and_margins_follow_into_the_ats_page():
    block = {
        "police": {"titres": "georgia", "texte": "calibri"},
        "echelle": {"ats": 0.9, "graphique": 1.2},
        "marges": {"ats": "larges", "graphique": "etroites"},
    }
    ats = look.plan(block, "ats")
    assert "body { font-family: Calibri" in ats.css and "h1, h2, .job { font-family: Georgia" in ats.css
    assert "@page { size: A4; margin: 10mm 18mm; }" in ats.css and ".page { max-width: 174mm; }" in ats.css
    assert ats.text_scale == 0.9 and ats.body_classes == ""
    graphic = look.plan(block, "visuel")
    assert graphic.text_scale == 1.2 and "padding-left: 10mm" in graphic.css and "@page" not in graphic.css


def test_every_banner_option_paints_the_header_and_picks_a_readable_text_colour():
    none = look.plan({"banniere": {"type": "aucune"}}, "visuel").css
    assert "background: none" in none and "var(--ink)" in none and "border-top: 0" in none
    solid = look.plan({"banniere": {"type": "unie", "couleur": "#fff200"}}, "visuel").css
    assert "background: #fff200" in solid and f"color: {look.DARK_TEXT}" in solid
    dark = look.plan({"banniere": {"type": "unie", "couleur": "#001133"}}, "visuel").css
    assert "color: #ffffff" in dark
    preset = look.plan({"banniere": {"type": "modele", "modele": "lagon"}}, "visuel").css
    assert "linear-gradient(120deg, #0fb8c9" in preset and look.PRESETS["lagon"]["text"] in preset
    assert look.plan({"banniere": {"type": "modele", "modele": "classique"}}, "visuel").css == ""


def test_a_picture_banner_embeds_the_address_given_for_it_and_never_a_file():
    block = {"banniere": {"type": "image", "image": "img-0000bbbb", "moyenne": "#223344"}}
    css = look.plan(block, "visuel", image_uri=fake_uri).css
    assert 'url("data:image/jpeg;base64,FAKEimg-0000bbbb") center / cover no-repeat' in css
    assert "file:" not in css and "http" not in css
    with pytest.raises(ValueError, match="l’image elle-même"):
        look.plan(block, "visuel")


def test_the_generated_css_never_contains_markup_or_free_text():
    block = {
        "couleurs": {"navy": "#123abc"},
        "banniere": {"type": "unie", "couleur": "#aabbcc"},
        "police": {"titres": "georgia", "texte": "arial"},
    }
    css = look.plan(block, "visuel").css
    assert "<" not in css and "</style" not in css


# -------------------------------------------------------------------------------- what the page prints


def test_a_cv_with_no_appearance_prints_byte_for_byte_what_it_always_printed(workspace):
    plain = render(workspace)
    explicit = render(workspace, apparence={"modele": {"style": "moderne", "colonnes": 2}})
    assert explicit == plain
    assert "tpl-" not in plain and "has-photo" not in plain and "cols-1" not in plain
    assert re.search(r'<body class="visuel">', plain)


def test_the_template_and_the_columns_reach_the_page(workspace):
    sober = render(workspace, apparence={"modele": {"style": "sobre"}})
    assert '<body class="visuel tpl-sobre">' in sober and ".tpl-sobre h2" in sober
    single = render(workspace, apparence={"modele": {"colonnes": 1}})
    assert '<div class="columns single">' in single and "<aside>" not in single and "cols-1" in single
    default = render(workspace)
    assert "<aside>" in default and "single" not in default and ".tpl-sobre" not in default


def test_the_ats_page_is_the_same_whatever_the_graphic_choices(workspace):
    plain = render(workspace, layout="ats")
    every_graphic_option = {
        "modele": {"style": "professionnel", "colonnes": 1},
        "banniere": {"type": "unie", "couleur": "#112233"},
        "photo": {"afficher": True, "forme": "arrondi"},
        "couleurs": {"navy": "#ff0000", "ink": "#00ff00"},
    }
    supplied = {"img-0000aaaa": PICTURE}
    styled = render(
        workspace,
        layout="ats",
        apparence=every_graphic_option,
        profile_change={"photo": "img-0000aaaa"},
        supplied=supplied,
    )
    assert styled == plain  # not a byte more: no image, no decoration, no class, no colour
    assert "<img" not in styled and "data:image" not in styled and "photo" not in styled


def test_ats_follows_only_fonts_scale_and_margins(workspace):
    styled = render(
        workspace,
        layout="ats",
        apparence={"police": {"texte": "verdana"}, "echelle": {"ats": 0.8}, "marges": {"ats": "etroites"}},
    )
    assert "font-family: Verdana" in styled and "margin: 5mm 10mm" in styled and "<img" not in styled
    base = render(workspace, layout="ats")
    assert styled != base and len(styled) > len(base)


def test_the_photo_is_in_the_graphic_page_only_when_the_cv_turns_it_on(workspace):
    pictures = {"img-0000aaaa": PICTURE}
    profile_photo = {"photo": "img-0000aaaa"}
    off = render(workspace, profile_change=profile_photo, supplied=pictures)
    assert "<img" not in off  # default OFF
    on = render(
        workspace,
        apparence={"photo": {"afficher": True}},
        profile_change=profile_photo,
        supplied=pictures,
    )
    assert on.count("<img") == 1 and 'class="photo"' in on and "has-photo" in on
    assert "data:image/jpeg;base64," in on and 'src="file' not in on and "http" not in re.findall(r'src="[^"]*"', on)[0]
    no_photo = render(workspace, apparence={"photo": {"afficher": True}})  # the profile has none: nothing to show
    assert "<img" not in no_photo and "has-photo" not in no_photo


def test_the_photo_shape_is_a_corner_radius(workspace):
    html = render(
        workspace,
        apparence={"photo": {"afficher": True, "forme": "carre"}},
        profile_change={"photo": "img-0000aaaa"},
        supplied={"img-0000aaaa": PICTURE},
    )
    rule = re.search(r"body\.visuel \.photo \{[^}]*\}", html)
    assert rule is not None and "border-radius: 0;" in rule.group(0)


def test_a_picture_banner_is_embedded_as_a_data_address_without_any_file_reference(workspace):
    block = {"banniere": {"type": "image", "image": "img-0000bbbb", "moyenne": "#223344"}}
    html = render(workspace, apparence=block, supplied={"img-0000bbbb": PICTURE})
    assert 'url("data:image/jpeg;base64,' in html
    sheet = html.split("</style>")[0]
    assert "file:" not in sheet and "images/img-" not in sheet
    assert all(address.startswith("data:") for address in re.findall(r'url\("?([^")]*)', sheet))


def test_a_missing_picture_is_a_french_error_and_never_a_blank_banner(workspace):
    block = {"banniere": {"type": "image", "image": "img-0000bbbb", "moyenne": "#223344"}}
    with pytest.raises(ValueError, match="introuvable dans le dossier images"):
        render(workspace, apparence=block)
    with pytest.raises(ValueError, match="introuvable"):
        render(workspace, apparence={"photo": {"afficher": True}}, profile_change={"photo": "img-0000aaaa"})


def test_a_picture_in_the_images_folder_is_read_when_nothing_is_supplied(workspace):
    (workspace / "images").mkdir()
    images.path_for(workspace, "img-0000aaaa").write_bytes(PICTURE)
    html = render(
        workspace,
        apparence={"photo": {"afficher": True}},
        profile_change={"photo": "img-0000aaaa"},
    )
    assert 'class="photo"' in html


def test_the_text_scale_of_a_cv_beats_the_theme_and_an_explicit_argument_beats_both(workspace):
    documents = engine.load_documents("generaliste")
    base = engine.render_html("generaliste", documents)
    documents["cv"]["apparence"] = {"echelle": {"graphique": 1.25}}
    bigger = engine.render_html("generaliste", documents)
    forced = engine.render_html("generaliste", documents, text_scale=1.0)
    assert bigger != base and forced != bigger
    assert "font: 9.188pt" in bigger  # 7.35 pt at 125 %
    assert "font: 7.35pt" in forced


def test_resolve_hands_the_appearance_and_the_photo_choice_to_the_page(workspace):
    profile, cvs = model.load_model(workspace)
    profile["photo"] = "img-0000aaaa"
    cv = copy.deepcopy(cvs["generaliste"])
    assert (
        model.resolve_composed(profile, cv, "visuel")["apparence"] == {}
        and model.resolve_composed(profile, cv, "visuel")["photo_id"] == ""
    )
    cv["apparence"] = {"photo": {"afficher": True}}
    assert model.resolve_composed(profile, cv, "visuel")["photo_id"] == "img-0000aaaa"
    assert model.resolve_composed(profile, cv, "ats")["photo_id"] == ""  # never in ATS
    assert model.resolve_composed(profile, cv, "visuel")["apparence"] == {"photo": {"afficher": True}}


def test_a_picture_reference_is_a_valid_id_and_nothing_else():
    for good in ("img-0123abcd", "img-ffffffff"):
        assert images.valid_id(good)
    for bad in ("", "img-123", "img-0123ABCD", "img-0123abcd.jpg", "../img-0123abcd", "img-0123abcdx", None, 5):
        assert not images.valid_id(bad)


def test_the_contrast_fix_nudges_only_the_colours_that_do_not_read_and_keeps_their_hue():
    assert look.contrast_fix({}) == ({}, [])  # nothing to mend: nothing written
    block = {"couleurs": {"ink": "#c0c0c0", "navy": "#00192d"}}
    fixed, changes = look.contrast_fix(block)
    assert [(c["part"], c["key"]) for c in changes] == [("couleurs", "ink")]  # the navy already reads
    assert changes[0]["before"] == "#c0c0c0" and changes[0]["ratio_before"] < 4.5 <= changes[0]["ratio_after"]
    assert fixed["couleurs"]["navy"] == "#00192d" and fixed["couleurs"]["ink"] == changes[0]["after"]
    assert look.warnings(fixed) == [] and block["couleurs"]["ink"] == "#c0c0c0"  # the input is left alone
    blue, _ = look.contrast_fix({"couleurs": {"ink": "#8fa8c8"}})
    assert blue["couleurs"]["ink"] != "#8fa8c8" and look.contrast(blue["couleurs"]["ink"], "#ffffff") >= 4.5


def test_the_contrast_fix_follows_the_theme_colours_and_lightens_text_on_a_dark_page():
    fixed, changes = look.contrast_fix({}, {"ink": "#aaaaaa"})  # the theme's grey text is written in the CV
    assert fixed["couleurs"]["ink"] != "#aaaaaa" and changes[0]["key"] == "ink"
    dark, _ = look.contrast_fix(
        {"couleurs": {"paper": "#10202e", "ice": "#10202e", "ink": "#303030", "muted": "#404040"}}
    )
    assert look.contrast(dark["couleurs"]["ink"], "#10202e") >= 4.5 and dark["couleurs"]["ink"] > "#303030"


def test_the_contrast_fix_mends_hand_set_header_texts_the_banner_colours_and_the_picture_veil():
    banner = {"type": "degrade", "couleur": "#00192d", "couleur2": "#021426", "textes": {"poste": "#0b2a45"}}
    fixed, changes = look.contrast_fix({"banniere": banner})
    assert [c["key"] for c in changes] == ["textes.poste"] and look.warnings(fixed) == []
    split = {"banniere": {"type": "degrade", "couleur": "#1a1a1a", "couleur2": "#eeeeee"}}  # no text reads on both
    assert look.warnings(split)
    fixed, changes = look.contrast_fix(split)
    assert [c["key"] for c in changes] == ["couleur", "couleur2"] and look.warnings(fixed) == []
    picture = {"banniere": {"type": "image", "image": "img-0a0b0c0d", "moyenne": "#7a7a7a", "voile": 0}}
    assert look.warnings(picture)
    fixed, changes = look.contrast_fix(picture)
    assert [c["key"] for c in changes] == ["voile"] and fixed["banniere"]["voile"] > 0
    assert look.warnings(fixed) == [] and fixed["banniere"]["image"] == "img-0a0b0c0d"  # the picture stays
    assert look.contrast_fix(fixed)[1] == []  # already mended: nothing more to do
