"""Quality checks (E6): every check has a case that raises it and a case that does not (pure, no Qt, no network)."""

from __future__ import annotations

import copy
import socket

import pytest

from seav import checks, model, typography

# ------------------------------------------------------------------------------------------------ fixtures


def clean() -> tuple[dict, dict]:
    """A small, complete profile and CV: nothing to say about it."""
    profile = model.normalise_profile(
        {
            "nom": "Ada Martin",
            "localisation": "Lyon",
            "email": "ada.martin@mail.fr",
            "telephone": "06 12 34 56 78",
            "github": "https://github.com/adamartin",
            "liens": [{"id": "lie-1", "label": "Portfolio", "url": "https://ada-martin.fr/portfolio"}],
            "experiences": [
                {
                    "id": "exp-1",
                    "poste": "Développeuse",
                    "entreprise": "Atelier Nova",
                    "periode": "2023 - 2024",
                    "missions": {
                        "mis-1": "Ajout de tests automatiques sur le moteur de calcul.",
                        "mis-2": "Migration de la base vers PostgreSQL.",
                    },
                }
            ],
            "formations": [
                {
                    "id": "for-1",
                    "titre": "Master informatique",
                    "organisme": "Université de Lyon",
                    "periode": "2021 - 2023",
                }
            ],
            "langues": [{"id": "lan-1", "nom": "Français", "niveau": "langue maternelle"}],
            "competences": {
                "com-1": {
                    "titre": "Langages",
                    "elements": [{"id": "ele-1", "texte": "Python"}, {"id": "ele-2", "texte": "SQL"}],
                }
            },
            "projets": {
                "pro-1": {
                    "nom": "Météo locale",
                    "description": "Application qui affiche la météo de la semaine.",
                    "url": "https://github.com/adamartin/meteo",
                }
            },
        }
    )
    cv = model.normalise_cv(
        {
            "id": "dev",
            "nom": "Développeuse",
            "titre": "Développeuse Python",
            "accroche": "Développeuse Python de deux ans d’expérience, je cherche un poste où apprendre et livrer des outils utiles.",
            "experiences": [{"id": "exp-1", "missions": ["mis-1", "mis-2"]}],
            "competences": ["com-1"],
            "projets": ["pro-1"],
            "formations": ["for-1"],
            "langues": ["lan-1"],
        }
    )
    return profile, cv


def run(profile=None, cv=None, **kwargs):
    base_profile, base_cv = clean()
    return checks.check_cv(profile or base_profile, cv or base_cv, **kwargs)


def ids(findings) -> list[str]:
    return [f.id for f in findings]


def one(findings, prefix: str) -> checks.Finding:
    found = [f for f in findings if f.id.startswith(prefix)]
    assert len(found) == 1, (prefix, ids(findings))
    return found[0]


def absent(findings, prefix: str) -> None:
    assert not [f for f in findings if f.id.startswith(prefix)], (prefix, ids(findings))


def with_profile(change) -> tuple[dict, dict]:
    profile, cv = clean()
    change(profile)
    return model.normalise_profile(profile), cv


def with_cv(change) -> tuple[dict, dict]:
    profile, cv = clean()
    change(cv)
    return profile, model.normalise_cv(cv)


def ats_box(section: str, kind: str, title: str, top: float, bottom: float, column: str = "") -> checks.Box:
    return checks.Box(section, kind, title, column, top, bottom, 0.0, 100.0, False)


# ------------------------------------------------------------------------------------------------ the baseline


def test_a_clean_cv_has_nothing_to_report():
    assert run() == []
    assert checks.summary_text(checks.counts([])) == "Aucun problème repéré"


def test_every_finding_is_complete_french_text_without_raw_ids():
    profile, cv = clean()
    profile["email"] = ""
    profile["experiences"][0]["periode"] = ""
    findings = checks.check_cv(profile, cv)
    assert findings
    for finding in findings:
        assert finding.severity in checks.SEVERITIES
        assert finding.format in checks.FORMAT_ORDER
        assert finding.title and finding.explanation and finding.how_to_fix
        for text in (finding.title, finding.explanation, finding.how_to_fix):
            assert "None" not in text and "{" not in text and "exp-1" not in text


