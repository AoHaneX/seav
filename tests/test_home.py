"""The Accueil page (offscreen): greeting, actions, recent CVs, what to check, progress ring and one card per step."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from seav import home, progress
from seav.home import Attention, HomePage, RecentCv

STEPS = [
    progress.Step(
        "identite", "Mes coordonnées", True, "Votre nom et vos contacts sont renseignés.", "profil", "identite"
    ),
    progress.Step("accroche", "Ma phrase d’accroche", False, "Écrivez la phrase qui ouvre votre CV.", "cvs", "web"),
    progress.Step("competences", "Mes compétences", False, "Ajoutez au moins 3 compétences.", "profil", "competences"),
    progress.Step("export", "Prêt pour l’export final", False, "Aucune information à confirmer.", "exports", None),
]


@pytest.fixture
def page(qt_app):
    widget = HomePage()
    widget.set_state("Camille Martin", STEPS, has_pdf=False)
    yield widget
    widget.close()


def test_the_greeting_uses_the_first_name_or_welcomes_in_general_terms():
    assert home.greeting("Camille Martin") == "Bonjour Camille !"
    assert home.greeting("  ") == f"Bienvenue dans {home.theme.APP_NAME} !" == home.greeting("")


def test_the_page_shows_the_progress_and_one_card_per_step(page):
    assert page.title.text() == "Bonjour Camille !"
    assert page.ring.percent == 25 and page.ring.value.text() == "25 %"
    assert page.ring.accessibleName() == "Progression du profil : 25 %"
    assert page.progress_text.text() == "1 étape sur 4 : il en reste 3."
    assert [card.step.key for card in page.cards] == [step.key for step in STEPS]
    done, todo = page.cards[0], page.cards[1]
    assert done.property("done") is True and todo.property("done") is False
    assert (
        done.accessibleName() == "Mes coordonnées : fait" and todo.accessibleName() == "Ma phrase d’accroche : à faire"
    )
    assert todo.accessibleDescription() == "Écrivez la phrase qui ouvre votre CV."
    texts = [label.text() for label in todo.findChildren(QLabel)]
    assert "Ma phrase d’accroche" in texts and "Écrivez la phrase qui ouvre votre CV." in texts


def test_a_card_leads_to_its_space_and_section(page):
    chosen = []
    page.go.connect(lambda space, section: chosen.append((space, section)))

    for card in page.cards:
        card.click()

    assert chosen == [("profil", "identite"), ("cvs", "web"), ("profil", "competences"), ("exports", "")]


def test_a_card_is_reached_and_pressed_with_the_keyboard(page):
    page.show()
    chosen = []
    page.go.connect(lambda space, section: chosen.append((space, section)))
    card = page.cards[2]
    card.setFocus()
    assert page.focusWidget() is card and card.focusPolicy() != Qt.FocusPolicy.NoFocus
    QTest.keyClick(card, Qt.Key.Key_Space)
    assert chosen == [("profil", "competences")]


def test_the_two_shortcuts_ask_the_window(page):
    asked = []
    page.preview_requested.connect(lambda: asked.append("apercu"))
    page.export_requested.connect(lambda: asked.append("export"))

    page.preview_button.click()
    page.export_button.click()

    assert asked == ["apercu", "export"]
    assert page.export_button.text() == "Créer mon premier PDF"
    page.set_state("Camille Martin", STEPS, has_pdf=True)
    assert page.export_button.text() == "Exporter mes PDF"


def test_a_new_user_is_welcomed_and_a_complete_profile_is_told(page):
    page.set_state("", [progress.Step(s.key, s.title, False, s.hint, s.space, s.section) for s in STEPS], False)
    assert page.title.text().startswith("Bienvenue") and page.subtitle.text() == home.FIRST_VISIT
    assert page.ring.value.text() == "0 %"
    page.set_state("Camille", [progress.Step(s.key, s.title, True, s.hint, s.space, s.section) for s in STEPS], True)
    assert page.subtitle.text() == home.COMPLETE and page.progress_text.text() == home.COMPLETE
    assert page.ring.value.text() == "100 %"


def test_the_cards_use_two_columns_when_wide_and_one_when_narrow(page):
    page.resize(1000, 700)
    page.show()
    QTest.qWait(50)
    columns = {page.grid.getItemPosition(page.grid.indexOf(card))[1] for card in page.cards}
    assert columns == {0, 1}
    page.resize(620, 700)
    QTest.qWait(50)
    assert {page.grid.getItemPosition(page.grid.indexOf(card))[1] for card in page.cards} == {0}
    assert all(
        card.height() >= card.layout().totalHeightForWidth(card.width()) for card in page.cards
    )  # no clipped text


def test_the_mascot_stays_on_the_page(page):
    names = [label.accessibleName() for label in page.findChildren(QLabel)]
    assert "Mascotte" in names


RECENT = [
    RecentCv("web", "Développeur web", "Français · modifié il y a 2 jours", "IA"),
    RecentCv("data", "Data analyst", "Anglais · modifié hier"),
    RecentCv("ops", "Ops", "Français · modifié aujourd’hui", "Unique"),
    RecentCv("design", "Design", "Français · modifié le 3 mars"),
    RecentCv("old", "Ancien CV", "Français · modifié en 2024"),
]


def test_recent_cvs_are_four_at_most_and_open_by_id(page):
    opened = []
    page.cv_open_requested.connect(opened.append)

    page.set_recent(RECENT)

    assert [row.entry.cv_id for row in page.recent_rows] == ["web", "data", "ops", "design"]
    assert page.recent_rows[0].accessibleName() == "Ouvrir le CV Développeur web"
    assert [label.text() for label in page.recent_rows[0].findChildren(QLabel) if label.objectName() == "badge"] == [
        "IA"
    ]
    assert not page.recent_rows[1].findChildren(QLabel, "badge")
    page.recent_rows[2].click()
    page.recent_rows[0].click()
    assert opened == ["ops", "web"]


def test_no_recent_cv_says_so_and_offers_to_create_one(page):
    page.show()
    asked = []
    page.new_cv_requested.connect(lambda: asked.append("new"))
    assert page.recent_empty.isVisibleTo(page)  # nothing was set yet

    page.set_recent(RECENT)
    assert not page.recent_empty.isVisibleTo(page) and len(page.recent_rows) == 4
    page.set_recent([])
    assert page.recent_empty.isVisibleTo(page) and page.recent_rows == []
    assert page.new_cv_button.text() == "Créer un CV"
    page.new_cv_button.click()
    assert asked == ["new"]


def test_attention_lines_lead_to_their_target(page):
    page.show()
    asked = []
    page.attention_requested.connect(asked.append)
    assert not page.attention_card.toggle.isChecked() and page.attention_calm.isVisibleTo(page)

    page.set_attention(
        [
            Attention("3 éléments à confirmer", "confirmations", 3),
            Attention("Aucune traduction à vérifier", "translations", 0),  # nothing to check: left out
            Attention("1 CV sans traduction à jour", "translations", 1),
        ]
    )

    assert page.attention_card.toggle.isChecked() and not page.attention_calm.isVisibleTo(page)
    assert [button.accessibleName() for button in page.attention_buttons] == [
        "Voir : 3 éléments à confirmer",
        "Voir : 1 CV sans traduction à jour",
    ]
    for button in page.attention_buttons[::-1]:
        button.click()
    assert asked == ["translations", "confirmations"]


def test_nothing_to_check_folds_the_card_and_reassures(page):
    page.show()
    page.set_attention([Attention("2 éléments d’exemple", "examples", 2)])
    assert page.attention_card.toggle.isChecked()

    page.set_attention([])
    assert not page.attention_card.toggle.isChecked()
    assert page.attention_calm.text() == "Rien ne demande votre attention." and page.attention_calm.isVisibleTo(page)
    assert page.attention_buttons == []

    page.attention_card.toggle.setChecked(True)  # a fold made by the user is kept by the next refresh
    page.set_attention([])
    assert page.attention_card.toggle.isChecked()


def test_the_cards_take_as_many_columns_as_the_width_allows(page):
    page.set_recent(RECENT)
    page.set_attention([Attention("3 éléments à confirmer", "confirmations", 3)])
    for width, columns in ((620, 1), (1000, 2), (1500, 3), (2400, 3)):
        page.resize(width, 900)
        page.show()
        QTest.qWait(50)
        assert page.board.columns == columns
        left = {round(card.mapTo(page, card.rect().topLeft()).x(), -1) for card in (page.hero, page.recent_card)}
        assert (len(left) == 2) == (columns > 1)  # side by side, or one above the other
        for row in (*page.recent_rows, *page.cards):
            assert row.height() >= row.layout().totalHeightForWidth(row.width())  # no clipped text
        assert page.hero.width() <= page.width() and page.steps_card.width() <= page.width()  # nothing cut on the right


def test_the_buttons_are_listed_in_reading_order(page):
    page.set_recent(RECENT[:2])
    page.set_attention([Attention("3 éléments à confirmer", "confirmations", 3)])

    page.show()
    buttons = page.focus_widgets()
    names = [button.accessibleName() or button.text() for button in buttons if button.isVisible()]

    assert {page.cleanup_button, page.cleanup_later} <= set(buttons)  # listed while the notice is hidden too
    assert names[:3] == ["Voir mon CV", "Remplir avec une IA", "Créer mon premier PDF"]
    assert names[3:8] == [
        "CV récents",
        "Ouvrir le CV Développeur web",
        "Ouvrir le CV Data analyst",
        "À vérifier",
        "Voir : 3 éléments à confirmer",
    ]
    assert names[8] == "Mon CV pas à pas" and names[9:] == [card.accessibleName() for card in page.cards]


def test_the_window_feeds_the_home_page_and_routes_its_requests(qt_app, workspace):
    from types import SimpleNamespace

    from seav.window import PREVIEW, MainWindow

    win = MainWindow()
    win._box = lambda icon, title, text: SimpleNamespace(exec=lambda: None)
    try:
        win._refresh_home()
        assert 1 <= len(win.home.recent_rows) <= 4
        asked = []
        win.show_cv = asked.append
        win.home.recent_rows[0].click()
        assert len(asked) == 1 and asked[0] in win.cvs
        win.home.attention_requested.emit("quality")
        assert win.stack.currentWidget() is win.spaces[PREVIEW]
    finally:
        win.dirty = False
        win.close()
