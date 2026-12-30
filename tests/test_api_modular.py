"""The API of the modular CV: sub-lists chosen one by one, a ranked search for a job offer, a whole CV in one call, and
the short form of the answers (`compact`) (offscreen, no window)."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from pypdf import PdfReader

from seav.api import agent

OFFER = (
    "Nous recherchons un développeur backend Python pour concevoir des API REST, "
    "des services de traitement de données et une chaîne CI/CD. Docker apprécié."
)
DATA = {
    "nom": "Camille Test",
    "email": "camille@example.org",
    "experiences": [
        {
            "poste": "Développeuse backend",
            "entreprise": "Atelier Océan",
            "periode": "2022 – 2026",
            "affichage": "missions",
            "missions": [
                "Conception d'API REST en Python pour la facturation.",
                "Mise en place d'une chaîne CI/CD avec Docker.",
                "Animation de l'atelier de cuisine de l'équipe.",
                "Optimisation de requêtes SQL sur un entrepôt de données.",
                "Organisation de la fête annuelle.",
                "Rédaction de la documentation technique.",
                "Revue de code et mentorat.",
            ],
        },
        {
            "poste": "Graphiste",
            "entreprise": "Studio Pixel",
            "periode": "2018 – 2022",
            "affichage": "missions",
            "missions": ["Création d'affiches pour des festivals."],
        },
    ],
    "formations": [{"titre": "Master informatique", "organisme": "Université de Brest", "periode": "2016 – 2018"}],
    "competences": [{"titre": "Langages", "elements": ["Python", "SQL", "Photoshop"]}],
    "projets": [{"nom": "Outil de facturation", "description": "Facturation en ligne.", "stack": "Python"}],
}


def ask(root, op, args=None, **envelope):
    return agent.handle({"api": 1, "op": op, "args": args or {}, **envelope}, root)


def ok(root, op, args=None, **envelope):
    answer = ask(root, op, args, **envelope)
    assert answer["ok"], answer
    return answer["result"]


def fails(root, op, args, code):
    answer = ask(root, op, args)
    assert not answer["ok"] and answer["error"]["code"] == code, answer
    return answer["error"]


def size(root, op, args=None):
    """Characters of an answer, as the connector would send it."""
    return len(json.dumps(ok(root, op, args), ensure_ascii=False))


@pytest.fixture
def library(blank_workspace):
    """A library an assistant filled from an old CV, with a master's acquis and a project's technologies."""
    root = blank_workspace
    ok(root, "import.apply", {"data": DATA, "user_confirmed": True})
    formation = ok(root, "items.list", {"kinds": ["formation"]})["items"][0]["id"]
    project = ok(root, "items.list", {"kinds": ["projet"]})["items"][0]["id"]
    ok(
        root,
        "items.add",
        {
            "entries": [
                *(
                    {"kind": "formation.acquis", "parent": formation, "fields": {"texte": text}}
                    for text in (
                        "Concevoir une architecture logicielle.",
                        "Modéliser des bases de données relationnelles.",
                        "Programmer en Python et en C.",
                        "Gérer un projet en équipe.",
                        "Rédiger un mémoire de recherche.",
                    )
                ),
                *(
                    {"kind": "projet.technologies", "parent": project, "fields": {"texte": text}}
                    for text in ("Python", "FastAPI", "PostgreSQL", "Excel")
                ),
                {
                    "kind": "projet.liens",
                    "parent": project,
                    "fields": {"texte": "Code", "url": "https://example.org/x"},
                },
            ],
            "user_confirmed": True,
        },
    )
    return root, formation, project


def ids(root, kind, parent):
    return [row["id"] for row in ok(root, "items.list", {"kinds": [kind], "parent": parent})["items"]]


# ------------------------------------------------------------------------------------------------ search


def test_a_ranked_search_puts_the_items_that_answer_a_job_offer_first(library):
    root, formation, project = library
    found = ok(root, "search.find", {"query": OFFER, "mode": "ranked"})["matches"]
    best = found[0]
    assert best["kind"] == "experience" and best["score"] == 100 and best["label"].startswith("Développeuse backend")
    assert "Graphiste" not in " ".join(row["label"] for row in found[:2])
    texts = [child["label"] for child in best["children"]]
    assert any("API REST" in text for text in texts) and any("CI/CD" in text for text in texts)
    assert not any("cuisine" in text or "fête" in text for text in texts)  # nothing in the offer says so
    assert all(child["score"] <= 100 for row in found for child in row.get("children", ()))


def test_a_ranked_search_is_paged_and_filtered_by_kind(library):
    root, *_ = library
    first = ok(root, "search.find", {"query": OFFER, "mode": "ranked", "limit": 1})
    assert len(first["matches"]) == 1 and first["total"] > 1 and first["next_offset"] == 1
    second = ok(root, "search.find", {"query": OFFER, "mode": "ranked", "limit": 1, "offset": 1})
    assert second["matches"][0]["id"] != first["matches"][0]["id"]
    only = ok(root, "search.find", {"query": OFFER, "mode": "ranked", "kinds": ["formation"]})["matches"]
    assert all(row["kind"] == "formation" for row in only)
    assert ok(root, "search.find", {"query": "le la de", "mode": "ranked"})["matches"] == []  # only function words


def test_the_plain_search_finds_sub_items_and_says_whose_they_are(library):
    root, formation, _ = library
    found = ok(root, "search.find", {"query": "mémoire de recherche"})["matches"]
    assert [(row["kind"], row["parent"]) for row in found] == [("formation.acquis", formation)]


# ------------------------------------------------------------------------------------------------ details


def test_a_cv_chooses_the_acquis_of_a_formation_one_by_one_and_the_rest_is_never_printed(library):
    root, formation, _ = library
    acquis = ids(root, "formation.acquis", formation)
    ok(root, "document.create", {"name": "Master", "select": "none"})
    ok(root, "document.select", {"cv": "master", "formations": [formation]})
    assert (
        ok(root, "document.preview", {"cv": "master", "parts": ["formations"]})["printed"]["formations"][0]["acquis"]
        == []
    )

    chosen = [acquis[3], acquis[0]]
    ok(root, "document.select", {"cv": "master", "details": {formation: chosen}})
    printed = ok(root, "document.preview", {"cv": "master", "parts": ["formations"]})["printed"]["formations"][0]
    assert printed["acquis"] == ["Gérer un projet en équipe.", "Concevoir une architecture logicielle."]

    view = ok(root, "document.get", {"cv": "master"})["selection"]["graphique"]
    assert [row["id"] for row in view["details"][formation]] == chosen

    ok(root, "document.select", {"cv": "master", "details": {formation: [acquis[2]]}, "mode": "add"})
    ok(root, "document.select", {"cv": "master", "details": {formation: [acquis[0]]}, "mode": "remove"})
    got = ok(root, "document.get", {"cv": "master", "compact": True})["selection"]["both"]["details"][formation]
    assert got == [acquis[3], acquis[2]]

    ok(root, "document.select", {"cv": "master", "details": {formation: "all"}})
    assert (
        len(
            ok(root, "document.preview", {"cv": "master", "parts": ["formations"]})["printed"]["formations"][0][
                "acquis"
            ]
        )
        == 5
    )
    ok(root, "document.select", {"cv": "master", "details": {formation: []}})
    assert "details" not in ok(root, "document.get", {"cv": "master"})["selection"]["graphique"]


def test_the_two_formats_of_a_cv_can_choose_different_details(library):
    root, formation, project = library
    techs = ids(root, "projet.technologies", project)
    ok(root, "document.create", {"name": "Deux formats", "select": "all"})
    ok(root, "document.select", {"cv": "deux-formats", "layout": "graphique", "details": {project: techs}})
    ok(root, "document.select", {"cv": "deux-formats", "layout": "ats", "details": {project: techs[:2]}})
    rows = {
        fmt: ok(root, "document.preview", {"cv": "deux-formats", "layout": fmt, "parts": ["projets"]})["printed"][
            "projets"
        ][0]
        for fmt in ("graphique", "ats")
    }
    assert rows["graphique"]["technologies"] == ["Python", "FastAPI", "PostgreSQL", "Excel"]
    assert rows["ats"]["technologies"] == ["Python", "FastAPI"]


def test_details_refuse_an_item_that_is_not_in_the_parent_or_not_a_parent(library):
    root, formation, project = library
    ok(root, "document.create", {"name": "Refus", "select": "none"})
    other = ids(root, "projet.technologies", project)[0]
    fails(root, "document.select", {"cv": "refus", "details": {formation: [other]}}, "not_found")
    fails(root, "document.select", {"cv": "refus", "details": {other: "all"}}, "not_found")
    fails(root, "document.select", {"cv": "refus", "details": {formation: "tout"}}, "invalid_input")


def test_a_sub_item_can_be_worded_differently_for_one_cv_only(library):
    root, formation, _ = library
    acquis = ids(root, "formation.acquis", formation)
    ok(root, "document.create", {"name": "Reformulé", "select": "none"})
    ok(root, "document.select", {"cv": "reformule", "formations": [formation], "details": {formation: [acquis[0]]}})
    ok(
        root,
        "document.reword",
        {"cv": "reformule", "entries": [{"id": acquis[0], "text": "Architecturer des logiciels."}]},
    )
    printed = ok(root, "document.preview", {"cv": "reformule", "parts": ["formations"]})["printed"]["formations"][0]
    assert printed["acquis"] == ["Architecturer des logiciels."]
    assert ok(root, "items.get", {"ids": [acquis[0]]})["items"][0]["texte"] == "Concevoir une architecture logicielle."


def test_deleting_a_formation_leaves_no_dangling_choice_and_confirming_it_confirms_its_acquis(library):
    root, formation, _ = library
    acquis = ids(root, "formation.acquis", formation)
    ok(root, "document.create", {"name": "Supprime", "select": "none"})
    ok(root, "document.select", {"cv": "supprime", "formations": [formation], "details": {formation: acquis[:2]}})
    asked = ok(root, "items.delete", {"ids": [formation]})
    assert asked["needs_confirmation"] and asked["preview"]["shown_in_cvs"]["supprime"]
    ok(root, "items.delete", {"ids": [formation], "confirm": True})
    assert ok(root, "validate.workspace")["ok"]
    got = ok(root, "document.get", {"cv": "supprime"})["selection"]["graphique"]
    assert got["formations"] == [] and "details" not in got
    assert ok(root, "items.list", {"kinds": ["formation.acquis"]})["total"] == 0


# ------------------------------------------------------------------------------------------------ one call


def test_a_whole_cv_is_made_in_one_call_with_one_backup_and_one_journal_line(library):
    root, formation, project = library
    acquis = ids(root, "formation.acquis", formation)
    experience = ok(root, "items.list", {"kinds": ["experience"]})["items"][0]
    missions = [row["id"] for row in experience["missions"]]
    skill = ok(root, "items.list", {"kinds": ["competence"]})["items"][0]
    chips = {row["texte"]: row["id"] for row in skill["pastilles"]}
    before = ok(root, "export.backups")["total"]
    journal = len(ok(root, "status.journal", {"limit": 200})["changes"])

    done = ok(
        root,
        "document.compose",
        {
            "create": {"name": "Backend Python", "type": "unique", "format": "ats", "select": "none"},
            "settings": {"title": "Développeuse backend Python", "hook": "Des API fiables."},
            "select": {
                "experiences": [{"id": experience["id"], "missions": [missions[0], missions[1], missions[3]]}],
                "formations": [formation],
                "details": {
                    formation: [acquis[0], acquis[1], acquis[2]],
                    project: ids(root, "projet.technologies", project)[:3],
                },
                "competences": [skill["id"]],
                "pastilles": {skill["id"]: [chips["Python"], chips["SQL"]]},
                "projets": [project],
            },
            "reword": {"entries": [{"id": missions[0], "text": "Conception d'API REST Python."}]},
        },
    )
    assert done["changed"] and done["cv"] == "backend-python" and done["selected"]["details"] == 6
    assert ok(root, "export.backups")["total"] == before + 1
    assert len(ok(root, "status.journal", {"limit": 200})["changes"]) == journal + 1
    assert done["check"]["counts"] and "findings" in done["check"]

    printed = ok(root, "document.preview", {"cv": "backend-python"})["printed"]
    assert [m for m in printed["experiences"][0]["missions"]] == [
        "Conception d'API REST Python.",
        "Mise en place d'une chaîne CI/CD avec Docker.",
        "Optimisation de requêtes SQL sur un entrepôt de données.",
    ]
    assert printed["projets"][0]["technologies"] == ["Python", "FastAPI", "PostgreSQL"]
    assert ok(root, "document.get", {"cv": "backend-python"})["type"] == "unique"


def test_a_composition_that_fails_changes_nothing(library):
    root, formation, _ = library
    revision = ok(root, "status.get")["revision"]
    answer = ask(
        root,
        "document.compose",
        {
            "create": {"name": "Raté", "select": "none"},
            "select": {"formations": [formation], "details": {formation: ["sou-introuvable"]}},
        },
    )
    assert not answer["ok"] and answer["error"]["code"] == "not_found"
    assert ok(root, "status.get")["revision"] == revision
    assert "rate" not in {row["id"] for row in ok(root, "document.list")["cvs"]}
    fails(root, "document.compose", {"settings": {"title": "x"}}, "invalid_input")  # neither `cv` nor `create`
    fails(root, "document.compose", {"cv": "x", "create": {"name": "y"}}, "invalid_input")  # both
    fails(root, "document.compose", {"create": {"name": "Faute"}, "select": {"formtions": []}}, "invalid_input")


def test_a_composition_completes_an_existing_cv_and_a_dry_run_writes_nothing(library):
    root, formation, _ = library
    ok(root, "document.create", {"name": "Existant", "select": "none"})
    revision = ok(root, "status.get")["revision"]
    ok(
        root,
        "document.compose",
        {"cv": "existant", "select": {"formations": [formation]}, "check": False},
        dry_run=True,
    )
    assert ok(root, "status.get")["revision"] == revision
    done = ok(root, "document.compose", {"cv": "existant", "select": {"formations": [formation]}, "check": False})
    assert done["changed"] and "check" not in done


def test_what_an_assistant_added_blocks_the_final_pdf_even_when_composed_in_one_call(library):
    root, formation, _ = library
    ok(
        root,
        "items.add",
        {"entries": [{"kind": "formation.acquis", "parent": formation, "fields": {"texte": "À vérifier."}}]},
    )
    new = ok(root, "items.list", {"kinds": ["formation.acquis"], "status": "a_confirmer"})["items"][0]["id"]
    done = ok(
        root,
        "document.compose",
        {
            "create": {"name": "Bloqué", "select": "none"},
            "select": {"formations": [formation], "details": {formation: [new]}},
        },
    )
    assert not done["check"]["ready_for_final"]
    fails(root, "export.pdf", {"cv": "bloque", "final": True}, "invalid_input")


# ------------------------------------------------------------------------------------------------ compact


def test_compact_answers_are_shorter_and_keep_every_id(library):
    root, formation, project = library
    ok(root, "document.create", {"name": "Generaliste", "select": "all"})
    for op, args in (
        ("status.get", {}),
        ("status.schema", {}),
        ("profile.get", {"include_items": True}),
        ("items.list", {"limit": 100}),
        ("document.get", {"cv": "generaliste"}),
        ("validate.cv", {"cv": "generaliste"}),
        ("search.find", {"query": OFFER, "mode": "ranked"}),
    ):
        long, short = size(root, op, args), size(root, op, {**args, "compact": True})
        assert short < long, (op, short, long)

    listed = ok(root, "items.list", {"kinds": ["experience"], "compact": True})
    assert listed["columns"] == ["id", "kind", "label"] and listed["rows"][0][1] == "experience"
    everything = ok(root, "items.list", {"limit": 200})
    assert {row[0] for row in ok(root, "items.list", {"limit": 200, "compact": True})["rows"]} == {
        row["id"] for row in everything["items"]
    }


def test_compact_writes_leave_out_what_is_said_once_and_items_get_can_keep_some_fields(library):
    root, formation, _ = library
    answer = ok(
        root,
        "items.add",
        {"entries": [{"kind": "interet", "fields": {"texte": "Escalade"}}], "compact": True},
    )
    assert "backup" not in answer and "note" not in answer and answer["added"][0][1:] == ["interet", "Escalade"]
    full = ok(root, "items.get", {"ids": [formation]})["items"][0]
    few = ok(root, "items.get", {"ids": [formation], "fields": ["titre"]})["items"][0]
    assert set(few) == {"id", "kind", "titre"} and len(few) < len(full)
    fails(root, "status.get", {"compact": "oui"}, "invalid_input")


# ------------------------------------------------------------------------------------------------ from an old CV to two documents


def test_from_an_old_cv_to_a_backend_cv_and_its_word_file(library, tmp_path):
    root, formation, project = library
    offer = ok(
        root,
        "search.find",
        {"query": OFFER, "mode": "ranked", "kinds": ["experience", "formation", "projet", "competence"]},
    )
    top = {row["kind"]: row for row in offer["matches"]}
    experience = top["experience"]
    wanted = [child["id"] for child in experience["children"]]
    assert 1 < len(wanted) < 7  # the useful missions, not all seven
    ok(
        root,
        "document.compose",
        {
            "create": {"name": "Offre backend", "type": "unique", "select": "none"},
            "select": {
                "experiences": [{"id": experience["id"], "missions": wanted}],
                "formations": [formation],
                "details": {formation: ids(root, "formation.acquis", formation)[:2]},
                "projets": [project],
            },
        },
    )
    ok(root, "items.confirm", {"all": True, "confirm": True})
    for fmt in ("graphique", "ats"):  # what is printed, in each format
        printed = ok(root, "document.preview", {"cv": "offre-backend", "layout": fmt})["printed"]
        assert [e["poste"] for e in printed["experiences"]] == ["Développeuse backend"]
        assert len(printed["experiences"][0]["missions"]) == len(wanted)
        assert printed["formations"][0]["acquis"] == [
            "Concevoir une architecture logicielle.",
            "Modéliser des bases de données relationnelles.",
        ]
    output = tmp_path / "out"
    output.mkdir()
    done = ok(root, "export.docx", {"cv": "offre-backend", "dest_dir": str(output)}, allow_dirs=[str(output)])
    (file,) = sorted(output.glob("*.docx"))
    with zipfile.ZipFile(io.BytesIO(file.read_bytes())) as package:
        text = package.read("word/document.xml").decode("utf-8")
    assert done["files"] and "Concevoir une architecture logicielle" in text and "Modéliser des bases" in text
    assert "Programmer en Python et en C" not in text and "mémoire de recherche" not in text
    assert "cuisine" not in text and "fête annuelle" not in text and "Graphiste" not in text


@pytest.mark.slow
def test_the_pdf_of_both_formats_holds_only_what_the_cv_chose(library, qt_app, tmp_path):
    root, formation, project = library
    acquis = ids(root, "formation.acquis", formation)
    ok(
        root,
        "document.compose",
        {
            "create": {"name": "Pdf modulaire", "select": "none"},
            "select": {"formations": [formation], "details": {formation: [acquis[1]]}},
            "check": False,
        },
    )
    ok(root, "items.confirm", {"all": True, "confirm": True})
    ok(root, "profile.update", {"fields": {"localisation": "Brest"}})
    output = tmp_path / "pdf"
    output.mkdir()
    ok(
        root,
        "export.pdf",
        {"cv": "pdf-modulaire", "formats": ["graphique", "ats"], "dest_dir": str(output)},
        allow_dirs=[str(output)],
    )
    files = sorted(Path(output).glob("*.pdf"))
    assert len(files) == 2
    for file in files:
        text = " ".join(page.extract_text() for page in PdfReader(file).pages)
        assert "Modéliser des bases de données" in text
        assert "Concevoir une architecture" not in text and "mémoire de recherche" not in text