def test_findings_are_sorted_by_severity_then_format():
    profile, cv = clean()
    profile["telephone"] = ""
    cv["titre"] = ""
    findings = checks.check_cv(profile, cv, final=True)
    rank = [checks.SEVERITIES.index(f.severity) for f in findings]
    assert rank == sorted(rank)
    assert findings[0].severity == checks.BLOQUANT
    assert findings[-1].severity == checks.CONSEIL


def test_check_never_changes_the_documents_nor_any_text_size():
    profile, cv = clean()
    cv["apparence"] = {"echelle": {"graphique": 0.8, "ats": 0.8}}
    cv = model.normalise_cv(cv)
    before = copy.deepcopy((profile, cv))
    theme = ":root{--ink:#102b48;} /* text-scale: 1.1 */"
    scales = (checks.effective_text_size(cv, "graphique", theme), checks.effective_text_size(cv, "ats", theme))
    findings = checks.check_cv(profile, cv, theme=theme)
    assert (profile, cv) == before
    assert scales == (checks.effective_text_size(cv, "graphique", theme), checks.effective_text_size(cv, "ats", theme))
    assert "texte-petit" in "".join(ids(findings))  # it is said, never done


def test_checks_do_not_use_the_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("accès réseau")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    profile, cv = clean()
    profile["liens"][0]["url"] = "https://exemple-inexistant.invalid/x"
    assert isinstance(checks.check_cv(profile, cv, html={"ats": checks.ats_html(profile, cv)}), list)


def test_a_dangling_reference_is_one_blocking_finding():
    profile, cv = clean()
    cv["competences"] = ["com-inconnu"]
    [finding] = checks.check_cv(profile, cv)
    assert finding.id == "modele-invalide" and finding.severity == checks.BLOQUANT


# ------------------------------------------------------------------------------------------------ (c) incomplete


@pytest.mark.parametrize(
    ("key", "gone"),
    [("email", "e-mail"), ("telephone", "téléphone")],
)
def test_empty_contact_is_to_check_and_blocks_a_final_export(key, gone):
    profile, cv = with_profile(lambda p: p.update({key: ""}))
    finding = one(checks.check_cv(profile, cv), f"{key}-vide")
    assert finding.severity == checks.A_VERIFIER and gone in finding.title
    assert finding.target == checks.Target(checks.SPACE_PROFILE, section="identite", field=key)
    assert one(checks.check_cv(profile, cv, final=True), f"{key}-vide").severity == checks.BLOQUANT


def test_filled_contacts_raise_nothing():
    findings = run(final=True)
    absent(findings, "email")
    absent(findings, "telephone")


def test_a_badly_written_email_or_phone_is_named():
    profile, cv = with_profile(lambda p: p.update({"email": "ada.martin@mail", "telephone": "12"}))
    findings = checks.check_cv(profile, cv)
    assert one(findings, "email-invalide").severity == checks.A_VERIFIER
    assert one(findings, "telephone-invalide").severity == checks.A_VERIFIER


def test_a_missing_name_and_title_are_reported():
    profile, cv = clean()
    profile["nom"] = ""
    cv["titre"] = ""
    findings = checks.check_cv(profile, cv)
    assert one(findings, "nom-vide").severity == checks.A_VERIFIER
    assert one(findings, "titre-vide").severity == checks.CONSEIL
    assert one(findings, "titre-vide").target == checks.Target(checks.SPACE_CVS, cv="dev", section="titre")


def test_starter_placeholders_in_the_identity_are_detected_once():
    profile, cv = with_profile(
        lambda p: p.update({"nom": "Prénom NOM", "localisation": "Votre ville", "email": "prenom.nom@example.com"})
    )
    finding = one(checks.check_cv(profile, cv), "exemple:identite")
    assert finding.severity == checks.A_VERIFIER
    assert "le nom" in finding.explanation and "la ville" in finding.explanation
    assert "l’adresse e-mail" in finding.explanation


@pytest.mark.parametrize("text", ["Votre ville", "À confirmer", "à compléter", "Lorem ipsum dolor", "TODO", "XXXX"])
def test_placeholder_text_in_an_experience_is_detected(text):
    profile, cv = with_profile(lambda p: p["experiences"][0]["missions"].update({"mis-1": f"Mission : {text}"}))
    finding = one(checks.check_cv(profile, cv), "exemple:experiences")
    assert "expérience" in finding.title
    assert finding.target == checks.Target(checks.SPACE_PROFILE, section="experiences", element="exp-1")


