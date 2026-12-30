"""The operations an assistant improves a CV with (ADR 0025): diagnose, suggest, improve, restore, compare, verify, render.

The print is replaced by a small model of one (the fill grows with the missions a CV selects, a page overflows past a
count) so that the logic around it — what is applied, what is refused, what is kept, how it is put back — is tested fast;
the real print is in the `slow` tests at the end."""

from __future__ import annotations

import pytest
from test_api_layout import DATA, ask, fails, found, ok

from seav import checks, density, fill, model
from seav.api import rendering
from seav.api.ops_improve import _order


@pytest.fixture
def library(blank_workspace):
    """A library with two experiences (seven missions in the first) and two CVs: a short one and a complete one."""
    root = blank_workspace
    ok(root, "import.apply", {"data": DATA, "user_confirmed": True})
    first = ok(root, "items.list", {"kinds": ["experience"]})["items"][0]
    ok(root, "document.create", {"name": "Court", "select": "none"})
    mission_ids = [m["id"] for m in first["missions"][:2]]
    ok(root, "document.select", {"cv": "court", "experiences": [{"id": first["id"], "missions": mission_ids}]})
    ok(root, "document.create", {"name": "Complet", "select": "all"})
    return root


def printer(base=60, per_mission=5, overflow_from=None, seen=None):
    """A print that fills `base` % and `per_mission` points more for every mission selected; from `overflow_from`
    missions on, the CV runs on to a second page (a few lines of it)."""

    def measure(_root, cv_id, _profile, cv, formats=None, text=False, flow=False, keep=None):
        rows = {}
        for fmt in formats or model.FORMATS:
            missions = sum(len(e.get("missions") or []) for e in model.selection(cv, fmt, "experiences") or [])
            over = overflow_from is not None and missions >= overflow_from
            ratio = 0.03 if over else min(1.0, (base + per_mission * missions) / 100)
            shares = (("main", ratio), ("aside", ratio))
            read = fill.Fill(
                layout=fmt,
                pages=2 if over else 1,
                max_pages=int(cv.get("max_pages") or 1),
                words=100,
                page_ratios=(ratio,),
                ratio=ratio,
                remaining_mm=(1 - ratio) * 240,
                columns=shares,
                level=fill.BALANCED,
                page_columns=(shares,),
            )
            rows[fmt] = {
                "measure": checks.Measurement(layout=fmt, pages=read.pages, fill=read),
                "ok": True,
                "message": "",
            }
        if seen is not None:
            seen.append((cv_id, list(formats or model.FORMATS)))
        return rows

    return measure


def search(root):
    """An optimiser that always finds a one-page rung for the goal asked (the search itself is tested with the real print)."""
    return lambda _root, _id, _profile, _cv, goal, *_: found(goal, 1)


def layout_of(root, cv):
    return ok(root, "appearance.get", {"cv": cv})["set"], ok(root, "document.get", {"cv": cv})["max_pages"]


def missions_of(root, cv, fmt="graphique"):
    """The missions a CV selects in a format, by experience."""
    rows = ok(root, "document.get", {"cv": cv})["selection"][fmt]["experiences"]
    return {row["id"]: [m["id"] for m in row["missions"]] for row in rows}


