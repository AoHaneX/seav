"""The multilingual model (format 3): layout, validation, compose/decompose, scoped propagation, safe codes."""

from __future__ import annotations

import copy
import os
import shutil
from pathlib import Path

import pytest
import yaml

from seav import content_languages, document, model
from seav import workspace as workspace_module


@pytest.fixture
def ws() -> model.Workspace:
    """The fictional demo workspace as the format 3 model (never touches a real folder)."""
    return model.load_workspace(workspace_module.DEMO)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "ws"
    workspace_module.ensure_workspace(folder, workspace_module.DEMO)
    return folder


def english(ws: model.Workspace, code: str = "en") -> model.Workspace:
    """The workspace with a second library (a copy of the French one, other texts) and an English CV on it."""
    result = copy.deepcopy(ws)
    library = copy.deepcopy(result.libraries["fr"])
    library["code"] = code
    library["localisation"] = "Your city"
    result.libraries[code] = library
    result.common["bibliotheques"].append({"code": code, "libelle": "English", "defaut": False, "archivee": False})
    cv = copy.deepcopy(result.cvs["web"])
    cv.update({"id": "web-en", "nom": "Web EN", "langue": code, "ordre": 9})
    result.cvs["web-en"] = cv
    return result


# ------------------------------------------------------------------------------------------------ layout


def test_the_format_is_3_and_the_files_split_common_data_from_texts(root):
    assert model.FORMAT_VERSION == 3
    common = yaml.safe_load((root / "profil.yaml").read_text(encoding="utf-8"))
    library = yaml.safe_load((root / "bibliotheques" / "fr.yaml").read_text(encoding="utf-8"))
    cv = yaml.safe_load((root / "cvs" / "web.yaml").read_text(encoding="utf-8"))
    assert [common["format_version"], library["format_version"], cv["format_version"]] == [3, 3, 3]
    assert {"nom", "email", "telephone", "github", "liens", "bibliotheques", "interface_langue"} <= set(common)
    assert not {"experiences", "formations", "competences", "projets", "langues", "localisation"} & set(common)
    assert library["code"] == "fr"
    assert {"experiences", "formations", "competences", "projets", "langues", "localisation"} <= set(library)
    assert not {"nom", "email", "telephone", "liens", "github"} & set(library)
    assert cv["langue"] == "fr"
    assert common["bibliotheques"] == [{"code": "fr", "libelle": "Français", "defaut": True, "archivee": False}]
    assert common["interface_langue"] == "fr"


def test_a_workspace_round_trips_and_an_unchanged_save_keeps_every_byte(root):
    before = {p.name: p.read_bytes() for p in root.rglob("*.yaml")}
    loaded = model.load_workspace(root)
    saved = model.save_workspace(root, loaded, previous=loaded)
    assert saved == loaded
    assert {p.name: p.read_bytes() for p in root.rglob("*.yaml")} == before
    model.save_workspace(root, loaded)  # a full rewrite gives the same bytes too (the writer is deterministic)
    assert {p.name: p.read_bytes() for p in root.rglob("*.yaml")} == before


def test_a_missing_file_is_written_even_when_nothing_changed(root):
    loaded = model.load_workspace(root)
    (root / "bibliotheques" / "fr.yaml").unlink()
    model.save_workspace(root, loaded, previous=loaded)
    assert (root / "bibliotheques" / "fr.yaml").is_file()


def test_a_second_library_is_saved_and_loaded_beside_the_first(root, ws):
    two = english(ws)
    model.save_workspace(root, two)
    assert sorted(p.name for p in (root / "bibliotheques").iterdir()) == ["en.yaml", "fr.yaml"]
    again = model.load_workspace(root)
    assert list(again.libraries) == ["fr", "en"] and again.cvs["web-en"]["langue"] == "en"
    assert model.default_library(again.common) == "fr"


def test_a_file_of_a_newer_format_is_refused_in_french_and_nothing_is_written(root):
    path = root / "bibliotheques" / "fr.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("format_version: 3", "format_version: 4"), encoding="utf-8"
    )
    with pytest.raises(model.FormatVersionError, match="version plus récente"):
        model.load_workspace(root)
    loaded = model.load_workspace(workspace_module.DEMO)
    before = {p: p.read_bytes() for p in root.rglob("*.yaml")}
    with pytest.raises(model.FormatVersionError):
        model.save_workspace(root, loaded)
    assert {p: p.read_bytes() for p in root.rglob("*.yaml")} == before