def test_an_item_identical_to_the_starter_example_is_a_leftover():
    example, _ = clean()
    profile, cv = clean()
    findings = checks.check_cv(profile, cv, example=example)
    assert "exemple:experiences" in ids(findings)  # the very same text as the example profile
    assert "exemple:experiences" not in ids(checks.check_cv(profile, cv))


def test_placeholder_in_the_title_or_hook_of_the_cv():
    profile, cv = with_cv(lambda c: c.update({"accroche": "Je vis à Votre ville et je cherche un poste intéressant."}))
    finding = one(checks.check_cv(profile, cv), "exemple:cv")
    assert finding.target == checks.Target(checks.SPACE_CVS, cv="dev", section="accroche")
    assert finding.title.startswith("L’accroche du CV contient") and "« Accroche »" in finding.how_to_fix


def test_empty_sections_are_named_per_format():
    profile, cv = with_cv(lambda c: c["formats"]["graphique"]["rubriques"].append("certifications"))
    finding = one(checks.check_cv(profile, cv), "rubrique-vide:certifications")
    assert finding.format == checks.GRAPHIQUE and "Certifications" in finding.title
    assert finding.target == checks.Target(checks.SPACE_CVS, cv="dev", section="certifications")
    absent(run(), "rubrique-vide")


def test_a_section_empty_in_both_formats_is_one_finding_for_both():
    def both(cv):
        for fmt in ("graphique", "ats"):
            cv["formats"][fmt]["rubriques"].append("certifications")

    profile, cv = with_cv(both)
    finding = one(checks.check_cv(profile, cv), "rubrique-vide:certifications")
    assert finding.format == checks.TOUS


def test_empty_hook_zero_skills_and_nothing_to_prove():
    profile, cv = clean()
    cv["accroche"] = ""
    cv["competences"] = []
    cv["experiences"] = []
    cv["projets"] = []
    findings = checks.check_cv(profile, cv)
    assert one(findings, "accroche-vide").format == checks.TOUS
    assert one(findings, "aucune-competence").format == checks.TOUS
    assert one(findings, "ni-experience-ni-projet").severity == checks.A_VERIFIER
    absent(run(), "accroche-vide")
    absent(run(), "aucune-competence")
    absent(run(), "ni-experience-ni-projet")


def test_no_skills_section_at_all_points_to_the_list_of_sections():
    def drop(cv):
        for fmt in ("graphique", "ats"):
            cv["formats"][fmt]["rubriques"].remove("competences")

    profile, cv = with_cv(drop)
    findings = checks.check_cv(profile, cv)
    finding = one(findings, "aucune-competence")
    assert finding.format == checks.GRAPHIQUE  # in the ATS format the "expected sections" remark says it
    assert finding.target == checks.Target(checks.SPACE_CVS, cv="dev", section="rubriques")
    assert "Compétences" in one(findings, "ats-rubriques-attendues").title


@pytest.mark.parametrize(("field", "what"), [("poste", "poste"), ("entreprise", "entreprise"), ("periode", "dates")])
def test_incomplete_experience_names_what_is_missing(field, what):
    profile, cv = with_profile(lambda p: p["experiences"][0].update({field: ""}))
    finding = one(checks.check_cv(profile, cv), "experience-incomplete:exp-1")
    assert what in finding.explanation and finding.format == checks.TOUS
    absent(run(), "experience-incomplete")


def test_education_without_title_and_project_without_description():
    def change(profile):
        profile["formations"][0]["titre"] = ""
        profile["projets"]["pro-1"]["description"] = ""

    profile, cv = with_profile(change)
    findings = checks.check_cv(profile, cv)
    assert one(findings, "formation-sans-titre:for-1").severity == checks.A_VERIFIER
    assert one(findings, "projet-sans-description:pro-1").severity == checks.CONSEIL
    absent(run(), "formation-sans-titre")
    absent(run(), "projet-sans-description")