def test_diagnose_lists_the_cvs_that_need_work_and_tells_the_others_apart(library, monkeypatch):
    root = library
    monkeypatch.setattr(rendering, "measure_cv", printer(base=45, per_mission=1))
    answer = ok(root, "document.diagnose", {"all": True, "detail": "ids"})
    assert answer["measured"] and answer["formats"] == ["graphique", "ats"]
    assert {row["cv"] for row in answer["cvs"]} | set(answer["clean"]) == set(
        ok(root, "document.list")["cvs"] and [c["id"] for c in ok(root, "document.list")["cvs"]]
    )
    assert all(row["needs_work"] for row in answer["cvs"]) and not set(answer["clean"]) & {
        r["cv"] for r in answer["cvs"]
    }
    row = next(row for row in answer["cvs"] if row["cv"] == "court")
    assert row["needs_work"] and "layout.underfilled:graphique" in row["issues"]
    assert (
        row["fill"]["graphique"] == 47
        and row["pages"] == {"graphique": 1, "ats": 1}
        and row["font_pt"]["graphique"] > 7
    )
    assert "available" in row and row["available"]["missions"] == 5  # what the library still holds, by kind
    one = ok(root, "document.diagnose", {"cv": "court", "detail": "full", "formats": ["graphique"]})
    issue = next(i for i in one["issues"] if i["id"] == "layout.underfilled")
    assert (
        issue["severity"] == "recommendation"
        and issue["actions"]
        and issue["auto"] is False
        and issue["current_fill"] == 47
    )


def test_diagnose_without_a_print_judges_the_settings_only_and_never_invents_a_fill(library, monkeypatch):
    root = library
    seen = []
    monkeypatch.setattr(rendering, "measure_cv", printer(seen=seen))
    answer = ok(root, "document.diagnose", {"cv": "court", "measure": False})
    assert seen == [] and answer["fill"] is None and answer["pages"] is None and answer["measured"] is False
    fails(root, "document.diagnose", {"cv": "nope"}, "not_found")
    fails(root, "document.diagnose", {"cv": "court", "detail": "tout"}, "invalid_input")
    fails(root, "document.diagnose", {"cv": "court", "formats": ["pdf"]}, "invalid_input")


def test_suggest_ranks_by_the_offer_offers_the_select_call_and_adds_nothing(library, monkeypatch):
    root = library
    monkeypatch.setattr(rendering, "measure_cv", printer(base=40, per_mission=2))
    before = ok(root, "document.get", {"cv": "court"})
    answer = ok(root, "document.suggest", {"cv": "court", "offer": "service Python conception", "limit": 4})
    assert 0 < len(answer["items"]) <= 4 and answer["fill"] == 44 and answer["room_mm"] > 0
    assert all(row["relevance"] >= 0 and row["impact_pct"] >= 1 for row in answer["items"])
    assert answer["items"][0]["part"] == "missions"  # what a reader values first: the missions of what is printed
    assert answer["select"]["mode"] == "add" and answer["select"]["layout"] == "graphique"
    assert ok(root, "document.get", {"cv": "court"}) == before  # offered, never added
    ok(root, "document.select", {"cv": "court", **answer["select"]})  # and the call it gives is a valid one


def test_suggest_offers_only_what_a_person_confirmed_unless_asked_and_says_what_it_holds_back(library, monkeypatch):
    root = library
    monkeypatch.setattr(rendering, "measure_cv", printer(base=40, per_mission=2))
    fields = {"titre": "Rust avancé", "pastilles": ["Tokio"]}
    waiting = ok(root, "items.add", {"entries": [{"kind": "competence", "fields": fields}], "source": "CV fourni"})
    pending_id = waiting["added"][0]["id"]
    ask_for = {"cv": "court", "offer": "Développeur Rust", "limit": 10}
    default = ok(root, "document.suggest", ask_for)
    assert pending_id not in {row["id"] for row in default["items"]} and all(
        row["confirmed"] for row in default["items"]
    )
    assert default["pending_relevant"] >= 1 and "nécessit" in default["message"] and "draft" not in default
    allowed = ok(root, "document.suggest", {**ask_for, "include_pending": True})
    row = next(row for row in allowed["items"] if row["id"] == pending_id)
    assert (
        row["confirmed"] is False
        and row["to_confirm"]
        and row["status"] == "to_confirm"
        and row["origin"] == "assistant"
    )
    assert row["relevance"] > 0 and "Rust" in row["matched_keywords"] and "pending_relevant" not in allowed
    assert ok(root, "document.suggest", {**ask_for, "draft_mode": True})["draft"] is True
    fails(root, "document.suggest", {**ask_for, "confirmed_only": True, "include_pending": True}, "invalid_input")
    enriched = ok(root, "document.improve", {"cv": "court", "mode": "enrich", "offer": "Développeur Rust"})
    assert enriched["pending_relevant"] >= 1 and "nécessit" in enriched["pending_message"]  # said, never added