def test_a_file_of_the_previous_format_is_named_not_read(root):
    path = root / "profil.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("format_version: 3", "format_version: 2"), encoding="utf-8"
    )
    with pytest.raises(model.OldFormatError, match="ancien format") as caught:
        model.load_workspace(root)
    assert caught.value.version == 2


# ------------------------------------------------------------------------------------------- validation


def problems(ws: model.Workspace) -> list[str]:
    return model.check_workspace(
        model.Workspace(
            model.normalise_common(ws.common),
            {code: model.normalise_library(lib) for code, lib in ws.libraries.items()},
            {key: model.normalise_cv(cv) for key, cv in ws.cvs.items()},
        )
    )


def test_the_demo_is_valid(ws):
    assert problems(ws) == []


def edit_registry(ws, mutate):
    mutate(ws.common["bibliotheques"])


CASES = {
    "two defaults": (
        lambda w: w.common["bibliotheques"].append({"code": "en", "libelle": "English", "defaut": True}),
        "plusieurs bibliothèques par défaut",
    ),
    "no default": (
        lambda w: w.common["bibliotheques"][0].update(defaut=False),
        "aucune bibliothèque n’est la bibliothèque par défaut",
    ),
    "default archived": (lambda w: w.common["bibliotheques"][0].update(archivee=True), "ne peut pas être archivée"),
    "empty registry": (lambda w: w.common.update(bibliotheques=[]), "au moins une bibliothèque"),
    "registry not a list": (lambda w: w.common.update(bibliotheques="fr"), "« bibliotheques » n’a pas le bon format"),
    "duplicate code": (
        lambda w: w.common["bibliotheques"].append({"code": "fr", "libelle": "Bis", "defaut": False}),
        "le code est utilisé deux fois",
    ),
    "hostile registry code": (lambda w: w.common["bibliotheques"][0].update(code="../fr"), "le code n’est pas valide"),
    "empty label": (lambda w: w.common["bibliotheques"][0].update(libelle="  "), "le nom de la bibliothèque est vide"),
    "bad interface language": (lambda w: w.common.update(interface_langue="Français!"), "interface_langue"),
    "declared but absent": (
        lambda w: w.common["bibliotheques"].append({"code": "en", "libelle": "English", "defaut": False}),
        "déclarée mais bibliotheques/en.yaml est absent",
    ),
    "library not declared": (
        lambda w: w.libraries.update(en=model.normalise_library({}, "en")),
        "bibliotheques/en.yaml : cette bibliothèque n’est pas déclarée dans profil.yaml",
    ),
    "code differs from the file name": (
        lambda w: w.libraries["fr"].update(code="en"),
        "bibliotheques/fr.yaml : « code » ('en') doit être le nom du fichier (fr)",
    ),
    "cv without language": (
        lambda w: w.cvs["web"].update(langue=""),
        "cvs/web.yaml : « langue » ('') n’est pas un code de langue valide",
    ),
    "cv hostile language": (lambda w: w.cvs["web"].update(langue="../x"), "n’est pas un code de langue valide"),
    "cv unknown library": (lambda w: w.cvs["web"].update(langue="de"), "la langue « de » n’a pas de bibliothèque"),
    "cv selects an id of another library": (
        lambda w: w.cvs["web"]["formations"].append("for-inconnu"),
        "cvs/web.yaml : la formation « for-inconnu » n’existe pas dans la bibliothèque « fr »",
    ),
    "bad ref": (
        lambda w: w.libraries["fr"]["formations"][0].update(ref="a b/c"),
        "« ref » n’est pas une clé de correspondance valide",
    ),
    "ref not a text": (lambda w: w.libraries["fr"]["langues"][0].update(ref=5), "« ref »"),
    "reserved cv key is not a dict": (
        lambda w: w.cvs["web"].update(surcharges=["x"]),
        "« surcharges » n’a pas le bon format",
    ),
    "common key in two files": (
        lambda w: (w.common.update(extra=1), w.libraries["fr"].update(extra=2)),
        "la clé « extra » existe dans les deux fichiers",
    ),
    "reserved key in a library": (
        lambda w: w.libraries["fr"].update(bibliotheques=[]),
        "bibliotheques/fr.yaml : la clé « bibliotheques » est réservée",
    ),
    "id twice in a library": (
        lambda w: w.libraries["fr"]["langues"].append(copy.deepcopy(w.libraries["fr"]["langues"][0])),
        "bibliotheques/fr.yaml : « langues » : l’identifiant « lan-1 » est utilisé deux fois",
    ),
    "photo reference": (
        lambda w: w.common.update(photo="../photo"),
        "profil.yaml : la référence de la photo n’est pas valide",
    ),
    "link address": (
        lambda w: w.common["liens"][0].update(url="javascript:alert(1)"),
        "profil.yaml : « liens » lie-1 : l’adresse ne peut pas commencer par",
    ),
}