def test_a_project_without_a_name_is_to_check():
    profile, cv = with_profile(lambda p: p["projets"]["pro-1"].update({"nom": ""}))
    assert one(checks.check_cv(profile, cv), "projet-sans-nom").severity == checks.A_VERIFIER


def test_hidden_items_are_not_checked():
    profile, cv = clean()
    profile["projets"]["pro-1"]["description"] = ""
    profile["projets"]["pro-1"]["masquer_ats"] = True
    profile["projets"]["pro-1"]["masquer_graphique"] = True
    findings = checks.check_cv(model.normalise_profile(profile), cv)
    absent(findings, "projet-sans-description")


def test_ats_missing_expected_sections():
    def drop(cv):
        cv["formats"]["ats"]["rubriques"].remove("formation")

    profile, cv = with_cv(drop)
    finding = one(checks.check_cv(profile, cv), "ats-rubriques-attendues")
    assert finding.format == checks.ATS and "Formation" in finding.title and finding.severity == checks.CONSEIL
    absent(run(), "ats-rubriques-attendues")


# ------------------------------------------------------------------------------------------------ (d) links


def test_an_invalid_link_is_named_with_its_target_and_the_fix():
    profile, cv = with_profile(lambda p: p["liens"][0].update({"url": "https//ada-martin.fr"}))
    finding = one(checks.check_cv(profile, cv), "lien-")
    assert finding.severity == checks.A_VERIFIER and "Portfolio" in finding.title
    assert finding.target == checks.Target(checks.SPACE_PROFILE, section="liens", element="lie-1")
    assert finding.how_to_fix


def test_a_link_hidden_in_one_format_is_only_judged_where_it_shows():
    def change(profile):
        profile["liens"][0].update({"url": "ada martin.fr", "masquer_ats": True})

    profile, cv = with_profile(change)
    finding = one(checks.check_cv(profile, cv), "lien-")
    assert finding.format == checks.GRAPHIQUE
    profile["liens"][0]["masquer_graphique"] = True
    assert not [f for f in checks.check_cv(profile, cv) if f.id.startswith("lien-")]


def test_invalid_links_of_a_project_and_of_github():
    def change(profile):
        profile["github"] = "javascript:alert(1)"
        profile["projets"]["pro-1"]["url"] = "http://localhost:3000"

    profile, cv = with_profile(change)
    findings = checks.check_cv(profile, cv)
    assert any(f.target == checks.Target(checks.SPACE_PROFILE, section="liens", field="github") for f in findings)
    assert any(f.target == checks.Target(checks.SPACE_PROFILE, section="projets", element="pro-1") for f in findings)


def test_a_link_without_text_and_a_link_text_that_is_the_address():
    profile, cv = with_profile(lambda p: p["liens"][0].update({"label": ""}))
    assert one(checks.check_cv(profile, cv), "lien-sans-texte").severity == checks.A_VERIFIER
    profile, cv = with_profile(lambda p: p["liens"][0].update({"label": "https://ada-martin.fr/portfolio"}))
    assert one(checks.check_cv(profile, cv), "lien-texte-adresse").severity == checks.CONSEIL
    absent(run(), "lien-sans-texte")
    absent(run(), "lien-texte-adresse")


def test_the_same_link_twice_is_a_remark():
    profile, cv = with_profile(lambda p: p["projets"]["pro-1"].update({"url": "https://ada-martin.fr/portfolio/"}))
    finding = one(checks.check_cv(profile, cv), "lien-doublon")
    assert finding.severity == checks.CONSEIL and finding.format == checks.TOUS


# ------------------------------------------------------------------------------------------------ (e) readability


def look(**block):
    return lambda cv: cv.update({"apparence": block})


def test_text_size_is_calibrated_on_what_is_printed_not_on_a_flat_number():
    # the base sheets print 7.35 pt (graphic) and 8.8 pt (ATS) at 100 %: the default look must not be nagged
    absent(run(), "texte-petit")
    profile, cv = with_cv(look(echelle={"graphique": 0.95, "ats": 0.95}))
    findings = checks.check_cv(profile, cv)
    assert one(findings, "texte-petit:graphique").severity == checks.CONSEIL
    assert one(findings, "texte-petit:ats").severity == checks.CONSEIL
    profile, cv = with_cv(look(echelle={"graphique": 0.75, "ats": 0.75}))
    findings = checks.check_cv(profile, cv)
    assert one(findings, "texte-petit:graphique").severity == checks.A_VERIFIER
    assert one(findings, "texte-petit:ats").severity == checks.A_VERIFIER
    assert one(findings, "texte-petit:ats").target == checks.Target(checks.SPACE_LOOK, cv="dev", field="texte")