def test_an_offer_that_nothing_in_the_library_answers_gets_nothing_not_the_usual_suspects(library, monkeypatch):
    monkeypatch.setattr(rendering, "measure_cv", printer(base=40, per_mission=2))
    answer = ok(library, "document.suggest", {"cv": "court", "offer": "Ingénieur Kubernetes Terraform Ansible"})
    assert answer["items"] == [] and "Rien dans la bibliothèque" in answer["message"]
    java = ok(library, "document.suggest", {"cv": "court", "offer": "développeuse Python conception de service"})
    assert java["items"] and all(row["relevance"] >= 25 and row["reason"] for row in java["items"])


def test_improve_changes_nothing_until_it_is_asked_to_apply_and_then_keeps_the_content_and_the_theme(
    library, monkeypatch
):
    root = library
    monkeypatch.setattr(rendering, "measure_cv", printer(base=70, per_mission=0))
    monkeypatch.setattr(rendering, "optimize_cv", search(root))
    before = (layout_of(root, "court"), ok(root, "document.get", {"cv": "court"}))
    preview = ok(root, "document.improve", {"cv": "court"})
    assert preview["applied"] is False and preview["verdict"] == "improved" and preview["invariants"] == "kept"
    assert (layout_of(root, "court"), ok(root, "document.get", {"cv": "court"})) == before
    applied = ok(root, "document.improve", {"cv": "court", "apply": True, "confirm": True})
    assert applied["applied"] and applied["added"] == [] and applied["removed"] == []
    assert layout_of(root, "court")[0]["densite"]["mode"] == "automatique"
    selection = ok(root, "document.get", {"cv": "court"})
    for key in ("selection", "sections", "hook", "title", "rewordings_detail"):
        assert selection[key] == before[1][key]  # the content is strictly the same
    for call in applied["undo"]:
        ok(root, call["op"], call["args"])
    assert layout_of(root, "court") == before[0]


def test_enrich_adds_what_fits_from_the_library_only_and_keeps_the_page(library, monkeypatch):
    root = library
    monkeypatch.setattr(rendering, "measure_cv", printer(base=55, per_mission=5, overflow_from=8))
    monkeypatch.setattr(rendering, "optimize_cv", search(root))
    items_before = ok(root, "items.list", {})["items"]
    answer = ok(root, "document.improve", {"cv": "court", "mode": "enrich", "offer": "Python", "apply": True})
    assert answer["applied"] and answer["added"] and answer["stopped"] in ("done", "max_iterations")
    assert answer["before"]["fill"]["graphique"] < answer["after"]["fill"]["graphique"] <= 100
    assert answer["after"]["pages"] == {"graphique": 1, "ats": 1}  # an overflowing round was retried smaller
    assert answer["invariants"] == "kept" and answer["regressions"] == []
    assert sum(len(ids) for ids in missions_of(root, "court").values()) > 2
    assert ok(root, "items.list", {})["items"] == items_before  # the library is never touched


def test_enrich_stops_when_adding_does_not_bring_the_cv_nearer_to_the_target(library, monkeypatch):
    root = library
    monkeypatch.setattr(rendering, "measure_cv", printer(base=60, per_mission=0))  # the fill never moves
    monkeypatch.setattr(rendering, "optimize_cv", search(root))
    before = missions_of(root, "court")
    answer = ok(root, "document.improve", {"cv": "court", "mode": "enrich", "apply": True})
    assert answer["stopped"] == "no_progress" and answer["added"] == []  # added, saw nothing, took it back
    assert missions_of(root, "court") == before