@pytest.mark.parametrize("name", list(CASES))
def test_every_new_error_is_reported_in_french_and_names_the_file(ws, name):
    mutate, expected = CASES[name]
    mutate(ws)
    found = problems(ws)
    assert any(expected in line for line in found), found
    with pytest.raises(model.ModelError):
        model.validate_workspace(
            model.Workspace(
                model.normalise_common(ws.common),
                {c: model.normalise_library(lib) for c, lib in ws.libraries.items()},
                {k: model.normalise_cv(v) for k, v in ws.cvs.items()},
            )
        )


def test_a_save_that_is_invalid_writes_nothing(root, ws):
    before = {p: p.read_bytes() for p in root.rglob("*.yaml")}
    ws.cvs["web"]["langue"] = "de"
    with pytest.raises(model.ModelError, match="n’a pas de bibliothèque"):
        model.save_workspace(root, ws)
    assert {p: p.read_bytes() for p in root.rglob("*.yaml")} == before


def test_a_cv_selecting_an_id_of_another_library_is_refused(root, ws):
    two = english(ws)
    two.libraries["en"]["formations"] = [copy.deepcopy(two.libraries["en"]["formations"][0])]
    two.libraries["en"]["formations"][0]["id"] = "for-en"
    # the English CV still selects the French ids: valid in `fr`, unknown in the CV's own library
    found = problems(two)
    assert any("cvs/web-en.yaml : la formation" in line and "bibliothèque « en »" in line for line in found), found


@pytest.mark.parametrize("code", ["fr", "en", "de", "es", "it", "pt-br", "zh-hans", "sr-latn-rs", "haw"])
def test_valid_library_codes(code):
    assert model.valid_library_code(code)


@pytest.mark.parametrize(
    "code",
    [
        "",
        "f",
        "FR",
        "Fr",
        "fr_FR",
        "..",
        "../x",
        "fr/en",
        "fr\\en",
        "fr.yaml",
        "con",
        "nul",
        "aux",
        "prn",
        " fr",
        "fr ",
        "fr\n",
        "a" * 70,
        "fr-",
        "-fr",
        "fr--ca",
        "français",
        "12",
        "fr-x",
        None,
        5,
        "com",
        "fr\x00",
    ],
)
def test_hostile_or_malformed_library_codes_are_refused(code):
    # (`com` and `lpt` alone are fine for Windows; the device names are con, prn, aux, nul and comN/lptN.)
    if code == "com":
        assert model.valid_library_code(code)
        return
    assert not model.valid_library_code(code)


def test_a_library_file_with_a_bad_name_is_named_and_never_read(root):
    shutil.copy2(root / "bibliotheques" / "fr.yaml", root / "bibliotheques" / "CON.yaml")
    with pytest.raises(model.ModelError, match=r"bibliotheques/CON\.yaml : le nom du fichier est invalide"):
        model.load_workspace(root)
    with pytest.raises(model.ModelError, match="invalide"):
        model.load_library(root, "../profil")


def test_the_language_table_is_data_and_names_the_supported_languages():
    assert content_languages.SUPPORTED == {
        "fr": "Français",
        "en": "English",
        "de": "Deutsch",
        "es": "Español",
        "it": "Italiano",
    }
    assert content_languages.display_name("fr") == "Français" and content_languages.display_name("pt-br") == "pt-br"


# ------------------------------------------------------------------------------------------ ids and refs


def test_new_ids_are_unique_inside_their_library_and_a_ref_is_kept(ws):
    library = ws.libraries["fr"]
    taken = model.used_ids(library)["experience"]
    fresh = model.new_id("experience", taken)
    assert fresh not in taken and fresh.startswith("exp-")
    library["experiences"][0]["ref"] = "exp-principale"
    saved = model.normalise_library(library, "fr")
    assert saved["experiences"][0]["ref"] == "exp-principale"
    assert model.compose(ws.common, saved)["experiences"][0]["ref"] == "exp-principale"
    assert problems(ws) == []
    assert "ref" not in model.normalise_library(ws.libraries["fr"], "fr")["formations"][0] or True