def test_the_text_size_of_the_theme_counts_too():
    _, cv = clean()
    base = typography.base_pt("graphique")
    assert checks.effective_text_size(cv, "graphique", ":root { --text-scale-visuel: 1.1; }") == pytest.approx(
        base * 1.1, abs=0.01
    )
    own = model.normalise_cv({**cv, "apparence": {"echelle": {"graphique": 1.2}}})
    assert checks.effective_text_size(own, "graphique") == pytest.approx(base * 1.2, abs=0.01)


def test_hook_length_long_short_and_ok():
    profile, cv = with_cv(lambda c: c.update({"accroche": "Une phrase pleine de sens. " * 60}))
    assert one(checks.check_cv(profile, cv), "accroche-longue:graphique").severity == checks.CONSEIL
    profile, cv = with_cv(lambda c: c.update({"accroche": "Développeuse Python."}))
    assert one(checks.check_cv(profile, cv), "accroche-courte").severity == checks.CONSEIL
    absent(run(), "accroche-longue")
    absent(run(), "accroche-courte")


def test_a_very_long_word_is_to_check_in_the_hook_and_in_an_item():
    word = "a" * 60
    profile, cv = with_cv(lambda c: c.update({"accroche": f"Voici un mot qui casse la page : {word} et la suite."}))
    assert one(checks.check_cv(profile, cv), "mot-trop-long:accroche").severity == checks.A_VERIFIER
    profile, cv = with_profile(lambda p: p["projets"]["pro-1"].update({"description": f"Un outil nommé {word}"}))
    finding = one(checks.check_cv(profile, cv), "mot-trop-long:projets")
    assert "Météo locale" in finding.title
    absent(run(), "mot-trop-long")


def test_an_address_is_not_a_long_word():
    profile, cv = with_profile(
        lambda p: p["projets"]["pro-1"].update({"description": "Code sur https://github.com/" + "x" * 50})
    )
    absent(checks.check_cv(profile, cv), "mot-trop-long")


def test_many_chips_are_a_remark_then_to_check():
    def chips(count):
        def change(profile):
            profile["competences"]["com-1"]["elements"] = [
                {"id": f"ele-{n}", "texte": f"Compétence {n}"} for n in range(count)
            ]

        return with_profile(change)

    assert "trop-de-competences" not in ids(checks.check_cv(*chips(20)))
    assert one(checks.check_cv(*chips(40)), "trop-de-competences").severity == checks.CONSEIL
    assert one(checks.check_cv(*chips(60)), "trop-de-competences").severity == checks.A_VERIFIER


def test_narrow_margins_are_a_remark():
    profile, cv = with_cv(look(marges={"graphique": "etroites"}))
    finding = one(checks.check_cv(profile, cv), "marges-etroites:graphique")
    assert finding.severity == checks.CONSEIL
    absent(run(), "marges-etroites")


def test_photo_banner_and_contrast():
    profile, cv = with_cv(look(photo={"afficher": True}))
    finding = one(checks.check_cv(profile, cv), "photo-absente")
    assert finding.format == checks.GRAPHIQUE
    profile["photo"] = "img-1"
    absent(checks.check_cv(profile, cv), "photo-absente")
    profile, cv = with_cv(look(banniere={"type": "image", "image": "img-2", "moyenne": "#808080"}))
    assert one(checks.check_cv(profile, cv), "banniere-image").severity == checks.CONSEIL
    absent(run(), "banniere-image")
    profile, cv = with_cv(look(couleurs={"ink": "#cccccc"}))
    findings = checks.check_cv(profile, cv)
    assert any(f.id.startswith("contraste-") and f.severity == checks.A_VERIFIER for f in findings)
    assert all(f.format == checks.GRAPHIQUE for f in findings if f.id.startswith("contraste-"))
    absent(run(), "contraste")