def test_a_result_worse_than_the_start_is_reported_and_never_written(library, monkeypatch):
    root = library
    prints = iter([88, 40])  # the start is on target, the "improved" CV prints much emptier: a regression

    def measure(*args, **more):
        rows = printer(base=next(prints), per_mission=0)(*args, **more)
        return rows

    monkeypatch.setattr(rendering, "measure_cv", measure)
    monkeypatch.setattr(rendering, "optimize_cv", search(root))
    before = layout_of(root, "court")
    answer = ok(root, "document.improve", {"cv": "court", "apply": True, "confirm": True})
    assert answer["verdict"] == "regression" and answer["applied"] is False and answer["regressions"]
    assert layout_of(root, "court") == before


def test_every_applied_improvement_has_a_backup_and_a_restore_that_puts_the_cv_back(library, monkeypatch):
    root = library
    monkeypatch.setattr(rendering, "measure_cv", printer(base=55, per_mission=5, overflow_from=8))
    monkeypatch.setattr(rendering, "optimize_cv", search(root))
    original = ok(root, "document.get", {"cv": "court"})
    original_missions = missions_of(root, "court")
    applied = ok(root, "document.improve", {"cv": "court", "mode": "enrich", "apply": True})
    assert (
        missions_of(root, "court") != original_missions
        and applied["backup"]
        and applied["restore"]["op"] == "document.restore"
    )
    listed = ok(root, "document.restore", {"cv": "court", "list_backups": True})["backups"]
    assert applied["backup"] in [row["backup"] for row in listed]
    asked = ask(root, "document.restore", {"cv": "court", "backup": applied["backup"]})["result"]
    assert asked["needs_confirmation"] and "apparence.densite" in asked["preview"]["changes"]
    assert ok(root, "document.get", {"cv": "court"}) != original  # nothing was replaced before the answer
    done = ok(root, "document.restore", applied["restore"]["args"])
    assert done["restored"] and done["replaced_state_backup"]
    assert missions_of(root, "court") == original_missions and layout_of(root, "court")[0] == {}
    fails(root, "document.restore", {"cv": "court", "backup": "../../etc"}, "not_found")  # only listed backups
    fails(root, "document.restore", {"cv": "nope"}, "not_found")


def test_a_library_that_changes_while_the_cv_is_improved_is_a_conflict_and_nothing_is_written(library, monkeypatch):
    root = library

    def search_and_edit(*_):
        ok(root, "profile.update", {"fields": {"localisation": "Brest"}})
        return found("auto", 1)

    monkeypatch.setattr(rendering, "measure_cv", printer(base=70, per_mission=0))
    monkeypatch.setattr(rendering, "optimize_cv", search_and_edit)
    before = layout_of(root, "court")
    fails(root, "document.improve", {"cv": "court", "apply": True, "confirm": True}, "conflict")
    assert layout_of(root, "court") == before


@pytest.mark.parametrize(
    "args",
    [
        {"lock": ["police"]},  # an unknown lock
        {"preserve_theme": False},  # improve never changes the look
        {"mode": "enrich", "preserve_content": True},  # enriching is adding content
        {"mode": "enrich", "lock": ["content"]},
        {"mode": "layout", "lock": ["layout"]},  # nothing is left to do
        {"max_iterations": 9},
        {"goal": "vite"},
        {"target_fill": 120},
    ],
)
def test_a_request_that_contradicts_itself_or_the_limits_is_refused_before_any_print(library, monkeypatch, args):
    seen = []
    monkeypatch.setattr(rendering, "measure_cv", printer(seen=seen))
    fails(library, "document.improve", {"cv": "court", **args}, "invalid_input")
    assert seen == []