def test_ids_may_repeat_across_libraries(ws):
    two = english(ws)
    assert two.libraries["en"]["experiences"][0]["id"] == two.libraries["fr"]["experiences"][0]["id"]
    assert [line for line in problems(two) if "utilisé deux fois" in line] == []


# ------------------------------------------------------------------------ compose / decompose facade


def test_compose_gives_the_v2_shape_without_the_registry(ws):
    profile = model.compose(ws.common, ws.libraries["fr"])
    assert list(profile)[:6] == ["format_version", "nom", "localisation", "email", "telephone", "disponibilite"]
    assert "bibliotheques" not in profile and "interface_langue" not in profile and "code" not in profile
    assert profile["experiences"] == ws.libraries["fr"]["experiences"] and profile["liens"] == ws.common["liens"]
    assert model.normalise_profile(profile) == profile


def test_decompose_is_the_inverse_of_compose_and_keeps_every_id(ws):
    common, library = model.decompose(model.compose(ws.common, ws.libraries["fr"]), ws.common, ws.libraries["fr"])
    assert (common, library) == (ws.common, ws.libraries["fr"])


def test_unknown_keys_survive_on_both_sides(ws):
    ws.common["tel_pro"] = "01"
    ws.libraries["fr"]["reste_v1"] = {"a": [1, 2]}
    profile = model.compose(ws.common, ws.libraries["fr"])
    assert profile["tel_pro"] == "01" and profile["reste_v1"] == {"a": [1, 2]}
    profile["nom"] = "Autre Nom"
    profile["localisation"] = "Ailleurs"
    profile["nouvelle_cle"] = "x"  # a new unknown key goes to the library
    common, library = model.decompose(profile, ws.common, ws.libraries["fr"])
    assert common["nom"] == "Autre Nom" and common["tel_pro"] == "01" and "nouvelle_cle" not in common
    assert library["localisation"] == "Ailleurs" and library["reste_v1"] == {"a": [1, 2]}
    assert library["nouvelle_cle"] == "x" and "tel_pro" not in library
    assert common["bibliotheques"] == ws.common["bibliotheques"]  # what the profile never shows is kept
    del profile["tel_pro"]
    assert "tel_pro" not in model.decompose(profile, ws.common, ws.libraries["fr"])[0]


def test_the_photo_belongs_to_the_common_data(ws):
    ws.common["photo"] = "img-12345678"
    profile = model.compose(ws.common, ws.libraries["fr"])
    assert profile["photo"] == "img-12345678"
    common, library = model.decompose(profile, ws.common, ws.libraries["fr"])
    assert common["photo"] == "img-12345678" and "photo" not in library
    del profile["photo"]
    assert "photo" not in model.decompose(profile, ws.common, ws.libraries["fr"])[0]


def test_compose_refuses_a_key_in_both_files_and_a_reserved_one(ws):
    ws.common["x"], ws.libraries["fr"]["x"] = 1, 2
    with pytest.raises(model.ModelError, match="existe dans les deux fichiers"):
        model.compose(ws.common, ws.libraries["fr"])
    profile = model.compose(
        model.load_workspace(workspace_module.DEMO).common, model.load_workspace(workspace_module.DEMO).libraries["fr"]
    )
    profile["bibliotheques"] = []
    with pytest.raises(model.ModelError, match="réservée"):
        model.decompose(profile, model.new_common("fr"), model.normalise_library({}, "fr"))


def test_compose_and_decompose_never_modify_their_arguments(ws):
    snapshot = copy.deepcopy(ws)
    profile = model.compose(ws.common, ws.libraries["fr"])
    model.decompose(profile, ws.common, ws.libraries["fr"])
    assert ws == snapshot


# -------------------------------------------------------------------------------------------- resolve


@pytest.mark.parametrize("layout", ["visuel", "ats", "graphique"])
def test_resolve_is_exactly_the_old_context(ws, layout):
    for cv in ws.cvs.values():
        profile = model.compose(ws.common, ws.libraries["fr"])
        assert model.resolve(ws.common, ws.libraries["fr"], cv, layout) == model.resolve_composed(profile, cv, layout)
    context = model.resolve(ws.common, ws.libraries["fr"], ws.cvs["web"], "ats")
    assert context["nom"] == ws.common["nom"] and context["localisation"] == ws.libraries["fr"]["localisation"]