# ------------------------------------------------------------------------------------------------ (a/b) layout


def test_page_story_names_the_section_that_continues_on_page_two():
    measure = checks.Measurement(
        checks.ATS,
        pages=2,
        page_height=283.0,
        boxes=(
            ats_box("experiences", "section", "Expériences professionnelles", 40, 150),
            ats_box("projets", "section", "Projets", 150, 330),
            ats_box("projets", "entry", "Météo locale", 280, 300),
            ats_box("formation", "section", "Formation", 335, 360),
        ),
    )
    story = " ".join(checks.page_break_story(measure, 1))
    assert "La rubrique « Projets » continue sur la page 2." in story
    assert "Formation" in story
    assert "Expériences" not in story


def test_page_break_story_names_an_entry_straddling_the_break():
    measure = checks.Measurement(
        checks.ATS,
        pages=2,
        page_height=100.0,
        boxes=(ats_box("projets", "entry", "Météo locale", 90, 120),),
    )
    assert checks.page_break_story(measure, 1) == ["Le projet « Météo locale » est à cheval sur le saut de page."]


def test_overflow_finding_blocks_and_names_the_culprit_with_a_jump_target():
    _, cv = clean()
    measure = checks.Measurement(
        checks.ATS,
        pages=2,
        page_height=283.0,
        boxes=(ats_box("projets", "section", "Projets", 150, 330),),
    )
    findings = checks._measure_findings(cv, checks.ATS, measure, {})
    [finding] = findings
    assert finding.severity == checks.BLOQUANT and finding.format == checks.ATS
    assert "dépasse 1 page" in finding.title and "il en fait 2" in finding.title
    assert "La rubrique « Projets » continue sur la page 2." in finding.explanation
    assert finding.target == checks.Target(checks.SPACE_CVS, cv="dev", section="projets")
    assert "jamais réduit tout seul" in finding.how_to_fix
    allowed = checks._measure_findings({**cv, "max_pages": 2}, checks.ATS, measure, {})
    assert allowed == []  # two pages are allowed: nothing to say


def test_clipped_column_names_the_column_and_the_entry():
    measure = checks.Measurement(
        checks.GRAPHIQUE,
        verdict="clipped",
        boxes=(
            ats_box("projets", "section", "Projets", 40, 270, "aside"),
            ats_box("projets", "entry", "Météo locale", 250, 290, "aside"),
            ats_box("langues", "section", "Langues", 300, 320, "aside"),
            ats_box("experiences", "section", "Expériences", 40, 200, "main"),
        ),
        column_top=40.0,
        column_bottom=278.0,
        column_content=320.0,
    )
    [finding] = checks._measure_findings(clean()[1], checks.GRAPHIQUE, measure, {})
    assert finding.severity == checks.BLOQUANT and finding.id.startswith("colonne-coupee")
    assert "En bas de la colonne de droite, la page coupe le projet « Météo locale »." in finding.explanation
    assert "La rubrique « Langues » n’apparaît plus du tout." in finding.explanation
    assert finding.target and finding.target.space == checks.SPACE_CVS


def test_header_cut_and_wide_header_are_named():
    parts = (checks.HeaderPart("nom", False, False), checks.HeaderPart("contacts", True, False))
    measure = checks.Measurement(checks.GRAPHIQUE, verdict="header", header=parts)
    [finding] = checks._measure_findings(clean()[1], checks.GRAPHIQUE, measure, {})
    assert "Dans l’en-tête, la bande de l’en-tête coupe vos coordonnées." in finding.explanation
    assert finding.severity == checks.BLOQUANT
    wide = checks.Measurement(checks.GRAPHIQUE, header=(checks.HeaderPart("liens", False, True),))
    [finding] = checks._measure_findings(clean()[1], checks.GRAPHIQUE, wide, {})
    assert finding.severity == checks.A_VERIFIER and "vos liens" in finding.explanation


def test_horizontal_overflow_names_the_wide_entry():
    box = checks.Box("projets", "entry", "Météo locale", "main", 10, 20, 0, 150, True)
    measure = checks.Measurement(checks.GRAPHIQUE, verdict="overflow", boxes=(box,))
    [finding] = checks._measure_findings(clean()[1], checks.GRAPHIQUE, measure, {})
    assert "le projet « Météo locale »" in finding.explanation and finding.severity == checks.BLOQUANT