def test_a_page_limit_lock_refuses_a_result_that_would_change_the_limit(library, monkeypatch):
    root = library
    ok(root, "document.set", {"cv": "complet", "max_pages": 2})
    monkeypatch.setattr(rendering, "measure_cv", printer(base=70, per_mission=0))
    monkeypatch.setattr(rendering, "optimize_cv", search(root))  # finds one page: it would lower the limit of two
    answer = ok(
        root,
        "document.improve",
        {"cv": "complet", "goal": "one_page", "lock": ["pages"], "apply": True, "confirm": True},
    )
    assert answer["verdict"] == "blocked_by_lock" and answer["applied"] is False
    assert layout_of(root, "complet")[1] == 2


def test_compare_tells_what_differs_in_the_layout_and_a_cv_against_its_backup(library, monkeypatch):
    root = library
    monkeypatch.setattr(rendering, "measure_cv", printer(base=55, per_mission=5, overflow_from=8))
    monkeypatch.setattr(rendering, "optimize_cv", search(root))
    ok(root, "appearance.set", {"cv": "complet", "values": {"densite": {"mode": "aere"}}})
    answer = ok(root, "document.compare", {"cv": "court", "with_cv": "complet", "layout_diff": True})
    changes = answer["layout_changes"]
    assert changes["spacing_pct"]["graphique"] == [100, 205] and changes["line_pct"]["ats"] == [100, 109]
    assert "font_pt" not in changes  # only what differs is told
    same = ok(root, "document.compare", {"cv": "court", "with_cv": "court", "layout_diff": True})
    assert same["layout_changes"] == "identiques"
    done = ok(root, "document.improve", {"cv": "court", "mode": "enrich", "apply": True})
    versus = ok(
        root, "document.compare", {"cv": "court", "with_backup": done["backup"], "layout_diff": True, "measure": True}
    )
    assert versus["second"].startswith("court@") and versus["layout_changes"] != "identiques"
    assert versus["measured"]["court"]["fill"]["graphique"] > versus["measured"][versus["second"]]["fill"]["graphique"]
    fails(root, "document.compare", {"cv": "court", "with_cv": "complet", "with_backup": "last"}, "invalid_input")


def test_the_ats_reading_order_flags_a_section_printed_out_of_order_but_not_a_title_repeated_in_the_header():
    context = {
        "sections": ["profil", "experiences", "projets"],
        "accroche": "Je construis des outils fiables et simples à maintenir.",
        "experiences": [{"poste": "Développeuse Rust", "entreprise": "Atelier Océan", "missions": []}],
        "projets": [{"nom": "Claminder", "description": "Gestionnaire de tâches avec API."}],
    }
    right = (
        "Développeuse Rust\nProfil Je construis des outils fiables et simples à maintenir.\n"
        "Expériences Développeuse Rust Atelier Océan\nProjets Claminder Gestionnaire de tâches avec API."
    )
    assert _order(context, right) == []  # the job title is also in the header: only the forward search counts
    swapped = (
        "Projets Claminder Gestionnaire de tâches avec API.\nProfil Je construis des outils fiables et simples à "
        "maintenir.\nExpériences Développeuse Rust Atelier Océan"
    )
    assert _order(context, swapped) == ["projets"]  # printed before the sections that should precede it


def test_a_print_engine_that_fails_makes_a_limitation_never_a_validated_export(library, monkeypatch):
    def broken(*_args, **_more):
        raise RuntimeError("the engine is gone")

    monkeypatch.setattr(rendering, "measure_cv", broken)
    answer = ok(library, "document.verify", {"cv": "court"})
    assert answer["validated"] is False and "n’a pas pu être vérifié" in answer["limitation"]
    assert {item["check"] for item in answer["not_checked"]} >= {"overlaps", "orphan_titles", "preview_matches_pdf"}


def failed_prints(reason, message="Le moteur de rendu a échoué."):
    """A print that could not be made (the engine is blocked, too slow, broken): rows with no measure and a `reason`."""

    def measure(_root, _cv_id, _profile, _cv, formats=None, **_more):
        return {
            fmt: {"measure": None, "ok": False, "message": message, "reason": reason}
            for fmt in formats or model.FORMATS
        }

    return measure


