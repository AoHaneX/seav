"""The adaptive layout (offscreen): columns that follow the width, foldable cards, the folded sidebar and its memory."""

from __future__ import annotations

from types import SimpleNamespace

from PySide6.QtWidgets import QLabel, QWidget

from seav import engine, recovery
from seav.profile_widgets import ItemCard
from seav.widgets import Card, FitStack, ResponsiveGrid
from seav.window import MainWindow


def _grid(qt_app, width: int, items: int = 4, **options) -> tuple[ResponsiveGrid, list[QWidget]]:
    grid = ResponsiveGrid(min_column=400, max_columns=3, gap=10, **options)
    cards = [QLabel(f"carte {number}") for number in range(items)]
    for card in cards:
        grid.addWidget(card)
    grid.resize(width, 600)
    grid.show()
    qt_app.processEvents()
    return grid, cards


def test_the_number_of_columns_follows_the_width(qt_app):
    grid = ResponsiveGrid(min_column=400, max_columns=3, gap=10)
    assert [grid.columns_for(width) for width in (300, 400, 810, 1230, 3000)] == [1, 1, 2, 3, 3]


def test_the_cards_sit_side_by_side_when_wide_and_stacked_when_narrow(qt_app):
    grid, cards = _grid(qt_app, 1300)
    assert grid.columns == 3 and len({card.mapTo(grid, card.rect().topLeft()).y() for card in cards[:3]}) == 1
    grid.resize(500, 600)
    qt_app.processEvents()
    assert grid.columns == 1
    assert len({card.mapTo(grid, card.rect().topLeft()).x() for card in cards}) == 1  # one column: same left edge
    grid.close()


def test_a_full_width_item_and_a_hidden_card_leave_no_hole(qt_app):
    grid, cards = _grid(qt_app, 1300, items=2)
    banner = QLabel("bandeau")
    grid.addWidget(banner, full=True)
    qt_app.processEvents()
    assert banner.width() >= grid.width() - 2
    cards[0].hide()  # a hidden card counts for nothing the next time the cards are placed (a change of columns)
    for width in (500, 1300):
        grid.resize(width, 600)
        qt_app.processEvents()
    assert cards[1].isVisible() and cards[1].mapTo(grid, cards[1].rect().topLeft()).x() == 0
    grid.close()


def test_the_cards_of_an_aligned_row_are_as_tall_as_the_tallest_and_keep_their_fields_on_top(qt_app):
    grid = ResponsiveGrid(min_column=400, max_columns=2, gap=10, aligned=True)
    cards, firsts = [], []
    for position, fields in enumerate((1, 6)):
        card = ItemCard(f"Élément {fields}", "Élément", position, 2, lambda step: None, lambda: None)
        for number in range(fields):
            line = QLabel(f"champ {number}")
            card.body.addWidget(line)
            if number == 0:
                firsts.append(line)
        grid.addWidget(card)
        cards.append(card)
    grid.resize(900, 600)
    grid.show()
    qt_app.processEvents()
    assert grid.columns == 2 and cards[0].height() == cards[1].height() > cards[0].sizeHint().height()
    # the fields do not spread to fill the taller card: the first one sits at the same place in both
    assert (
        firsts[0].mapTo(cards[0], firsts[0].rect().topLeft()).y()
        == firsts[1].mapTo(cards[1], firsts[1].rect().topLeft()).y()
    )
    grid.close()


def test_a_foldable_card_hides_its_content_and_opens_again(qt_app):
    card = Card("Section", fold=True)
    content = QLabel("contenu")
    card.body.addWidget(content)
    card.show()
    assert card.toggle is not None and card.toggle.isChecked() and content.isVisible()
    card.toggle.click()
    assert not content.isVisible()
    card.toggle.click()
    assert content.isVisible()
    card.close()


def test_a_fit_stack_is_only_as_big_as_its_current_page(qt_app):
    stack = FitStack()
    small, big = QLabel("petit"), QLabel("\n".join(["grand"] * 20))
    stack.addWidget(small)
    stack.addWidget(big)
    stack.show()
    assert stack.sizeHint().height() < big.sizeHint().height()
    stack.setCurrentIndex(1)
    assert big.isVisible() and not small.isVisible() and stack.sizeHint().height() >= big.sizeHint().height()
    stack.close()


def test_the_folded_sidebar_keeps_its_tooltips_and_is_remembered(qt_app, workspace):
    first = MainWindow()
    first._box = lambda icon, title, text: SimpleNamespace(exec=lambda: None)
    try:
        first.set_sidebar_collapsed(True)
        assert all(button.toolTip() for button in first.nav_buttons.values())
        assert first.side.width() < 100
    finally:
        first.dirty = False
        first.close()
    assert recovery.ui_pref(engine.ROOT, "barre_laterale_reduite") is True
    second = MainWindow()
    try:
        assert second.side.width() < 100 and second.nav_buttons["profil"].text() == ""
    finally:
        second.dirty = False
        second.close()


def test_the_profile_navigation_becomes_a_list_in_a_narrow_window(qt_app, workspace):
    win = MainWindow()
    win._box = lambda icon, title, text: SimpleNamespace(exec=lambda: None)
    try:
        win.show()
        win.show_page("profil")
        editor = win.profile_editor
        win.resize(1500, 900)
        qt_app.processEvents()
        assert editor._nav.isVisibleTo(editor) and not editor._category_bar.isVisibleTo(editor)
        win.resize(900, 600)
        qt_app.processEvents()
        assert not editor._nav.isVisibleTo(editor) and editor._category_bar.isVisibleTo(editor)
    finally:
        win.dirty = False
        win.close()