def test_a_nearly_full_page_is_a_remark_and_a_roomy_one_is_not():
    def graphic(content):
        return checks.Measurement(
            checks.GRAPHIQUE, column_top=40.0, column_bottom=278.0, column_content=content, pages=1
        )

    cv = clean()[1]
    [dense] = checks._measure_findings(cv, checks.GRAPHIQUE, graphic(275.0), {})
    assert dense.severity == checks.CONSEIL and "99 %" in dense.explanation
    assert checks._measure_findings(cv, checks.GRAPHIQUE, graphic(200.0), {}) == []
    ats = checks.Measurement(checks.ATS, pages=1, page_height=283.0, content_bottom=282.0)
    assert checks._measure_findings(cv, checks.ATS, ats, {})[0].severity == checks.CONSEIL


def test_measured_findings_join_check_cv_and_stay_off_without_measures():
    measure = checks.Measurement(
        checks.ATS, pages=2, page_height=283.0, boxes=(ats_box("projets", "section", "Projets", 150, 330),)
    )
    findings = run(measurements={checks.ATS: measure})
    assert one(findings, "depasse-pages").severity == checks.BLOQUANT
    absent(run(), "depasse-pages")


def test_parse_measurement_converts_pixels_and_rejects_garbage():
    px = 96 / 25.4
    raw = {
        "layout": "graphique",
        "items": [
            {
                "section": "projets",
                "kind": "entry",
                "title": "Météo",
                "column": "aside",
                "top": 10 * px,
                "bottom": 20 * px,
            }
        ],
        "header": [{"part": "nom", "cut": True, "wide": False}],
        "columns": {"top": 40 * px, "bottom": 278 * px, "content": 100 * px},
        "contentBottom": 0,
    }
    measure = checks.parse_measurement(raw, verdict="clipped", margins=(0, 0, 0, 0), pages=1)
    assert measure and measure.boxes[0].top == pytest.approx(10.0, abs=0.05)
    assert measure.column_bottom == pytest.approx(278.0, abs=0.05) and measure.header[0].cut
    assert checks.parse_measurement({**raw, "layout": "autre"}) is None
    assert checks.parse_measurement("pas du json") is None
    assert checks.parse_measurement({"layout": "ats", "items": [{"title": "x"}]}) is None
    assert checks.parse_measurement(None) is None


def test_refusal_detail_is_empty_without_a_measure_or_a_culprit():
    assert checks.refusal_detail(None, "clipped") == ""
    assert checks.refusal_detail(checks.Measurement(checks.GRAPHIQUE), "clipped") == ""
    assert checks.refusal_detail(checks.Measurement(checks.GRAPHIQUE), "missing") == ""


# ------------------------------------------------------------------------------------------------ (f) ATS html


def test_the_real_ats_page_passes_its_own_audit():
    profile, cv = clean()
    html = checks.ats_html(profile, cv)
    assert html
    assert [f for f in checks.audit_ats_html(html, profile, cv) if f.severity == checks.BLOQUANT] == []
    assert checks.check_cv(profile, cv, html={"ats": html}) == []


def test_ats_audit_catches_an_image_a_column_a_missing_heading_and_a_hidden_item():
    profile, cv = clean()
    profile["liens"][0]["masquer_ats"] = True
    profile = model.normalise_profile(profile)
    html = checks.ats_html(profile, cv)
    assert html
    assert checks.audit_ats_html(html, profile, cv) == []

    with_image = html.replace("</body>", '<img src="x.png"></body>')
    assert checks.audit_ats_html(with_image, profile, cv)[0].id == "ats-image-ou-colonne"

    leaking = html.replace("</body>", '<a href="https://ada-martin.fr/portfolio">Portfolio</a></body>')
    assert "ats-element-masque" in ids(checks.audit_ats_html(leaking, profile, cv))

    heading = model.SECTION_LABELS["formation"]
    broken = html.replace(heading, "Rien")
    assert "ats-rubrique-absente" in ids(checks.audit_ats_html(broken, profile, cv))