REASONS = [
    ("render_engine_unavailable", "unavailable", "render_unavailable"),
    ("timeout", "timeout", "timeout"),
    ("render_failed", "failed", "measurement_failed"),
]


@pytest.mark.parametrize(("reason", "status", "_verdict"), REASONS)
def test_a_print_that_cannot_be_made_leaves_the_layout_unknown_never_empty_or_full(
    library, monkeypatch, reason, status, _verdict
):
    monkeypatch.setattr(rendering, "measure_cv", failed_prints(reason))
    answer = ok(library, "document.diagnose", {"cv": "court", "detail": "full"})
    assert answer["measured"] and answer["measurement_status"] == status
    assert answer["measurement"]["graphique"] == {"measurement_status": status, "reason": reason}
    assert answer["fill"] == {"graphique": None, "ats": None} and answer["pages"] == {"graphique": None, "ats": None}
    found_ids = {issue["id"]: issue for issue in answer["issues"]}
    assert "layout.unprintable" not in found_ids and "layout.underfilled" not in found_ids
    assert (
        found_ids["measure.unavailable"]["severity"] == "suggestion" and found_ids["measure.unavailable"]["retryable"]
    )
    assert all("la page est pleine" not in issue["message"] for issue in answer["issues"])  # nothing is claimed
    assert answer["font_pt"]["graphique"] > 7 and answer["font_source"]["graphique"] == "configured"
    assert any(issue["id"].startswith("content.") for issue in answer["issues"])  # the content is judged all the same


@pytest.mark.parametrize(("reason", "_status", "verdict"), REASONS)
@pytest.mark.parametrize("mode", ["layout", "enrich", "full"])
def test_improving_without_a_print_says_why_and_changes_nothing(library, monkeypatch, reason, _status, verdict, mode):
    monkeypatch.setattr(rendering, "measure_cv", failed_prints(reason))
    before = ok(library, "document.get", {"cv": "court"})
    answer = ok(
        library, "document.improve", {"cv": "court", "mode": mode, "apply": True, "confirm": True, "offer": "Python"}
    )
    assert answer["ok"] is False and answer["verdict"] == verdict != "not_fitting"
    assert answer["applied"] is False and answer["retryable"] is True
    assert answer["content_modified"] is False and answer["layout_modified"] is False
    assert "diagnose_content" in answer["available_actions"] and answer["removed"] == [] and answer["added"] == []
    assert ok(library, "document.get", {"cv": "court"}) == before  # not rewritten, no backup made


def test_a_cv_with_nothing_to_print_is_told_so_and_is_not_laid_out(library, monkeypatch):
    seen = []
    monkeypatch.setattr(rendering, "measure_cv", printer(seen=seen))
    ok(library, "document.create", {"name": "Vide", "select": "none"})
    answer = ok(library, "document.diagnose", {"cv": "vide", "detail": "full"})
    by_id = {issue["id"]: issue for issue in answer["issues"]}
    assert "ne contient pas encore suffisamment" in by_id["content.empty"]["message"]
    assert "layout.underfilled" not in by_id and "layout.tight" not in by_id
    printed = len(seen)
    improved = ok(library, "document.improve", {"cv": "vide", "mode": "enrich", "apply": True, "confirm": True})
    assert len(seen) == printed  # no print is made for a CV with nothing in it
    assert improved["verdict"] == "insufficient_content" and improved["applied"] is False and not improved["retryable"]


