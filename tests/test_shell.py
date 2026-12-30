"""The five-space shell of the window (offscreen, on the seeded starter workspace, with the real profile editor)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path
from types import SimpleNamespace

import pytest
from editor_helpers import edit, name_box, settle
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton

from seav import document, engine, model, progress
from seav.profile_editors import CATEGORY_OF, SPACE_COMMON, ProfileError
from seav.window import (
    APPEARANCE,
    CV_LIST_PAGE,
    CVS,
    EXPORTS,
    HOME,
    PREVIEW,
    PROFILE,
    SPACES,
    WELCOME,
    MainWindow,
)

ORDER = [HOME, PROFILE, CVS, APPEARANCE, EXPORTS]


@pytest.fixture
def win(qt_app, workspace):
    window = MainWindow()
    window._box = lambda icon, title, text: SimpleNamespace(exec=lambda: None)
    window.opened = []
    window.open_path = lambda path: window.opened.append(Path(path))
    yield window
    window.dirty = False
    window.close()


def test_the_sidebar_lists_the_five_spaces_then_the_preview(win):
    assert list(win.nav_buttons) == [*ORDER, PREVIEW]
    assert [button.text() for button in win.nav_buttons.values()][:5] == [
        "Accueil",
        "Mon profil",
        "Mes CV",
        "Apparence",
        "Exports",
    ]
    assert [spec.key for spec in SPACES] == ORDER
    assert win.nav_buttons[HOME].isChecked() and win.stack.currentWidget() is win.spaces[HOME]
    for number, key in enumerate(ORDER, 1):
        assert f"Ctrl+{number}" in win.nav_buttons[key].toolTip()
        assert win.nav_buttons[key].accessibleName().startswith("Voir mon CV : ") or key != PREVIEW
        assert win.nav_buttons[key].accessibleName()


def test_ctrl_1_to_5_go_to_the_spaces_and_the_menu_says_so(win):
    assert [win.space_actions[key].shortcut().toString() for key in ORDER] == [f"Ctrl+{n}" for n in range(1, 6)]
    actions: list[QAction] = list(win.space_actions.values())
    for key, action in zip(ORDER, actions, strict=True):
        action.trigger()
        assert win.stack.currentWidget() is win.spaces[key] and win.nav_buttons[key].isChecked()
    assert "Ctrl+5" in win.nav_buttons[EXPORTS].toolTip()


def test_the_sidebar_buttons_switch_spaces_with_the_keyboard(win):
    win.show()
    win.nav_buttons[CVS].setFocus()
    QTest.keyClick(win.nav_buttons[CVS], Qt.Key.Key_Space)
    assert win.stack.currentWidget() is win.spaces[CVS]


def test_my_cvs_opens_on_the_list_and_each_cv_has_its_editor_and_my_profile_hosts_the_editor(win):
    win.show_page(CVS)
    assert list(win.cv_list.tiles) == win.cv_ids and win.cv_stack.currentWidget() is win.pages[CV_LIST_PAGE]
    assert win.spaces[PROFILE].isAncestorOf(win.profile_editor)
    win.show_cv(win.cv_ids[-1])
    assert win.stack.currentWidget() is win.spaces[CVS] and win.cv_editor.cv_id == win.cv_ids[-1]
    assert win.cv_stack.currentWidget() is win.cv_edit_page
    win.close_cv()
    assert win.cv_stack.currentWidget() is win.pages[CV_LIST_PAGE]
    assert win.focusWidget() is win.cv_list.tiles[win.cv_ids[-1]]  # the keyboard is back on the CV that was open


def test_goto_reaches_a_profile_section_or_a_cv_and_ignores_an_unknown_section(win):
    win.goto(PROFILE, "langues")
    assert win.stack.currentWidget() is win.spaces[PROFILE] and win.profile_editor.current_section() == "langues"
    win.goto(PROFILE, "n’importe quoi")  # the editor refuses: the profile is shown all the same
    assert win.stack.currentWidget() is win.spaces[PROFILE]
    win.goto(CVS, win.cv_ids[1])
    assert win.cv_editor.cv_id == win.cv_ids[1] and win.cv_stack.currentWidget() is win.cv_edit_page
    win.goto(EXPORTS)
    assert win.stack.currentWidget() is win.spaces[EXPORTS]


def test_every_step_card_of_the_home_page_leads_somewhere_real(win):
    win.show_page(HOME)
    steps = progress.steps(*win._current_model(), progress.starter_example())
    assert [card.step.key for card in win.home.cards] == [step.key for step in steps]
    for card in win.home.cards:
        win.show_page(HOME)
        card.click()
        assert win.stack.currentWidget() is win.spaces[card.step.space]
        if card.step.space == PROFILE and card.step.section:
            assert win.profile_editor.current_section() == card.step.section


def test_the_home_shortcuts_open_the_preview_and_the_exports(win):
    win.home.preview_button.click()
    assert win.stack.currentWidget() is win.spaces[PREVIEW]
    win.show_page(HOME)
    win.home.export_button.click()
    assert win.stack.currentWidget() is win.spaces[EXPORTS]


def test_the_home_page_follows_the_profile_when_it_is_shown_again(win):
    assert progress.steps(*win._current_model(), progress.starter_example())[0].done is False
    first = win.home.progress_text.text()
    edit(
        win,
        lambda profile: profile.update(
            nom="Camille Martin", localisation="Lyon", email="c@example.org", telephone="06 00"
        ),
    )
    win.show_page(PROFILE)
    win.show_page(HOME)
    assert "Camille" in win.home.title.text()
    assert win.home.progress_text.text() != first


def test_a_profile_edit_reaches_the_cvs_after_a_pause_and_the_editor_only_when_it_is_shown(win):
    win.show_cv(win.cv_ids[0])
    win.show_page(PROFILE)
    before = win.cv_editor.profile
    edit(win, lambda profile: profile.update(localisation="Ailleurs"))
    assert win._follow_timer.isActive() and win.cv_editor.profile is before  # debounced
    win._follow_timer.timeout.emit()
    assert not win._follow_timer.isActive() and win._synced["localisation"] == "Ailleurs"
    assert win._editor_stale and win.cv_editor.profile is before  # out of sight: rebuilt when shown
    win.show_page(CVS)
    assert not win._editor_stale and win.cv_editor.profile["localisation"] == "Ailleurs"


def test_history_covers_the_profile_the_cv_pages_and_the_appearance(win):
    snapshot = win._snapshot()
    assert set(snapshot) == {"ws", "code", "appearance"}  # since E3 the whole workspace: every library and every CV
    assert set(snapshot["ws"]["cvs"]) == set(win.cv_ids) and set(snapshot["ws"]["libraries"]) == {"fr"}
    assert snapshot["code"] == "fr" and snapshot["ws"]["common"]["bibliotheques"][0]["code"] == "fr"
    assert not win.undo_action.isEnabled()
    name_box(win).setText("Quelqu’un")
    win._commit_history()
    win.show_cv("generaliste")
    win.cv_editor.title_edit.setText("Nouveau titre")
    win._commit_history()
    win.appearance.sliders["ats"].setValue(90)
    win._commit_history()
    assert win._snapshot() != snapshot and win.dirty
    for _ in range(3):
        win.undo()
    assert win._snapshot() == snapshot and not win.dirty
    for _ in range(3):
        win.redo()
    assert win.dirty and name_box(win).text() == "Quelqu’un" and win.appearance.sliders["ats"].value() == 90
    assert win.cv_editor.title_edit.text() == "Nouveau titre"


def test_undoing_does_not_mark_the_state_dirty_twice_nor_emit_a_new_step(win):
    name_box(win).setText("Un")
    win._commit_history()
    emitted = []
    win.profile_editor.changed.connect(lambda: emitted.append(True))
    win.undo()
    settle(win)  # the editor's own late steps (layout, focus) must not look like an edit either
    assert not win._history.can_undo and win._history.can_redo and not win.dirty and emitted == []


def test_save_writes_the_profile_and_the_cvs_atomically_with_a_backup(win, workspace):
    name_box(win).setText("Camille Martin")
    win.show_cv("generaliste")
    win.cv_editor.title_edit.setText("Mon titre")
    assert win.save() is True and not win.dirty
    assert model.load_profile(workspace)["nom"] == "Camille Martin"
    assert model.load_cv(workspace, "generaliste")["titre"] == "Mon titre"
    assert len(list((workspace / "backups").iterdir())) == 1
    assert not list(workspace.rglob("*.tmp")) and not list(workspace.rglob("*.new"))


def test_a_refused_save_changes_no_file_at_all(win, workspace):
    def files():  # (the empty write lock stays in the folder by design)
        return {p: p.read_bytes() for p in workspace.rglob("*") if p.is_file() and p.name != ".seav-write.lock"}

    before = files()
    name_box(win).setText("Quelqu’un d’autre")
    win.cvs["generaliste"]["max_pages"] = 0  # no widget can say this: a damaged state must still be refused whole
    assert win.save() is False
    assert files() == before


def test_the_export_page_lists_the_cvs_by_name_and_starts_with_the_first_checked(win):
    page = win.exports_page
    assert list(page.cv_rows) == win.cv_ids
    assert [box.text() for box in page.cv_rows.values()] == list(win.cv_names.values())
    assert page.selection().cv_ids == [win.cv_ids[0]] and page.export_button.isEnabled()


def test_the_exports_page_lists_the_pdfs_of_the_output_folder_and_opens_it(win, workspace):
    output = workspace / "output"
    output.mkdir(exist_ok=True)
    (output / "CV_a.pdf").write_bytes(b"%PDF")
    (output / "CV_b.pending.pdf").write_bytes(b"%PDF")  # an export in progress is not a file to open
    win.show_page(EXPORTS)
    names = [button.accessibleName() for button in win.exports_page.open_buttons]
    assert names == ["Ouvrir CV_a.pdf"]
    win.exports_page.folder_button.click()
    assert win.opened == [output]
    win.exports_page.open_buttons[0].click()
    assert win.opened[-1] == output / "CV_a.pdf"


def test_the_exports_page_has_no_bar_of_its_own_buttons_and_shows_the_save_state_itself(win):
    page = win.exports_page
    win.show_page(EXPORTS)
    assert (
        win.dock.isHidden()
        and not win.exports_page.footer.isHidden()
        and page.save_state.text() == "Toutes les modifications sont enregistrées"
        and page.save_button.isHidden()
    )
    win.show_page(HOME)
    assert (
        not win.dock.isHidden() and win.exports_page.footer.isHidden()
    )  # the bar (Aperçu, Enregistrer) stays everywhere else
    win.show_page(EXPORTS)
    win.mark_dirty()
    assert page.save_state.text() == "Modifications non enregistrées" and not page.unsaved.isHidden()
    page.save_button.click()  # the same save as everywhere: its protections apply
    assert (
        not win.dirty
        and page.save_state.text() == "Toutes les modifications sont enregistrées"
        and page.unsaved.isHidden()
    )
    assert page.status.text() == win.status.text() and not page.status.isHidden()  # the message is said here too


def test_the_menu_export_entry_only_goes_to_the_exports_space(win):
    entry = next(a for a in win.menu_actions if a.text().startswith("Exporter les PDF"))
    assert "Ctrl+5" in entry.text()
    entry.trigger()
    assert win.stack.currentWidget() is win.spaces[EXPORTS] and not win.busy


def test_ctrl_p_and_f5_are_kept(win):
    from PySide6.QtGui import QShortcut

    keys = {shortcut.key().toString() for shortcut in win.findChildren(QShortcut)}
    assert {"Ctrl+S", "Ctrl+P", "F5"} <= keys


def test_the_preview_input_follows_the_version_and_the_final_choice(win):
    win.version_combo.setCurrentIndex(1)
    win.final_box.setChecked(True)
    chosen = win._preview_input()
    assert chosen.name == win.cv_ids[1] and chosen.final is True
    assert chosen.documents["cv"]["id"] == win.cv_ids[1]
    assert chosen.documents["profil"]["nom"] == name_box(win).text()


def test_the_shell_stays_usable_at_900_by_600(win):
    win.resize(900, 600)
    win.show()
    for key in (*ORDER, PREVIEW):
        win.show_page(key)
        QTest.qWait(30)
        assert win.stack.currentWidget().minimumSizeHint().width() <= win.stack.width(), key
    assert engine.ROOT != Path.home() / "Documents" / "SeaV"


def test_goto_reaches_every_section_of_the_real_editor_and_the_home_page_knows_them_all(win):
    pages = [key for key, _ in win.profile_editor.section_titles()]
    assert set(pages) <= set(progress.SECTION_KEYS)  # a section may live on the page of another one
    assert {CATEGORY_OF.get(key, key) for key in progress.SECTION_KEYS} == set(pages)
    for key in progress.SECTION_KEYS:
        win.goto(PROFILE, key)
        assert win.stack.currentWidget() is win.spaces[PROFILE]
        assert win.profile_editor.current_section() == CATEGORY_OF.get(key, key)
    win.goto(PROFILE, "identite")  # « Mes coordonnées » : the name is shared by every language
    assert win.profile_editor.space() == SPACE_COMMON and win.selector.common_button.isChecked()


def test_the_tab_order_goes_from_the_sidebar_to_the_profile_fields_then_to_the_actions(win):
    win.show()
    win.show_page(PROFILE)
    name = name_box(win)  # opens the page and the space that hold the name
    win._fix_tab_order()
    chain, current = [], win.nav_buttons[HOME]
    for _ in range(5000):
        chain.append(current)
        current = current.nextInFocusChain()
        if current is win.nav_buttons[HOME]:
            break
    position = {id(widget): index for index, widget in enumerate(chain)}
    assert position[id(win.nav_buttons[PROFILE])] < position[id(win.open_button)] < position[id(name)]
    assert position[id(name)] < position[id(win.save_button)]
    assert position[id(win.preview_button)] < position[id(win.save_button)]


def test_a_small_window_keeps_a_readable_status_line_and_a_low_bottom_bar_after_the_first_edit(win):
    win.resize(900, 600)
    win.show()
    win.show_page(PROFILE)
    win.set_status("Bienvenue ! Commencez par votre profil.")
    win.mark_dirty()
    QTest.qWait(30)

    dock = win.status.parentWidget()
    assert win.dirty_label.isVisible() and win.status.width() >= 300 and dock.height() <= 110
    win.resize(1240, 860)
    QTest.qWait(30)
    assert win.status.width() >= 300 and dock.height() <= 110
    assert win.dirty_label.accessibleName() == "Modifications non enregistrées"


def test_real_key_presses_switch_spaces_and_open_the_preview(win, qt_app):
    win.show()
    qt_app.processEvents()
    keys = [Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3, Qt.Key.Key_4, Qt.Key.Key_5]
    for number, (key, space) in enumerate(zip(keys, ORDER, strict=True), 1):
        win.show_page(ORDER[number % 5])  # never start on the space the key leads to
        QTest.keyClick(qt_app.focusWidget() or win, key, Qt.KeyboardModifier.ControlModifier)
        qt_app.processEvents()
        assert win.stack.currentWidget() is win.spaces[space], space
    QTest.keyClick(win, Qt.Key.Key_P, Qt.KeyboardModifier.ControlModifier)
    qt_app.processEvents()
    assert win.stack.currentWidget() is win.spaces[PREVIEW]


# ------------------------------------------------------------------------------- review of the end of stage E3
def focus_chain(win) -> dict[int, int]:
    chain, current = [], win.nav_buttons[HOME]
    for _ in range(5000):
        chain.append(current)
        current = current.nextInFocusChain()
        if current is win.nav_buttons[HOME]:
            break
    return {id(widget): index for index, widget in enumerate(chain)}


def test_the_step_cards_stay_between_the_sidebar_and_the_actions_after_leaving_and_coming_back(win):
    win.show()
    win.show_page(PROFILE)
    win.show_page(HOME)  # the cards are rebuilt: their place in the tab order must be made again

    position = focus_chain(win)

    assert win.home.cards
    for card in win.home.cards:
        assert position[id(win.open_button)] < position[id(card)] < position[id(win.preview_button)]


def test_enter_presses_a_focused_button_like_space(win, qt_app):
    win.show()
    win.show_page(HOME)
    card = win.home.cards[0]  # "Mes coordonnées": leads to the identity page
    card.setFocus()
    QTest.keyClick(card, Qt.Key.Key_Return)
    assert win.stack.currentWidget() is win.spaces[PROFILE] and win.profile_editor.current_section() == "identite"

    win.nav_buttons[EXPORTS].setFocus()
    QTest.keyClick(win.nav_buttons[EXPORTS], Qt.Key.Key_Enter)  # the keypad one too
    assert win.stack.currentWidget() is win.spaces[EXPORTS]

    win.show_page(PROFILE)
    tab = win.profile_editor._buttons["langues"]
    tab.setFocus()
    QTest.keyClick(tab, Qt.Key.Key_Return)
    assert win.profile_editor.current_section() == "langues"


def test_the_welcome_sentence_goes_away_with_the_first_edit(win):
    assert win.status.text() == WELCOME

    edit(win, lambda profile: profile.update(nom="Camille Martin"))

    assert win.status.text().strip() == ""


def test_the_button_of_a_new_kind_opens_the_cv_at_its_rubriques_and_says_what_to_do(win):
    win.show_page(PROFILE)
    win.profile_editor.show_section("certifications")
    settle(win)
    button = next(
        w
        for w in win.profile_editor.findChildren(QPushButton)
        if w.accessibleName() == "Afficher la rubrique Certifications dans mes CV"
    )

    QTest.mouseClick(button, Qt.MouseButton.LeftButton)

    assert win.stack.currentWidget() is win.spaces[CVS] and win.cv_editor.cv_id == win.cv_ids[0]
    assert "« Certifications »" in win.status.text() and "œil" in win.status.text()


def test_a_link_that_cannot_be_printed_is_said_in_the_preview_with_the_words_of_the_editor(win):
    edit(win, lambda profile: profile["liens"][0].update(url="javascript:alert(1)"))

    with pytest.raises(ProfileError) as error:
        win._preview_input()

    assert "Lien 1 (Portfolio)" in str(error.value) and "profil.yaml" not in str(error.value)


def test_a_repeated_language_does_not_break_the_preview(win):
    def add_language(profile):
        profile["langues"].append({"id": "lan-9", "nom": "english", "niveau": "C1"})

    edit(win, add_language)

    request = win._preview_input()

    assert [row["nom"] for row in request.documents["profil"]["langues"]].count("Anglais") == 1
    engine.render_html(request.name, request.documents, request.theme, layout="ats")  # no ModelError


def test_a_save_that_fails_on_the_disk_says_so_in_french_and_names_the_file(win, monkeypatch):
    shown = []
    win._box = lambda icon, title, text: shown.append(text) or SimpleNamespace(exec=lambda: None)
    edit(win, lambda profile: profile.update(nom="Camille Martin"))

    def refuse(*args, **kwargs):
        raise PermissionError(13, "Accès refusé", "C:\\x\\cvs\\web.yaml.tmp", None, "C:\\x\\cvs\\web.yaml")

    monkeypatch.setattr(document, "save_all", refuse)

    assert win.save() is False

    assert win.dirty and len(shown) == 1
    assert "« web.yaml »" in shown[0] and "WinError" not in shown[0] and "Accès refusé" not in shown[0]


def test_the_appearance_page_shows_colour_names_and_where_they_are_used_never_the_css_names(win):
    texts = [label.text() for label in win.appearance.findChildren(QLabel)]
    names = [w.accessibleName() for w in win.appearance.findChildren(QLineEdit)]

    assert not any(text.startswith("--") for text in texts) and not any("--" in name for name in names)
    assert "Utilisée pour : fond de la page" in texts
    assert win.nav_buttons[APPEARANCE].text() == "Apparence" and win.spaces[APPEARANCE] is not None


def test_the_add_buttons_show_where_the_keyboard_focus_is(qt_app):
    """Every "+ Ajouter…" button of the profile pages: a focused one must not look like an unfocused one."""
    from PySide6.QtWidgets import QVBoxLayout, QWidget

    from seav import theme

    previous = qt_app.styleSheet()
    qt_app.setStyleSheet(theme.stylesheet(theme.title_font()))
    try:
        holder = QWidget()
        layout = QVBoxLayout(holder)
        button = QPushButton("+  Ajouter une langue")
        button.setObjectName("add")
        layout.addWidget(button)
        other = QPushButton("autre")
        layout.addWidget(other)
        holder.resize(400, 120)
        holder.show()
        holder.activateWindow()
        other.setFocus(Qt.FocusReason.TabFocusReason)  # (the first widget takes the focus when the window opens)
        QTest.qWait(20)
        before = button.grab().toImage()
        button.setFocus(Qt.FocusReason.TabFocusReason)
        QTest.qWait(20)
        after = button.grab().toImage()
        assert button.hasFocus() and before != after
        holder.close()
    finally:
        qt_app.setStyleSheet(previous)
