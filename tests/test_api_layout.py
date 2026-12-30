"""The layout operations of the API (ADR 0021): what a CV leaves out of the library, two CVs side by side, how full a
page is (a real print), and the optimisation of the layout that never touches a word (offscreen, no window)."""

from __future__ import annotations

import ctypes
import json
import subprocess
import sys
from ctypes import wintypes

import pytest

from seav import density
from seav.api import agent, rendering

DATA = {
    "nom": "Camille Test",
    "email": "camille@example.org",
    "experiences": [
        {
            "poste": "Développeuse backend",
            "entreprise": "Atelier Océan",
            "periode": "2022 – 2026",
            "affichage": "missions",
            "missions": [f"Mission numéro {n} : conception d'un service Python." for n in range(1, 8)],
        },
        {
            "poste": "Graphiste",
            "entreprise": "Studio Pixel",
            "periode": "2018 – 2022",
            "affichage": "missions",
            "missions": ["Création d'affiches pour des festivals."],
        },
    ],
    "competences": [{"titre": "Langages", "elements": ["Python", "SQL", "Rust"]}],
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


@pytest.fixture
def library(blank_workspace):
    """A library with two experiences (seven missions in the first), and two CVs: a short one and a complete one."""
    root = blank_workspace
    ok(root, "import.apply", {"data": DATA, "user_confirmed": True})
    experiences = ok(root, "items.list", {"kinds": ["experience"]})["items"]
    first, second = experiences[0], experiences[1]
    ok(root, "document.create", {"name": "Court", "select": "none"})
    ok(
        root,
        "document.select",
        {"cv": "court", "experiences": [{"id": first["id"], "missions": [m["id"] for m in first["missions"][:2]]}]},
    )
    ok(root, "document.create", {"name": "Complet", "select": "all"})
    return root, first, second


def test_unused_counts_and_lists_what_the_cv_leaves_out(library):
    root, first, second = library
    answer = ok(root, "document.unused", {"cv": "court", "format": "graphique"})
    rubric = next(row for row in answer["counters"] if row["rubric"] == "experiences")
    assert (rubric["chosen"], rubric["total"]) == (1, 2)
    assert rubric["parts"][0]["part"] == "missions" and (rubric["parts"][0]["chosen"], rubric["parts"][0]["total"]) == (
        2,
        7,
    )
    left = answer["unused"]["experiences"]
    assert [item["id"] for item in left["items"]] == [second["id"]]  # the whole experience left out
    assert sum(len(group) for group in left["inside"].values()) == 5  # and the five missions left out of the first
    assert ok(root, "document.unused", {"cv": "complet"})["unused"] == {}  # nothing left out of a complete CV
    assert ok(root, "document.unused", {"cv": "court", "limit": 1})["unused"]["experiences"]["more_inside"] == 4


def test_compare_says_what_only_one_of_two_cvs_prints(library):
    root, first, second = library
    answer = ok(root, "document.compare", {"cv": "court", "with_cv": "complet"})
    experiences = answer["rubrics"]["experiences"]
    assert not experiences["only_first"] and experiences["both"] >= 2 and experiences["only_second"]
    assert (
        ok(root, "document.compare", {"cv": "court", "with_cv": "court"})["rubrics"]["experiences"]["only_first"] == []
    )
    fails(root, "document.compare", {"cv": "court", "with_cv": "nope"}, "not_found")
    fails(root, "document.compare", {"cv": "court"}, "invalid_input")  # the other CV is missing


def test_the_density_and_the_page_breaks_are_checked_like_any_look(library):
    root, *_ = library
    ok(
        root,
        "appearance.set",
        {"cv": "court", "values": {"densite": {"mode": "personnalise", "perso": {"interligne": 110}}}},
    )
    error = fails(
        root, "appearance.set", {"cv": "court", "values": {"densite": {"perso": {"interligne": 50}}}}, "invalid_input"
    )
    assert "Interligne" in error["message"] and "85" in error["message"]
    stored = ok(root, "appearance.get", {"cv": "court"})
    assert stored["set"]["densite"]["perso"]["interligne"] == 110  # the refused value changed nothing
    fails(root, "appearance.set", {"cv": "court", "values": {"pagination": {"sauts": ["gossip"]}}}, "invalid_input")
    ok(root, "appearance.set", {"cv": "court", "values": {"densite": {"cible": 95, "niveau": 2.25}}})
    stored = ok(root, "appearance.get", {"cv": "court"})
    assert (
        stored["set"]["densite"]["cible"] == 95 and stored["set"]["densite"]["niveau"] == 2.25
    )  # aim and a fractional rung
    assert "cible" in stored["options"]["densite"] and "auto" in stored["options"]["densite"]["objectif"]
    assert (
        "98"
        in fails(root, "appearance.set", {"cv": "court", "values": {"densite": {"cible": 120}}}, "invalid_input")[
            "message"
        ]
    )


def test_optimize_asks_before_it_replaces_a_density_set_by_hand(library):
    root, *_ = library
    ok(
        root,
        "appearance.set",
        {"cv": "court", "values": {"densite": {"mode": "personnalise", "perso": {"interligne": 110}}}},
    )
    before = ok(root, "status.get")["revision"]
    answer = ask(root, "document.optimize", {"cv": "court"})
    assert answer["ok"] and answer["result"]["needs_confirmation"] and not answer["result"]["done"], answer
    assert ok(root, "status.get")["revision"] == before  # nothing was printed, nothing changed
    fails(root, "document.optimize", {"cv": "court", "goal": "tout_effacer"}, "invalid_input")
    fails(root, "document.optimize", {"cv": "court", "formats": ["word"]}, "invalid_input")


def found(goal, pages):
    """What the search would have found (the print itself is not under test here)."""
    return density.Outcome(goal=goal, ok=True, rung=2, pages_wanted=pages, before={}, after={}, message="")


def _layout(root, cv):
    return ok(root, "appearance.get", {"cv": cv})["set"], ok(root, "document.get", {"cv": cv})["max_pages"]


def test_undo_puts_back_the_density_and_the_page_limit_exactly(library, monkeypatch):
    root, *_ = library
    ok(root, "document.set", {"cv": "complet", "max_pages": 2})
    ok(root, "appearance.set", {"cv": "complet", "values": {"densite": {"mode": "compact"}}})
    monkeypatch.setattr(rendering, "optimize_cv", lambda *_: found("une_page", 1))
    before = _layout(root, "complet")
    result = ok(root, "document.optimize", {"cv": "complet", "confirm": True})
    assert result["applied"] and _layout(root, "complet") != before
    for call in result["undo"]:
        ok(root, call["op"], call["args"])
    assert _layout(root, "complet") == before  # the hand-chosen density and the two pages are back


def test_the_ats_rung_is_saved_next_to_the_graphic_one_and_undone_with_it(library, monkeypatch):
    root, *_ = library

    def search(_root, _id, _profile, _cv, goal, *_):
        outcome = found(goal, 1)
        outcome.rung, outcome.rung_ats = 3.5, 1.25  # each format has the rung it needs
        return outcome

    monkeypatch.setattr(rendering, "optimize_cv", search)
    result = ok(root, "document.optimize", {"cv": "court", "confirm": True})
    assert result["rung"] == 3.5 and result["rung_ats"] == 1.25
    assert _layout(root, "court")[0]["densite"]["niveau_ats"] == 1.25
    effective = ok(root, "appearance.get", {"cv": "court"})["effective"]["densite"]
    assert effective == density.effective(density.automatic("une_page", 3.5, None, None, ats_rung=1.25))
    saved = ok(root, "document.get", {"cv": "court"})
    assert saved["max_pages"] == 1
    for call in result["undo"]:
        ok(root, call["op"], call["args"])
    assert "densite" not in _layout(root, "court")[0]  # the ATS rung goes with the graphic one


def test_optimize_asks_before_it_replaces_what_a_person_chose(library, monkeypatch):
    root, *_ = library
    monkeypatch.setattr(
        rendering, "optimize_cv", lambda _r, _i, _p, _c, goal, *_: found(goal, 1 if goal == "une_page" else 2)
    )
    ok(root, "document.set", {"cv": "complet", "max_pages": 2})
    asked = ask(root, "document.optimize", {"cv": "complet"})["result"]  # one page: the limit of two would be lowered
    assert asked["needs_confirmation"] and "2 pages" in asked["message"]
    assert _layout(root, "complet")[1] == 2
    assert ok(root, "document.optimize", {"cv": "complet", "goal": "libre"})["applied"]  # only raises: no question
    ok(root, "appearance.set", {"cv": "complet", "values": {"densite": {"mode": "aere"}}})
    assert ask(root, "document.optimize", {"cv": "complet", "goal": "libre"})["result"]["needs_confirmation"]


def test_the_fill_asked_and_the_reading_priority_reach_the_search_and_the_advice_is_offered_not_applied(
    library, monkeypatch
):
    root, *_ = library
    seen = {}

    def search(_root, _id, _profile, _cv, goal, formats, target, classic):
        seen.update(goal=goal, target=target, classic=classic, formats=list(formats))
        outcome = found(goal, 1)
        outcome.cible = target or 90
        outcome.after = {"graphique": {"remaining_mm": 90, "fill_pct": 62}}
        return outcome

    monkeypatch.setattr(rendering, "optimize_cv", search)
    before = ok(root, "document.get", {"cv": "court"})
    answer = ok(
        root,
        "document.optimize",
        {"cv": "court", "target_fill": 92, "priority": "espaces", "advice": True, "apply": False},
    )
    assert seen == {"goal": "une_page", "target": 92, "classic": True, "formats": ["graphique", "ats"]}
    assert answer["target_fill"] == 92 and "warning" not in answer  # both formats asked: nothing is left unmeasured
    one = ok(root, "document.optimize", {"cv": "court", "formats": ["graphique"], "apply": False})
    assert seen["formats"] == ["graphique"] and "ats" in one["warning"] and "document.fill" in one["warning"]
    advice = answer["advice"]["graphique"]
    assert advice["candidates"] and advice["select"]["mode"] == "add"  # what the library could add, ready to send
    assert ok(root, "document.get", {"cv": "court"}) == before  # offered, never added
    first = advice["candidates"][0]
    assert first["part"] == "missions"  # the missions of what the CV prints come first
    inside = ok(root, "document.unused", {"cv": "court"})["unused"]["experiences"]["inside"]
    assert first["id"] in {m["id"] for group in inside.values() for m in group}
    ok(root, "document.select", {"cv": "court", **advice["select"]})  # the person agrees: exactly these are added
    inside = ok(root, "document.unused", {"cv": "court"})["unused"].get("experiences", {}).get("inside", {})
    assert first["id"] not in {m["id"] for group in inside.values() for m in group}
    fails(root, "document.optimize", {"cv": "court", "target_fill": 120}, "invalid_input")
    fails(root, "document.optimize", {"cv": "court", "priority": "vitesse"}, "invalid_input")


def test_a_change_of_the_library_during_the_search_is_a_conflict(library, monkeypatch):
    root, *_ = library

    def search(*_):
        ok(root, "profile.update", {"fields": {"localisation": "Brest"}})  # someone else writes while it prints
        return found("libre", 1)

    monkeypatch.setattr(rendering, "optimize_cv", search)
    fails(root, "document.optimize", {"cv": "complet", "goal": "libre"}, "conflict")
    assert "densite" not in _layout(root, "complet")[0]


@pytest.mark.slow
def test_fill_measures_a_real_print_and_optimize_changes_the_layout_only(library, qt_app):
    root, first, _ = library
    answer = ok(
        root, "document.fill", {"cv": "complet", "formats": ["graphique", "ats"], "verify": True, "advice": True}
    )
    for fmt in ("graphique", "ats"):
        row = answer["formats"][fmt]
        assert row["printable"] and row["pages"] >= 1 and 0 < row["fill_pct"] <= 100 and row["words"] > 30
        assert (
            row["fidelity"]["found"] == row["fidelity"]["expected"] and "missing" not in row["fidelity"]
        )  # all printed
    short = ok(root, "document.fill", {"cv": "court", "advice": True})["formats"]["graphique"]
    assert short["level"] == "spacieux" and short["advice"]["candidates"]  # room left, and what could use it

    before = ok(root, "document.get", {"cv": "court"})
    dry = ok(root, "document.optimize", {"cv": "court", "goal": "libre"}, dry_run=True)
    assert dry["applied"] is False
    result = ok(root, "document.optimize", {"cv": "court", "goal": "libre"})
    assert result["ok"] and result["applied"] and result["undo"][0]["op"] == "appearance.reset" and result["backup"]
    after = ok(root, "document.get", {"cv": "court"})
    assert after["selection"] == before["selection"] and after["rewordings"] == before["rewordings"]  # no word moved
    assert ok(root, "appearance.get", {"cv": "court"})["set"]["densite"]["mode"] == "automatique"


@pytest.mark.slow
def test_an_optimisation_that_cannot_fit_says_so_and_writes_nothing(blank_workspace, qt_app):
    root = blank_workspace
    heavy = {
        "nom": "Camille Test",
        "email": "camille@example.org",
        "experiences": [
            {
                "poste": f"Poste {n}",
                "entreprise": f"Entreprise {n}",
                "periode": "2020 – 2024",
                "affichage": "missions",
                "missions": [
                    f"Mission {n}.{m} : conception, développement et mise en production d'un service."
                    for m in range(25)
                ],
            }
            for n in range(1, 4)
        ],
    }
    ok(root, "import.apply", {"data": heavy, "user_confirmed": True})
    ok(root, "document.create", {"name": "Dense", "select": "all", "max_pages": 1})
    before = ok(root, "document.get", {"cv": "dense"})
    result = ok(root, "document.optimize", {"cv": "dense", "goal": "une_page", "formats": ["ats"]})
    assert result["ok"] is False and result["applied"] is False
    assert result["suggestions"] and "page" in result["message"].lower()
    after = ok(root, "document.get", {"cv": "dense"})
    assert (after["selection"], after["max_pages"], after["appearance"]) == (
        before["selection"],
        before["max_pages"],
        before["appearance"],
    )  # not a word, not a limit, not a density changed
    two = ok(root, "document.optimize", {"cv": "dense", "goal": "deux_pages", "formats": ["ats"]})
    assert two["ok"] and two["pages"] == 2 and ok(root, "document.get", {"cv": "dense"})["max_pages"] == 2


@pytest.mark.slow
def test_a_failing_engine_is_not_reported_as_a_fault_of_the_cv(library, qt_app, monkeypatch):
    from PySide6.QtCore import QTimer

    from seav import pdf_engine

    root, *_ = library

    def answering(message):
        def render(self, html, pdf):
            QTimer.singleShot(0, lambda: self.finished.emit(False, message))

        return render

    monkeypatch.setattr(pdf_engine.PdfRenderer, "render", answering(pdf_engine.MESSAGE_TIMEOUT))
    error = fails(root, "export.pdf", {"cv": "court"}, "internal")  # the engine: the same call can be repeated
    assert "trop de temps" in error["message"] and error["details"]["cv"] == "court"
    monkeypatch.setattr(pdf_engine.PdfRenderer, "render", answering(pdf_engine.MESSAGE_CLIPPED))
    fails(root, "export.pdf", {"cv": "court"}, "invalid_input")  # the CV: something to change


def test_a_density_is_saved_with_the_cv_and_a_manual_choice_replaces_the_automatic_one(library):
    root, *_ = library
    ok(
        root,
        "appearance.set",
        {"cv": "court", "values": {"densite": {"mode": "automatique", "objectif": "deux_pages", "niveau": 2}}},
    )
    saved = ok(root, "appearance.get", {"cv": "court"})  # read again from the disk
    assert saved["set"]["densite"] == {"mode": "automatique", "objectif": "deux_pages", "niveau": 2}
    assert saved["effective"]["densite"]["missions"] > 100  # two rungs of room between the missions
    ok(
        root,
        "appearance.set",
        {"cv": "court", "values": {"densite": {"mode": "personnalise", "perso": {"interligne": 105}}}},
    )
    by_hand = ok(root, "appearance.get", {"cv": "court"})
    assert by_hand["set"]["densite"]["mode"] == "personnalise" and by_hand["effective"]["densite"]["interligne"] == 105
    assert by_hand["effective"]["densite"]["missions"] == 100  # the automatic rungs are gone with the mode
    ok(root, "appearance.reset", {"cv": "court", "parts": ["densite"]})
    assert "densite" not in ok(root, "appearance.get", {"cv": "court"})["set"]


@pytest.mark.slow
def test_each_density_level_fills_more_of_the_page_than_the_one_before(library, qt_app):
    root, *_ = library
    shares = []
    for mode in ("compact", "equilibre", "aere"):
        ok(root, "appearance.set", {"cv": "complet", "values": {"densite": {"mode": mode}}})
        row = ok(root, "document.fill", {"cv": "complet", "formats": ["graphique"]})["formats"]["graphique"]
        assert row["printable"] and row["pages"] == 1
        shares.append(row["fill_pct"])
    assert shares == sorted(set(shares)) and shares[-1] - shares[0] >= 5, shares  # a real, monotone difference


@pytest.mark.slow
def test_the_state_before_an_optimisation_is_judged_by_the_limit_the_cv_has(blank_workspace, qt_app):
    root = blank_workspace
    data = {
        "nom": "Camille Test",
        "experiences": [
            {
                "poste": "Poste",
                "entreprise": "Entreprise",
                "periode": "2020 – 2024",
                "affichage": "missions",
                "missions": [
                    f"Mission {m} : conception, développement et mise en production d'un service." for m in range(60)
                ],
            }
        ],
    }
    ok(root, "import.apply", {"data": data, "user_confirmed": True})
    ok(root, "document.create", {"name": "Deux", "select": "all", "max_pages": 2})
    result = ok(root, "document.optimize", {"cv": "deux", "goal": "deux_pages", "formats": ["ats"], "apply": False})
    before = result["before"]["ats"]
    assert (
        (before["pages"], before["max_pages"]) == (2, 2)
        and before["level"] != "depasse"
        and not any("demandée" in note for note in before.get("notes", []))
    )


def _in_a_job_without_desktops(code: str) -> str:
    """Run `code` in a new Python whose Job forbids creating desktops (UILIMIT_DESKTOP), as in a sandbox of automation
    tools: the circumstance in which Qt WebEngine used to abort with the exit code 0x80000003."""
    kernel, ntdll = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("ntdll")
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job, limit = kernel.CreateJobObjectW(None, None), wintypes.DWORD(0x40)
    assert kernel.SetInformationJobObject(job, 4, ctypes.byref(limit), ctypes.sizeof(limit))
    child = subprocess.Popen(
        [sys.executable, "-c", code],
        creationflags=0x4,  # suspended: it joins the Job before it runs
        stdout=subprocess.PIPE,
        text=True,
    )
    if not kernel.AssignProcessToJobObject(job, int(child._handle)):  # type: ignore[attr-defined]
        child.kill()  # the test itself runs in a Job that does not allow another one
        pytest.skip("Jobs imbriqués refusés : la suite tourne déjà dans un Job restreint.")
    ntdll.NtResumeProcess(wintypes.HANDLE(int(child._handle)))  # type: ignore[attr-defined]
    out, _ = child.communicate(timeout=120)
    kernel.CloseHandle(job)
    return out


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Jobs")
def test_a_sandbox_without_desktops_gets_an_error_not_an_aborted_process(library):
    root, *_ = library
    call = {"api": 1, "op": "export.pdf", "args": {"cv": "court"}}
    code = f"import json; from seav.api import agent; print(json.dumps(agent.handle({call!r}, {str(root)!r})))"
    answer = json.loads(_in_a_job_without_desktops(code).strip().splitlines()[-1])  # no answer = the process aborted
    assert not answer["ok"] and answer["error"]["code"] == "internal"
    assert (
        "0x80000003" in answer["error"]["message"]
        and "ne désactive jamais ses protections" in answer["error"]["message"]
    )