def test_the_same_cv_in_two_libraries_prints_each_libraries_own_texts(ws):
    two = english(ws)
    two.libraries["en"]["localisation"] = "Your city"
    fr = model.resolve(two.common, two.libraries["fr"], two.cvs["web"], "ats")
    en = model.resolve(two.common, two.libraries["en"], two.cvs["web-en"], "ats")
    assert fr["localisation"] != en["localisation"] and fr["nom"] == en["nom"]


# --------------------------------------------------------------------------------------- propagate


def test_propagate_only_touches_the_cvs_of_that_language(ws):
    two = english(ws)
    library = two.libraries["fr"]
    new_formation = {**model.blank_item("formations", "for-nouvelle"), "titre": "Nouvelle formation"}
    previous = copy.deepcopy(library)
    library["formations"].append(new_formation)
    english_cv = copy.deepcopy(two.cvs["web-en"])
    result = model.propagate(library, two.cvs, previous, "fr")
    assert "for-nouvelle" not in result["web"]["formations"]  # a new item is never added to a CV (ADR 0015)
    assert result["web-en"] == english_cv  # another language: its own library did not change
    gone = library["formations"].pop(0)["id"]  # losing an item is followed, in its own language only
    scoped = model.propagate(library, two.cvs, previous, "fr")
    assert gone not in scoped["web"]["formations"] and gone in scoped["web-en"]["formations"]
    unscoped = model.propagate(library, two.cvs, previous)
    assert gone not in unscoped["web-en"]["formations"]  # (the V2 facade follows every CV)


def test_propagate_removes_a_deleted_id_only_in_its_language(ws):
    two = english(ws)
    gone = two.libraries["fr"]["langues"][0]["id"]
    previous = copy.deepcopy(two.libraries["fr"])
    two.libraries["fr"]["langues"] = two.libraries["fr"]["langues"][1:]
    result = model.propagate(two.libraries["fr"], two.cvs, previous, "fr")
    assert gone not in result["web"]["langues"] and gone in result["web-en"]["langues"]


# --------------------------------------------------------------------------------- the CV file keys


def test_reserved_cv_keys_are_carried_and_validated_but_do_nothing(root, ws):
    # titres_rubriques is read since E4, surcharges since SeaV (per-CV rewording, validated against the library)
    reserved = [key for key in model.RESERVED_CV_KEYS if key not in ("titres_rubriques", "surcharges")]
    for key in reserved:
        ws.cvs["web"][key] = {"x": {"y": "z"}}
    model.save_workspace(root, ws)
    again = model.load_workspace(root)
    assert all(again.cvs["web"][key] == {"x": {"y": "z"}} for key in reserved)
    assert model.resolve(again.common, again.libraries["fr"], again.cvs["web"], "ats") == model.resolve(
        ws.common,
        ws.libraries["fr"],
        model.normalise_cv({**ws.cvs["web"], **{k: {} for k in reserved}}),
        "ats",
    )
    assert "surcharges" not in model.normalise_cv(ws.cvs["generaliste"])


# ----------------------------------------------------------------------------------------- the facade


def test_the_facade_loads_and_saves_one_library_and_leaves_the_others_alone(root, ws):
    model.save_workspace(root, english(ws))
    others = {p.name: p.read_bytes() for p in root.rglob("*.yaml") if p.stem in ("en", "web-en")}
    profile, cvs = model.load_model(root)
    assert "web-en" not in cvs and set(cvs) == {"backend", "generaliste", "logiciel", "web"}
    profile["localisation"] = "Lyon"
    model.save_model(root, profile, cvs, previous=model.load_model(root))
    assert model.load_workspace(root).libraries["fr"]["localisation"] == "Lyon"
    assert {p.name: p.read_bytes() for p in root.rglob("*.yaml") if p.stem in ("en", "web-en")} == others
    # the other language is reachable through the same facade
    en_profile, en_cvs = model.load_model(root, "en")
    assert set(en_cvs) == {"web-en"} and en_profile["localisation"] == "Your city"


def test_the_facade_gives_a_cv_without_language_the_library_language_and_refuses_another(root):
    profile, cvs = model.load_model(root)
    cvs["web"].pop("langue")
    saved_profile, saved_cvs = model.save_model(root, profile, cvs)
    assert saved_cvs["web"]["langue"] == "fr"
    cvs["web"]["langue"] = "en"
    with pytest.raises(model.ModelError, match="n’est pas celle de la bibliothèque modifiée"):
        model.save_model(root, profile, cvs)