@pytest.mark.slow
def test_verify_reads_the_real_pdf_and_render_gives_a_picture_of_it(library, qt_app, tmp_path):
    root = library
    answer = ok(root, "document.verify", {"cv": "complet"})
    assert answer["validated"], answer
    for fmt in ("graphique", "ats"):
        row = answer["formats"][fmt]
        assert row["pages"] == 1 and row["size_mm"] == [210, 297] and row["text_chars"] > 200
        assert row["fidelity"]["expected"] == row["fidelity"]["found"] > 5  # every selected text is in the file
        assert row["checklist"]["overlap"] == row["checklist"]["header_cut"] == "passed"  # measured, not assumed
        assert row["checklist"]["orphan_titles"] == "not_performed" and not row["advice"]
    assert {item["check"] for item in answer["not_checked"]} == {
        "orphan_titles",
        "lone_lines",
        "footer_position",
        "preview_matches_pdf",
    }
    assert answer["formats"]["ats"]["reading_order"] == "ok" and answer["formats"]["ats"]["pictures"]["in_pdf"] == 0
    shots = ok(root, "document.render", {"cv": "complet", "pages": [1, 3], "width": 500}, allow_dirs=[str(tmp_path)])
    assert [image["page"] for image in shots["images"]] == [1]  # a page the CV does not have is left out, not invented
    from PySide6.QtGui import QImage

    picture = QImage(shots["images"][0]["file"])
    assert picture.width() == 500 and picture.height() > 400
    fails(root, "document.render", {"cv": "complet", "pages": [0]}, "invalid_input")


def test_the_empty_viewer_with_its_scrollbar_is_not_taken_for_a_page(qt_app):
    from PySide6.QtGui import QColor, QImage, QPainter

    from seav.api import rendering

    empty = QImage(300, 400, QImage.Format.Format_RGB32)
    empty.fill(QColor("#282828"))
    painter = QPainter(empty)
    painter.fillRect(286, 0, 14, 400, QColor("#808080"))  # the scrollbar of the viewer
    painter.end()
    assert rendering.unpainted(empty)
    page = QImage(empty)
    painter = QPainter(page)
    painter.fillRect(40, 60, 120, 20, QColor("#ffffff"))  # some text
    painter.end()
    assert not rendering.unpainted(page)


@pytest.mark.slow
def test_each_page_asked_for_gets_its_own_picture(tmp_path, qt_app):
    """The viewer keeps painting the page it showed until the next one is drawn: a picture of page 2 must never be page 1."""
    from PIL import Image, ImageDraw
    from PySide6.QtGui import QImage

    from seav.api import rendering

    pdf = tmp_path / "deux-pages.pdf"
    pages = [Image.new("RGB", (595, 842), color) for color in ("#c0392b", "#2471a3")]
    for page in pages:
        ImageDraw.Draw(page).rectangle((60, 60, 400, 90), fill="#ffffff")  # "text": a CV page is never one flat colour
    pages[0].save(pdf, save_all=True, append_images=pages[1:])
    images = rendering.render_pages(pdf, [1, 2], tmp_path, "cv", width=300)
    first, second = (QImage(image["file"]) for image in images)
    assert first != second
    assert first.pixelColor(150, 200).red() > 150 > first.pixelColor(150, 200).blue()  # page 1 is the red one
    assert second.pixelColor(150, 200).blue() > 150 > second.pixelColor(150, 200).red()  # page 2 the blue one


@pytest.mark.slow
def test_a_real_improvement_holds_the_page_and_grows_the_text_before_the_gaps(library, qt_app):
    root = library
    answer = ok(root, "document.improve", {"cv": "complet", "goal": "one_page", "apply": True, "confirm": True})
    assert answer["verdict"] == "improved" and answer["after"]["pages"] == {"graphique": 1, "ats": 1}
    assert all(
        a >= b for a, b in zip(answer["after"]["font_pt"].values(), answer["before"]["font_pt"].values(), strict=True)
    )
    assert max(answer["after"]["spacing_pct"].values()) <= 160  # the typographic ladder: no doubled gaps
    assert density.target_of(layout_of(root, "complet")[0]["densite"]) == 90
    verified = ok(root, "document.verify", {"cv": "complet"})
    assert verified["validated"]