def test_hidden_items_lists_what_the_format_does_not_print():
    profile, cv = clean()
    profile["liens"][0]["masquer_ats"] = True
    profile = model.normalise_profile(profile)
    cv["formats"]["ats"]["projets"] = []
    cv = model.normalise_cv(cv)
    hidden = checks.hidden_items(profile, cv, "ats")
    names = [item.name for item in hidden.items]
    assert "le lien « Portfolio »" in names and "le projet « Météo locale »" in names
    assert checks.hidden_items(profile, cv, "graphique").items != hidden.items
    assert "le lien « Portfolio »" not in [i.name for i in checks.hidden_items(profile, cv, "graphique").items]


def test_a_text_printed_elsewhere_is_not_a_leak():
    profile, cv = clean()
    profile["competences"]["com-1"]["elements"].append({"id": "ele-3", "texte": "Python avancé"})
    cv["pastilles"] = {"com-1": ["ele-1", "ele-2"]}
    hidden = checks.hidden_items(model.normalise_profile(profile), model.normalise_cv(cv), "ats")
    assert [
        item for item in hidden.items if "Python" in " ".join(item.texts) and "Python avancé" not in item.texts
    ] == []
    assert checks.find_leaks(hidden, "Python SQL") == []
    assert checks.find_leaks(hidden, "Python avancé") == ["une compétence de la catégorie « Langages »"]


def test_find_leaks_matches_text_and_addresses_ignoring_case_and_layout():
    hidden = checks.HiddenItems(
        (
            checks.HiddenItem("l’expérience « A »", ("Migration vers PostgreSQL",), ()),
            checks.HiddenItem("le lien « B »", (), ("https://exemple.fr/b",)),
        )
    )
    assert checks.find_leaks(hidden, "migration vers\npost-gresql") == []  # a hyphen is a different text
    assert checks.find_leaks(hidden, "MIGRATION  vers\npostgresql") == ["l’expérience « A »"]
    assert checks.find_leaks(hidden, "rien", ["http://exemple.fr/b/"]) == ["le lien « B »"]
    assert checks.find_leaks(hidden, "rien", ["https://autre.fr"]) == []


def test_html_text_and_links_ignore_styles_and_titles():
    html = '<title>T</title><style>.a{color:red}</style><p>Un <a href="https://a.fr/?x=1&amp;y=2">lien</a></p>'
    text, links = checks.html_text_and_links(html)
    assert "color" not in text and "T" not in text.split() and "lien" in text
    assert links == ["https://a.fr/?x=1&y=2"]


# ------------------------------------------------------------------------------------------------ helpers


def test_counts_and_summary_wording():
    profile, cv = clean()
    profile["telephone"] = ""
    cv["titre"] = ""
    findings = checks.check_cv(profile, cv, final=True)
    found = checks.counts(findings)
    assert found == {"bloquant": 1, "a_verifier": 0, "conseil": 1}
    assert checks.summary_text(found) == "1 bloquant · 1 conseil"
    assert checks.summary_text({"bloquant": 0, "a_verifier": 2, "conseil": 3}) == "2 à vérifier · 3 conseils"


def test_checked_summary_says_when_the_layout_was_not_measured():
    assert "pas encore mesurée" in checks.checked_summary()[-1]
    assert "CV graphique" in checks.checked_summary(["graphique"])[-1]


def test_flatten_is_lenient_about_spaces_case_and_soft_hyphens():
    assert checks.flatten("Post\u00adgre SQL\n") == checks.flatten("postgresql")


def test_theme_colours_are_read_from_the_stylesheet():
    assert checks.theme_colours(":root { --ink: #112233; --navy:#000000 }") == {"ink": "#112233", "navy": "#000000"}


def test_the_starter_workspace_raises_no_false_blocker(workspace):
    profile, cvs = model.load_model(workspace)
    theme = (workspace / "styles" / "theme.css").read_text(encoding="utf-8")
    for cv in cvs.values():
        findings = checks.check_cv(profile, cv, theme=theme, html={"ats": checks.ats_html(profile, cv, theme)})
        assert not [f for f in findings if f.severity == checks.BLOQUANT], (cv["id"], ids(findings))
        assert [f for f in findings if f.id.startswith("exemple")]  # the starter text is flagged as such