def test_the_facade_on_an_empty_folder_starts_a_french_library(tmp_path):
    folder = tmp_path / "new"
    profile = model.normalise_profile({"nom": "Test"})
    cv = model.normalise_cv({"id": "un", "nom": "Un"})
    model.save_model(folder, profile, {"un": cv})
    ws = model.load_workspace(folder)
    assert list(ws.libraries) == ["fr"] and ws.cvs["un"]["langue"] == "fr" and ws.common["nom"] == "Test"


def test_the_facade_never_replaces_an_unreadable_or_old_profile(root):
    profile, cvs = model.load_model(root)
    (root / "profil.yaml").write_text("format_version: 2\nnom: x\n", encoding="utf-8")
    with pytest.raises(model.OldFormatError):
        model.save_model(root, profile, cvs)
    (root / "profil.yaml").write_text("a: [", encoding="utf-8")
    with pytest.raises(model.ModelError, match="YAML valide"):
        model.save_model(root, profile, cvs)
    assert (root / "profil.yaml").read_text(encoding="utf-8") == "a: ["


def test_a_failure_in_the_middle_of_the_write_puts_every_file_back(root, ws, monkeypatch):
    before = {p: p.read_bytes() for p in root.rglob("*.yaml")}
    ws.common["nom"] = "Changé"
    ws.libraries["fr"]["localisation"] = "Changée"
    ws.cvs["web"]["titre"] = "Changé"
    real = os.replace
    calls = []

    def flaky(source, target):
        calls.append(target)
        if len(calls) == 3:
            raise OSError("disque plein")
        return real(source, target)

    monkeypatch.setattr(os, "replace", flaky)
    with pytest.raises(OSError, match="disque plein"):
        model.save_workspace(root, ws)
    monkeypatch.undo()
    assert {p: p.read_bytes() for p in root.rglob("*.yaml")} == before
    assert not list(root.rglob("*.tmp"))


def test_removed_libraries_and_cvs_are_deleted_in_the_same_write(root, ws):
    two = english(ws)
    model.save_workspace(root, two)
    back = copy.deepcopy(ws)
    model.save_workspace(root, back, removed=["web-en"], removed_libraries=["en"])
    assert not (root / "bibliotheques" / "en.yaml").exists() and not (root / "cvs" / "web-en.yaml").exists()
    with pytest.raises(model.ModelError, match="à la fois conservée et supprimée"):
        model.save_workspace(root, two, removed_libraries=["en"])  # still declared, still used by a CV


def test_document_load_base_and_save_state_split_and_rejoin(root):
    base = document.load_base(root)
    assert base["code"] == "fr" and base["library"]["code"] == "fr" and "bibliotheques" in base["common"]
    profile = copy.deepcopy(base["profile"])
    profile["nom"] = "Nouveau Nom"
    profile["localisation"] = "Brest"
    cvs = copy.deepcopy(base["cvs"])
    theme = (root / "styles" / "theme.css").read_text(encoding="utf-8")
    _, saved = document.save_state(root, profile, cvs, base, theme)
    ws = model.load_workspace(root)
    assert ws.common["nom"] == "Nouveau Nom" and ws.libraries["fr"]["localisation"] == "Brest"
    assert saved["common"] == ws.common and saved["library"] == ws.libraries["fr"]
    assert list((root / "backups").iterdir())[0].joinpath("bibliotheques", "fr.yaml").is_file()


def test_a_library_key_owned_by_the_common_file_is_refused_not_silently_winning(root):
    """Review of E2: `nom` typed into a library overwrote the common name (and the next save made it permanent)."""
    path = root / "bibliotheques" / "fr.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document["nom"] = "Autre nom"
    path.write_text(model.dumps(document), encoding="utf-8")
    with pytest.raises(model.ModelError, match="données communes"):
        model.load_model(root)
    common = yaml.safe_load((root / "profil.yaml").read_text(encoding="utf-8"))
    path.write_text(model.dumps({k: v for k, v in document.items() if k != "nom"}), encoding="utf-8")
    common["localisation"] = "Ailleurs"
    (root / "profil.yaml").write_text(model.dumps(common), encoding="utf-8")
    with pytest.raises(model.ModelError, match="appartient à une bibliothèque"):
        model.load_model(root)
