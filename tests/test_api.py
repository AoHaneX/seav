"""The local API: the envelope, the guarantees (nothing replaced without a yes, nothing read outside the allowed
folders, nothing lost to a concurrent edit) and the whole scenario an assistant runs, from professional data to a PDF."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from pypdf import PdfReader

from seav import __version__, concurrency, theme, workspace
from seav.api import agent, core

DATA = {
    "nom": "Camille Test",
    "email": "camille@example.org",
    "experiences": [
        {
            "poste": "Développeuse Rust",
            "entreprise": "Atelier Océan",
            "periode": "2024 – 2026",
            "missions": [
                "Écriture d'un service de traitement de fichiers en Rust.",
                "Organisation de la fête annuelle de l'équipe.",
            ],
        }
    ],
    "competences": [{"titre": "Langages", "elements": ["Rust", "Python"]}],
}


MARKDOWN = "## Identité et contacts\n\nNom : Camille Test\n\n## Compétences\n\n### Langages\nÉléments :\n- Rust\n"


def ask(root, op, args=None, **envelope):
    return agent.handle({"api": 1, "op": op, "args": args or {}, **envelope}, root)


def ok(root, op, args=None, **envelope):
    answer = ask(root, op, args, **envelope)
    assert answer["ok"], answer
    return answer["result"]


def fails(root, op, args, code, **envelope):
    answer = ask(root, op, args, **envelope)
    assert not answer["ok"] and answer["error"]["code"] == code, answer
    return answer["error"]


def revision(root):
    return ok(root, "status.get")["revision"]


def mission_text(root, mission_id):
    return ok(root, "items.get", {"ids": [mission_id]})["items"][0]["texte"]


# ------------------------------------------------------------------------------------------------ the envelope


def test_the_envelope_refuses_what_it_does_not_know(workspace):
    root = workspace
    assert agent.handle("nope", root)["error"]["code"] == "invalid_input"
    assert agent.handle({"api": 2, "op": "status.get"}, root)["error"]["code"] == "unsupported"
    fails(root, "no.such.op", {}, "unsupported")
    fails(root, "status.get", {"surprise": 1}, "invalid_input")
    fails(root, "status.get", {}, "invalid_input", dry_run="yes")


def test_a_dry_run_writes_nothing(workspace):
    root = workspace
    before, backups = revision(root), ok(root, "export.backups")["total"]
    answer = ok(root, "items.add", {"entries": [{"kind": "interet", "fields": {"texte": "Escalade"}}]}, dry_run=True)
    assert answer["changed"] and answer["dry_run"]
    assert revision(root) == before and ok(root, "export.backups")["total"] == backups


# ------------------------------------------------------------------------------------------------ never overwrite


def test_nothing_filled_is_replaced_without_a_yes(workspace):
    root = workspace
    mission = ok(root, "items.list", {"kinds": ["experience"]})["items"][0]["missions"][0]
    original = mission["texte"]
    change = {"entries": [{"id": mission["id"], "fields": {"texte": "Autre texte."}}]}
    asked = ok(root, "items.update", change)
    assert asked["needs_confirmation"] and not asked["done"]
    assert mission_text(root, mission["id"]) == original
    ok(root, "items.update", {**change, "confirm": True})
    assert mission_text(root, mission["id"]) == "Autre texte."
    # the same rule for the identity and for a deletion
    asked = ok(root, "profile.update", {"fields": {"email": "autre@example.org"}})
    assert asked["needs_confirmation"]
    asked = ok(root, "items.delete", {"ids": [mission["id"]]})
    assert asked["needs_confirmation"] and mission_text(root, mission["id"]) == "Autre texte."


def test_what_an_assistant_adds_waits_for_the_user_before_a_final_pdf(workspace):
    root = workspace
    fields = {"titre": "Outils Océan", "pastilles": ["Git"]}
    added = ok(root, "items.add", {"entries": [{"kind": "competence", "fields": fields}], "source": "CV fourni"})
    item_id = added["added"][0]["id"]
    ok(root, "document.select", {"cv": "generaliste", "competences": [item_id], "mode": "add"})
    assert item_id in {i["id"] for i in ok(root, "items.list", {"status": "a_confirmer"})["items"]}
    assert any(
        item_id in json.dumps(entry) for entry in ok(root, "validate.final", {"cv": "generaliste"})["items_to_confirm"]
    )
    assert ok(root, "items.confirm", {"ids": [item_id]})["needs_confirmation"]
    ok(root, "items.confirm", {"ids": [item_id], "confirm": True})
    assert not ok(root, "items.list", {"status": "a_confirmer"})["items"]
    assert not ok(root, "validate.final", {"cv": "generaliste"})["items_to_confirm"]
    # provenance stays after the confirmation
    assert "CV fourni" in json.dumps(ok(root, "items.get", {"ids": [item_id]}), ensure_ascii=False)


def test_a_similar_item_is_reported_not_added_twice(workspace):
    root = workspace
    first = {"entries": [{"kind": "certification", "fields": {"titre": "Cert X", "organisme": "Org"}}]}
    ok(root, "items.add", first)
    again = ok(
        root, "items.add", {"entries": [{"kind": "certification", "fields": {"titre": "cert x", "organisme": "org"}}]}
    )
    assert not again["added"] and again["skipped"]


def test_selecting_for_both_formats_names_the_own_lists_it_drops(workspace):
    root = workspace
    skill = ok(root, "items.list", {"kinds": ["competence"]})["items"][0]["id"]
    ok(root, "document.select", {"cv": "generaliste", "layout": "ats", "competences": [skill]})
    done = ok(root, "document.select", {"cv": "generaliste", "competences": [skill]})
    assert done["dropped_own"] == ["ats:competences"]
    assert ok(root, "document.select", {"cv": "generaliste", "competences": [skill]})["dropped_own"] == []


def test_a_cv_chooses_the_links_of_its_header_and_a_deleted_link_leaves_its_lists(workspace):
    root = workspace
    portfolio, linkedin = "lie-1", "lie-2"  # the profile hides the portfolio from the ATS format
    fields = {"label": "Blog", "url": "https://example.org/blog"}
    blog = ok(root, "items.add", {"entries": [{"kind": "lien", "fields": fields}]})["added"][0]["id"]

    def printed(layout="graphique"):
        shown = ok(root, "document.preview", {"cv": "generaliste", "layout": layout})["printed"]["liens"]
        return [link["label"] for link in shown]

    assert printed() == ["Portfolio", "LinkedIn", "Blog"] and printed("ats") == ["LinkedIn", "Blog"]  # no list: all
    done = ok(root, "document.select", {"cv": "generaliste", "liens": [blog, portfolio]})
    assert done["selected"]["liens"] == 2
    assert printed() == ["Blog", "Portfolio"] and printed("ats") == ["Blog"]  # the profile's flag still wins
    ok(root, "document.select", {"cv": "generaliste", "layout": "ats", "liens": [linkedin]})
    assert printed("ats") == ["LinkedIn"] and printed() == ["Blog", "Portfolio"]
    view = ok(root, "document.get", {"cv": "generaliste"})["selection"]
    assert [row["id"] for row in view["ats"]["liens"]] == [linkedin]
    fails(root, "document.select", {"cv": "generaliste", "liens": ["lie-inconnu"]}, "not_found")
    skill = ok(root, "items.list", {"kinds": ["competence"]})["items"][0]["id"]
    fails(root, "document.select", {"cv": "generaliste", "liens": [skill]}, "not_found")  # (an id of another kind)

    ok(root, "items.delete", {"ids": [blog], "confirm": True})
    assert printed() == ["Portfolio"] and printed("ats") == ["LinkedIn"]
    ok(root, "document.select", {"cv": "generaliste", "all": True})
    assert printed() == ["Portfolio", "LinkedIn"] and printed("ats") == ["LinkedIn"]


def test_an_assistant_can_style_a_cv_with_every_kind_of_setting_and_with_looks(workspace):
    root = workspace
    options = ok(root, "appearance.get", {"cv": "generaliste"})["options"]
    assert (
        options["espacement"]["interligne"] == ["serre", "normal", "aere"]
        and "colonne_droite" in options["disposition"]
    )
    done = ok(
        root,
        "appearance.set",
        {
            "cv": "generaliste",
            "values": {
                "espacement": {"interligne": "aere"},
                "decor": {"competences": "pastilles"},
                "tailles": {"nom": "grand"},
            },
        },
    )
    assert done["set"]["decor"] == {"competences": "pastilles"}
    fails(root, "appearance.set", {"cv": "generaliste", "values": {"decor": {"puces": "etoile"}}}, "invalid_input")
    fails(root, "appearance.set", {"cv": "generaliste", "values": {"inconnu": {}}}, "invalid_input")
    # a value set to null goes back to the default and a part left empty disappears
    ok(root, "appearance.set", {"cv": "generaliste", "values": {"tailles": {"nom": None}}})
    assert "tailles" not in ok(root, "appearance.get", {"cv": "generaliste"})["set"]
    # a ready-made look replaces the parts it sets and keeps the others
    ok(root, "appearance.apply_template", {"cv": "generaliste", "template": "compact"})
    block = ok(root, "appearance.get", {"cv": "generaliste"})["set"]
    assert block["espacement"]["interligne"] == "serre" and block["decor"] == {"competences": "pastilles"}
    fails(root, "appearance.apply_template", {"cv": "generaliste", "template": "n-existe-pas"}, "not_found")
    # a look of the user: saved from a CV, given to another, then deleted
    ok(root, "appearance.save_template", {"cv": "generaliste", "name": "Mon style"})
    assert [item["name"] for item in ok(root, "appearance.templates")["personal"]] == ["Mon style"]
    fails(root, "appearance.save_template", {"cv": "generaliste", "name": "compact"}, "invalid_input")
    other = next(cv["id"] for cv in ok(root, "document.list")["cvs"] if cv["id"] != "generaliste")
    ok(root, "appearance.apply_template", {"cv": other, "template": "Mon style"})
    assert ok(root, "appearance.get", {"cv": other})["set"]["decor"] == {"competences": "pastilles"}
    ok(root, "appearance.reset", {"cv": other})
    assert not ok(root, "appearance.get", {"cv": other})["set"]
    ok(root, "appearance.copy", {"cv": "generaliste", "to": [other]})  # (what the ReefKit Tools connector sends)
    assert ok(root, "appearance.get", {"cv": other})["set"] == ok(root, "appearance.get", {"cv": "generaliste"})["set"]
    ok(root, "appearance.delete_template", {"name": "Mon style"})
    fails(root, "appearance.delete_template", {"name": "Mon style"}, "not_found")


# ------------------------------------------------------------------------------------------------ concurrency


def test_a_stale_revision_is_a_conflict(workspace):
    root = workspace
    stale = revision(root)
    ok(root, "items.add", {"entries": [{"kind": "interet", "fields": {"texte": "Voile"}}]})
    error = fails(
        root,
        "items.add",
        {"entries": [{"kind": "interet", "fields": {"texte": "Plongée"}}], "base_revision": stale},
        "conflict",
    )
    assert error["details"]["revision"] == revision(root)


def test_a_write_while_another_one_runs_is_refused_not_mixed(workspace, monkeypatch):
    root = workspace
    real = concurrency.WriteLock
    monkeypatch.setattr(core.concurrency, "WriteLock", lambda folder: real(folder, timeout=0.3))
    with real(root):
        fails(root, "items.add", {"entries": [{"kind": "interet", "fields": {"texte": "Voile"}}]}, "locked")
    ok(root, "items.add", {"entries": [{"kind": "interet", "fields": {"texte": "Voile"}}]})


# ------------------------------------------------------------------------------------------------ allowed folders


def test_files_are_read_only_in_the_allowed_folders(workspace, tmp_path):
    root = workspace
    outside = tmp_path / "elsewhere" / "cv.md"
    outside.parent.mkdir()
    outside.write_text(MARKDOWN, encoding="utf-8")
    fails(root, "import.preview", {"path": str(outside)}, "permission_denied")
    ok(root, "import.preview", {"path": str(outside)}, allow_dirs=[str(outside.parent)])
    # `..` cannot climb out of an allowed folder
    sneaky = outside.parent / ".." / "elsewhere" / ".." / "secret.md"
    (tmp_path / "secret.md").write_text("# x", encoding="utf-8")
    fails(root, "import.preview", {"path": str(sneaky)}, "permission_denied", allow_dirs=[str(outside.parent)])
    # the folder `import` of the workspace is always allowed
    (root / "import").mkdir(exist_ok=True)
    (root / "import" / "cv.md").write_text(outside.read_text(encoding="utf-8"), encoding="utf-8")
    ok(root, "import.preview", {"path": str(root / "import" / "cv.md")})


# ------------------------------------------------------------------------------------------------ the scenario


def pdf_text(path: Path) -> str:
    return " ".join(page.extract_text() for page in PdfReader(path).pages)


@pytest.mark.slow
def test_from_professional_data_to_a_personalised_pdf(blank_workspace, qt_app, tmp_path):
    root = blank_workspace
    ok(root, "profile.get")
    before = revision(root)
    assert ok(root, "import.preview", {"data": DATA})
    assert revision(root) == before  # a preview writes nothing
    applied = ok(root, "import.apply", {"data": DATA, "source": "CV fourni par l'utilisateur"})
    assert applied["changed"]
    again = ok(root, "import.apply", {"data": DATA})  # the same file twice adds nothing
    assert not again["changed"]
    experience = ok(root, "items.list", {"kinds": ["experience"]})["items"][0]
    kept, dropped = (m["id"] for m in experience["missions"])
    skill = ok(root, "items.list", {"kinds": ["competence"]})["items"][0]["id"]

    ok(
        root,
        "document.create",
        {
            "name": "Offre Rust",
            "select": "none",
            "title": "Développeuse Rust",
            "hook": "Je construis des outils fiables.",
        },
    )
    ok(
        root,
        "document.select",
        {"cv": "offre-rust", "experiences": [{"id": experience["id"], "missions": [kept]}], "competences": [skill]},
    )
    ok(
        root,
        "document.reword",
        {
            "cv": "offre-rust",
            "entries": [{"id": kept, "text": "Conception d'un service Rust de traitement de fichiers."}],
        },
    )

    # imported items are still to be confirmed: no final PDF yet, a draft is possible
    fails(root, "export.pdf", {"cv": "offre-rust", "final": True}, "invalid_input")
    ok(root, "items.confirm", {"all": True, "confirm": True})
    ok(root, "profile.update", {"fields": {"localisation": "Brest"}})

    output = tmp_path / "pdf"
    output.mkdir()
    done = ok(
        root,
        "export.pdf",
        {"cv": "offre-rust", "formats": ["graphique", "ats"], "dest_dir": str(output)},
        allow_dirs=[str(output)],
    )
    files = sorted(output.glob("*.pdf"))
    assert len(files) == 2, done
    for file in files:
        text = pdf_text(file)
        assert "Conception d'un service Rust" in text and "Camille Test" in text
        assert "fête annuelle" not in text and "Écriture d'un service" not in text
    # the library still says what the user wrote, and a backup + a journal line exist for each change
    assert mission_text(root, kept) == DATA["experiences"][0]["missions"][0]
    assert ok(root, "export.backups")["total"] >= 4
    assert ok(root, "status.journal", {"limit": 50})["changes"]


# ------------------------------------------------------------------------------------------------ libraries and migration


def test_a_copied_library_marks_what_needs_translating(workspace):
    root = workspace
    ok(root, "library.create", {"code": "en", "label": "English", "copy_from": "fr"})
    waiting = {"library": "en", "status": "a_traduire", "kinds": ["langue"], "limit": 200}
    items = ok(root, "items.list", waiting)
    assert items["total"] > 0
    ok(
        root,
        "items.update",
        {"library": "en", "entries": [{"id": items["items"][0]["id"], "fields": {"nom": "Spanish"}}], "confirm": True},
    )
    assert ok(root, "items.list", waiting)["total"] == items["total"] - 1  # a rewritten item is no longer to translate


def test_a_copied_library_is_linked_to_its_source_and_nothing_is_missing(workspace):
    root = workspace
    ok(root, "library.create", {"code": "en", "label": "English", "copy_from": "fr"})

    answer = ok(root, "translations.list", {"library": "fr", "limit": 200})

    assert answer["targets"] == ["en"] and answer["total"] > 0
    assert answer["summary"]["en"]["missing"] == 0 and answer["summary"]["en"]["to_translate"] == answer["total"]
    assert all(row["versions"]["en"]["status"] == "a_traduire" for row in answer["items"])
    assert ok(root, "translations.list", {"library": "fr", "missing_only": True})["total"] == 0


def test_an_assistant_stores_a_translation_that_waits_for_the_user(workspace):
    root = workspace
    ok(root, "library.create", {"code": "en", "label": "English"})
    formation = ok(root, "items.list", {"kinds": ["formation"]})["items"][0]
    before = ok(root, "items.get", {"ids": [formation["id"]]})["items"][0]
    listed = ok(root, "translations.list", {"library": "fr", "kinds": ["formation"]})
    assert listed["summary"]["en"]["missing"] == listed["total"] and listed["items"][0]["versions"] == {"en": None}

    added = ok(
        root,
        "translations.add",
        {
            "library": "fr",
            "target": "en",
            "entries": [{"id": formation["id"], "fields": {"titre": "Master in computer science"}}],
        },
    )["added"]

    assert added[0]["status"] == "a_confirmer" and added[0]["library"] == "en"
    after = ok(root, "translations.list", {"library": "fr", "kinds": ["formation"]})
    version = after["items"][0]["versions"]["en"]
    assert version == {"id": added[0]["id"], "label": "Master in computer science", "status": "a_confirmer"}
    assert after["summary"]["en"] == {"missing": listed["total"] - 1, "to_translate": 0, "to_confirm": 1}
    back = ok(root, "translations.list", {"library": "en"})["items"][0]["versions"]["fr"]
    assert back["id"] == formation["id"]  # the link reads both ways
    now = ok(root, "items.get", {"ids": [formation["id"]]})["items"][0]
    assert {k: v for k, v in now.items() if k != "tracking"} == {k: v for k, v in before.items() if k != "tracking"}
    fails(
        root,
        "translations.add",
        {"library": "fr", "target": "en", "entries": [{"id": formation["id"], "fields": {"titre": "Other"}}]},
        "invalid_input",
    )


def test_an_existing_element_is_linked_by_hand_and_detached_on_request(workspace):
    root = workspace
    ok(root, "library.create", {"code": "en", "label": "English"})
    formation = ok(root, "items.list", {"kinds": ["formation"]})["items"][0]
    english = ok(
        root,
        "items.add",
        {"library": "en", "entries": [{"kind": "formation", "fields": {"titre": "Another degree"}}]},
    )["added"][0]["id"]

    link = {"library": "fr", "id": formation["id"], "with_library": "en", "with_id": english}
    assert ok(root, "translations.link", link)["ref"]
    assert ok(root, "translations.list", {"library": "en"})["items"][0]["versions"]["fr"]["id"] == formation["id"]
    second = ok(
        root,
        "items.add",
        {"library": "en", "entries": [{"kind": "formation", "fields": {"titre": "Third one"}}]},
    )["added"][0]["id"]
    again = {**link, "with_id": second}
    asked = ask(root, "translations.link", again)["result"]
    assert asked["needs_confirmation"] and not asked["done"]  # one of them already has a version: ask first
    ok(root, "translations.link", {**again, "confirm": True})
    versions = ok(root, "translations.list", {"library": "fr", "kinds": ["formation"]})["items"][0]["versions"]
    assert versions["en"]["id"] == second
    assert ok(root, "translations.unlink", {"library": "en", "id": second})["unlinked"] is True
    assert ok(root, "translations.unlink", {"library": "en", "id": second})["unlinked"] is False
    assert (
        ok(root, "translations.list", {"library": "fr", "kinds": ["formation"]})["items"][0]["versions"]["en"] is None
    )
    assert ok(root, "items.get", {"library": "en", "ids": [english]})["items"][0]["titre"] == "Another degree"


def test_the_translation_operations_refuse_what_cannot_be_linked(workspace):
    root = workspace
    ok(root, "library.create", {"code": "en", "label": "English"})
    experience = ok(root, "items.list", {"kinds": ["experience"]})["items"][0]
    formation = ok(root, "items.list", {"kinds": ["formation"]})["items"][0]
    mission = experience["missions"][0]["id"]
    other = ok(root, "items.add", {"library": "en", "entries": [{"kind": "formation", "fields": {"titre": "Master"}}]})
    english = other["added"][0]["id"]

    fails(root, "translations.list", {"library": "fr", "target": "de"}, "not_found")
    fails(root, "translations.list", {"library": "fr", "kinds": ["mission"]}, "invalid_input")
    fails(
        root,
        "translations.add",
        {"library": "fr", "entries": [{"id": mission, "fields": {"texte": "x"}}]},
        "invalid_input",
    )
    fails(
        root,
        "translations.link",
        {"library": "fr", "id": experience["id"], "with_library": "en", "with_id": english},
        "invalid_input",
    )
    fails(
        root,
        "translations.link",
        {"library": "fr", "id": formation["id"], "with_library": "fr", "with_id": formation["id"]},
        "invalid_input",
    )
    fails(
        root,
        "translations.link",
        {"library": "fr", "id": formation["id"], "with_library": "de", "with_id": "x"},
        "not_found",
    )
    assert ok(root, "translations.list", {"library": "fr", "target": "en"})["summary"]["en"]["to_translate"] == 0


def test_a_workspace_of_the_former_name_is_copied_without_loss(tmp_path, monkeypatch):
    for name in (workspace.HOME_VARIABLE, workspace.LEGACY_HOME_VARIABLE):
        monkeypatch.delenv(name, raising=False)
    old, new = tmp_path / "Atelier CV", tmp_path / "SeaV"
    workspace.ensure_workspace(old, workspace.DEMO)
    (old / "cvs" / "notes.txt").write_text("à garder", encoding="utf-8")
    before = {
        p.relative_to(old): p.read_bytes() for p in old.rglob("*") if p.is_file() and not p.name.endswith(".lock")
    }
    adopted = workspace.adopt_legacy_folder(new, source=old)
    assert adopted is not None
    after = {p.relative_to(new): p.read_bytes() for p in new.rglob("*") if p.is_file()}
    note = Path(workspace.ADOPTION_NOTE)
    assert {k: v for k, v in after.items() if k != note} == before
    assert {
        p.relative_to(old): p.read_bytes() for p in old.rglob("*") if p.is_file() and not p.name.endswith(".lock")
    } == before
    assert workspace.adopt_legacy_folder(new, source=old) is None  # never twice, never over existing data


# ------------------------------------------------------------------------------------------------ the process


def test_the_marker_matches_the_application():
    marker = json.loads((theme.ASSETS / "agent.json").read_text(encoding="utf-8"))
    assert marker == {"api": core.API_VERSION, "version": __version__}


def test_the_agent_process_answers_through_files(workspace, tmp_path):
    request, response = tmp_path / "request.json", tmp_path / "response.json"
    request.write_text(json.dumps({"api": 1, "op": "status.get", "args": {}}), encoding="utf-8")
    environment = {**os.environ, "SEAV_HOME": str(workspace), "QT_QPA_PLATFORM": "offscreen"}
    process = subprocess.run(
        [sys.executable, "-m", "seav", "--api", str(request), str(response)],
        env=environment,
        capture_output=True,
        timeout=120,
        check=False,
    )
    assert process.returncode == 0, process.stderr
    answer = json.loads(response.read_text(encoding="utf-8"))
    assert answer["ok"] and answer["result"]["app"]["version"] == __version__
    request.write_text("{not json", encoding="utf-8")
    process = subprocess.run(
        [sys.executable, "-m", "seav", "--api", str(request), str(response)], env=environment, timeout=120, check=False
    )
    assert (
        process.returncode == 0 and json.loads(response.read_text(encoding="utf-8"))["error"]["code"] == "invalid_input"
    )


# ------------------------------------------------------------------------------------------------ the library of CVs: types and provenance


def _cvs(root, **filters):
    return {row["id"]: row for row in ok(root, "document.list", filters)["cvs"]}


def test_the_cvs_of_before_are_reference_and_manual(workspace):
    root = workspace
    rows = _cvs(root)
    assert rows and all(
        r["type"] == "reference" and r["provenance"] == "manual" and r["created"] is None for r in rows.values()
    )
    assert ok(root, "document.get", {"cv": "generaliste"})["provenance"] == "manual"
    assert ok(root, "status.schema")["cv_types"] == ["reference", "unique"]
    assert ok(root, "status.schema")["operations"]["document.delete_unique"] == {"write": True}
    fails(root, "document.list", {"type": "nope"}, "invalid_input")


def test_an_assistant_creates_reference_and_unique_cvs_marked_as_its_own(workspace):
    root = workspace
    made = ok(root, "document.create", {"name": "Offre Acme", "type": "unique"})
    assert made["type"] == "unique" and made["provenance"] == "assistant"
    ok(root, "document.create", {"name": "Base générale"})  # the default kind is reference
    ok(root, "document.create", {"name": "Offre Acme 2", "copy_from": "offre-acme"})  # a copy keeps its source's kind
    ok(root, "document.create", {"name": "Offre Acme 3", "copy_from": "offre-acme", "type": "reference"})
    rows = _cvs(root)
    assert rows["offre-acme"]["type"] == "unique" and rows["offre-acme"]["provenance"] == "assistant"
    assert rows["offre-acme"]["created"]
    assert rows["base-generale"]["type"] == "reference" and rows["base-generale"]["provenance"] == "assistant"
    assert rows["offre-acme-2"]["type"] == "unique" and rows["offre-acme-3"]["type"] == "reference"
    # a CV the user made keeps no assistant mark, even when an assistant copies it
    ok(root, "document.create", {"name": "Copie du généraliste", "copy_from": "generaliste"})
    assert _cvs(root)["copie-du-generaliste"]["provenance"] == "assistant"
    assert _cvs(root)["generaliste"]["provenance"] == "manual"
    assert set(_cvs(root, type="unique")) == {"offre-acme", "offre-acme-2"}
    assert set(_cvs(root, provenance="manual")) == {"generaliste", "backend", "logiciel", "web"}
    assert set(_cvs(root, type="unique", provenance="manual")) == set()


def test_the_type_of_a_cv_changes_and_its_provenance_stays(workspace):
    root = workspace
    ok(root, "document.create", {"name": "Offre Beta"})
    changed = ok(root, "document.set", {"cv": "offre-beta", "type": "unique"})
    assert changed["changes"]["type"] == {"before": "reference", "after": "unique"}
    assert _cvs(root)["offre-beta"]["type"] == "unique" and _cvs(root)["offre-beta"]["provenance"] == "assistant"
    ok(root, "document.set", {"cv": "generaliste", "type": "unique"})
    assert _cvs(root)["generaliste"]["provenance"] == "manual"  # the user's CV does not become an assistant's
    ok(root, "document.set", {"cv": "generaliste", "type": "reference"})
    assert "type" not in (root / "cvs" / "generaliste.yaml").read_text(encoding="utf-8")  # the default is not written
    fails(root, "document.set", {"cv": "generaliste", "type": "nope"}, "invalid_input")
    assert not ok(root, "document.set", {"cv": "generaliste", "type": "reference"})["changed"]


def test_unique_cvs_are_deleted_in_a_batch_only_after_a_yes_and_never_the_others(workspace):
    root = workspace
    for name in ("Offre A", "Offre B"):
        ok(root, "document.create", {"name": name, "type": "unique"})
    profile = {**ok(root, "profile.get"), "revision": None}
    before = revision(root)
    asked = ok(root, "document.delete_unique", {})
    assert asked["needs_confirmation"] and not asked["done"]
    assert {row["id"] for row in asked["preview"]["cvs"]} == {"offre-a", "offre-b"}
    assert asked["preview"]["count"] == 2 and asked["preview"]["kept"] == 4
    assert "Offre A" in asked["message"] and revision(root) == before and set(_cvs(root)) >= {"offre-a", "offre-b"}
    # a reference CV is refused by name, and nothing at all is deleted by that call
    refused = fails(
        root, "document.delete_unique", {"cvs": ["offre-a", "generaliste"], "confirm": True}, "invalid_input"
    )
    assert "Généraliste" in refused["message"] and revision(root) == before
    fails(root, "document.delete_unique", {"cvs": ["nope"], "confirm": True}, "not_found")
    done = ok(root, "document.delete_unique", {"confirm": True})
    assert [row["id"] for row in done["deleted"]] == ["offre-a", "offre-b"] and done["backup"]
    assert set(_cvs(root)) == {"generaliste", "backend", "logiciel", "web"}
    assert {**ok(root, "profile.get"), "revision": None} == profile  # the data shared by the CVs is untouched
    assert not ok(root, "document.delete_unique", {"confirm": True})["changed"]  # none left: nothing to do


def test_a_batch_deletion_never_empties_the_workspace_and_one_cv_goes_with_the_usual_yes(workspace):
    root = workspace
    for cv_id in ("generaliste", "backend", "logiciel", "web"):
        ok(root, "document.set", {"cv": cv_id, "type": "unique"})
    fails(root, "document.delete_unique", {"confirm": True}, "invalid_input")  # every CV is unique: one must stay
    ok(root, "document.set", {"cv": "web", "type": "reference"})
    assert ok(root, "document.delete_unique", {"cvs": ["backend"]})["needs_confirmation"]
    ok(root, "document.delete_unique", {"cvs": ["backend"], "confirm": True})
    assert "backend" not in _cvs(root)
    # the single deletion and the renaming keep working as before
    assert ok(root, "document.delete", {"cv": "logiciel"})["needs_confirmation"]
    ok(root, "document.rename", {"cv": "logiciel", "name": "Logiciel bis"})
    assert _cvs(root)["logiciel"]["name"] == "Logiciel bis"
    ok(root, "document.delete", {"cv": "logiciel", "confirm": True})
    assert set(_cvs(root)) == {"generaliste", "web"}


def test_document_compose_makes_a_whole_cv_in_one_commit(workspace):
    """The new operation `document.compose` (the guarantees are tested in test_api_modular.py)."""
    experience = ok(workspace, "items.list", {"kinds": ["experience"]})["items"][0]
    before = ok(workspace, "export.backups")["total"]
    done = ok(
        workspace,
        "document.compose",
        {
            "create": {"name": "Composé", "type": "unique", "select": "none"},
            "settings": {"title": "Titre visé"},
            "select": {"experiences": [{"id": experience["id"], "missions": [experience["missions"][0]["id"]]}]},
        },
    )
    assert done["changed"] and done["cv"] == "compose" and done["selected"]["experiences"] == 1
    assert ok(workspace, "export.backups")["total"] == before + 1 and "counts" in done["check"]
    assert ok(workspace, "document.get", {"cv": "compose", "compact": True})["title"] == "Titre visé"


def test_status_tells_an_assistant_what_this_machine_can_do_before_it_prints(blank_workspace, monkeypatch):
    from seav import pdf_engine

    assert ok(blank_workspace, "status.get")["capabilities"]["pdf_render"] in (
        True,
        False,
    )  # told, whatever the machine
    monkeypatch.setattr(pdf_engine, "environment_blocker", lambda: pdf_engine.MESSAGE_SANDBOX)
    caps = ok(blank_workspace, "status.get")["capabilities"]
    assert caps["pdf_render"] is False and caps["layout_measurement"] is False
    assert caps["pdf_render_reason"] == "render_engine_unavailable" and "0x80000003" in caps["pdf_render_detail"]
    assert caps["content_diagnosis"] and caps["html_render"] and caps["docx_export"]
    monkeypatch.setattr(pdf_engine, "environment_blocker", lambda: None)
    assert ok(blank_workspace, "status.get")["capabilities"]["layout_measurement"] is True


def test_fix_contrast_previews_by_default_writes_on_request_and_gives_the_undo(workspace):
    root = workspace
    ok(root, "appearance.set", {"cv": "generaliste", "values": {"couleurs": {"ink": "#c0c0c0", "navy": "#00192d"}}})
    assert ok(root, "appearance.get", {"cv": "generaliste"})["warnings"]
    preview = ok(root, "appearance.fix_contrast", {"cv": "generaliste"})
    assert not preview["applied"] and [c["key"] for c in preview["changes"]] == ["ink"] and not preview["remaining"]
    assert ok(root, "appearance.get", {"cv": "generaliste"})["set"]["couleurs"]["ink"] == "#c0c0c0"  # nothing written
    done = ok(root, "appearance.fix_contrast", {"cv": "generaliste", "apply": True})
    assert done["applied"] and done["backup"]
    assert ok(root, "appearance.get", {"cv": "generaliste"})["warnings"] == []
    for call in done["undo"]:
        ok(root, call["op"], call["args"])
    assert ok(root, "appearance.get", {"cv": "generaliste"})["set"]["couleurs"] == {"ink": "#c0c0c0", "navy": "#00192d"}
    assert ok(root, "appearance.fix_contrast", {"cv": "generaliste", "apply": True}, dry_run=True)["applied"] is False
    ok(root, "appearance.reset", {"cv": "generaliste"})
    assert (
        ok(root, "appearance.fix_contrast", {"cv": "generaliste", "apply": True})["message"]
        == "Aucun contraste à corriger."
    )
