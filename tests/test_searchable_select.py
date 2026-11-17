from PySide6.QtCore import Qt

from getraenkeladen_tool.ui.searchable_select import SearchableSelectItem, SUBTITLE_ROLE, filter_searchable_items


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_searchable_select_filters_items_while_typing():
    items = [
        SearchableSelectItem("Adelholzener Wasser 12x0,7", 1, "Kiste"),
        SearchableSelectItem("Paulaner Spezi 20x0,5", 2, "Kiste"),
        SearchableSelectItem("Augustiner Helles 20x0,5", 3, "Kiste"),
    ]

    matches = filter_searchable_items(items, "spezi")

    assert [item.label for item in matches] == ["Paulaner Spezi 20x0,5"]


def test_searchable_select_filters_against_detail_text():
    items = [
        SearchableSelectItem("Adelholzener Wasser 12x0,7", 1, "Artikel W-070"),
        SearchableSelectItem("Paulaner Spezi 20x0,5", 2, "Artikel S-050"),
    ]

    matches = filter_searchable_items(items, "w-070")

    assert [item.value for item in matches] == [1]


def test_searchable_select_returns_all_items_without_search_text():
    items = [
        SearchableSelectItem("Cafe Nord", 10, "Muenchen"),
        SearchableSelectItem("Hotel Sued", 11, "Rosenheim"),
    ]

    matches = filter_searchable_items(items, "")

    assert [item.label for item in matches] == ["Cafe Nord", "Hotel Sued"]


def test_order_searchable_select_is_exposed_as_widget_contract():
    from pathlib import Path

    source = Path("src/getraenkeladen_tool/ui/order_panel.py").read_text(encoding="utf-8")

    assert "SearchableSelect(\"Kunde suchen" in source
    assert "SearchableSelect(\"Artikel suchen" in source
    assert "selection_changed.connect(self.apply_selected_customer)" in source
    assert "selection_changed.connect(self.apply_selected_product)" in source


def test_searchable_select_guides_uncertain_users_to_click_a_result():
    _app()
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Kunde suchen")
    select.set_items([("Cafe Nord", 1, "Muenchen"), ("Hotel Sued", 2, "Rosenheim")])

    assert select.help_label.text() == "Aus Liste wählen oder Namen tippen."

    select.set_search_text("xyz")

    assert select.result_list.count() == 1
    assert select.result_list.item(0).text() == "Kein Treffer gefunden"
    assert select.result_list.item(0).flags().value & 1 == 0


def test_searchable_select_shows_initial_options_before_typing():
    _app()
    from PySide6.QtWidgets import QSizePolicy
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Kunde suchen")
    select.set_items([("Cafe Nord", 1, "Muenchen"), ("Hotel Sued", 2, "Rosenheim")])

    assert select.sizePolicy().verticalPolicy() == QSizePolicy.Policy.Maximum
    assert select.current_value() is None
    assert select.result_list.count() == 2
    assert select.result_list.maximumHeight() == 190
    assert select.visible_labels() == ["Cafe Nord", "Hotel Sued"]
    assert select.help_label.text() == "Aus Liste wählen oder Namen tippen."


def test_searchable_select_does_not_auto_select_single_initial_option():
    _app()
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Produkt suchen")
    select.set_items([("Adelholzener Classic 12x0,5 PET", 1, "7,90 EUR")])

    assert select.current_value() is None
    assert select.visible_labels() == ["Adelholzener Classic 12x0,5 PET"]


def test_searchable_select_collapses_results_after_selection_and_reopens_while_typing():
    _app()
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Kunde suchen")
    select.set_items([("Cafe Nord", 1, "Muenchen"), ("Hotel Sued", 2, "Rosenheim")])

    select.select_value(1)

    assert select.search_input.text() == "Cafe Nord"
    assert select.help_label.text() == "Ausgewählt. Zum Ändern einfach neuen Namen tippen."
    assert select.result_list.maximumHeight() == 0

    select.set_search_text("Hotel")

    assert select.current_value() is None
    assert select.help_label.text() == "Eindeutiger Treffer. Mit Enter oder Klick auswählen."
    assert select.result_list.maximumHeight() == 190
    assert select.visible_labels() == ["Hotel Sued"]


def test_searchable_select_enter_accepts_first_visible_result():
    _app()
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Kunde suchen")
    select.set_items([("Cafe Nord", 1, "Muenchen"), ("Cafe Sued", 2, "Rosenheim")])
    select.set_search_text("Cafe")

    select.select_first_visible_item()

    assert select.current_value() == 1
    assert select.search_input.text() == "Cafe Nord"
    assert select.result_list.maximumHeight() == 0
    assert select.help_label.text() == "Ausgewählt. Zum Ändern einfach neuen Namen tippen."


def test_searchable_select_requires_explicit_confirmation_for_a_single_match():
    _app()
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Produkt suchen")
    select.set_items([("Adelholzener Classic 12x0,5 PET", 1, "7,90 EUR")])

    select.set_search_text("Classic")

    assert select.current_value() is None
    assert select.help_label.text() == "Eindeutiger Treffer. Mit Enter oder Klick auswählen."

    select.select_first_visible_item()

    assert select.current_value() == 1


def test_searchable_select_can_show_grouped_recommendations_before_all_items():
    _app()
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Produkt suchen")
    select.set_items(
        [
            ("Wasser 12x0,7", 1, "letzte Menge 4", "Empfohlen für diesen Kunden"),
            ("Spezi 20x0,5", 2, "14,90 EUR", "Alle Artikel"),
        ]
    )

    assert select.visible_labels() == [
        "Empfohlen für diesen Kunden",
        "Wasser 12x0,7",
        "Alle Artikel",
        "Spezi 20x0,5",
    ]

    select.set_search_text("Spezi")

    assert select.visible_labels() == ["Alle Artikel", "Spezi 20x0,5"]


def test_searchable_select_group_headers_are_visual_separators_not_choices():
    _app()
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Produkt suchen")
    select.set_items(
        [
            ("Wasser 12x0,7", 1, "letzte Menge 4", "Empfohlen für diesen Kunden"),
            ("Spezi 20x0,5", 2, "14,90 EUR", "Alle Artikel"),
        ]
    )

    header = select.result_list.item(0)
    assert header.text() == "Empfohlen für diesen Kunden"
    assert header.data(Qt.ItemDataRole.UserRole) is None
    assert not (header.flags() & Qt.ItemFlag.ItemIsSelectable)
    assert not (header.flags() & Qt.ItemFlag.ItemIsEnabled)
    assert header.font().bold()
    assert header.font().pointSize() <= 11

    select._select_item(header)

    assert select.current_value() is None
    assert select.search_input.text() == ""
    assert select.result_list.maximumHeight() == select.DEFAULT_LIST_HEIGHT


def test_searchable_select_filters_against_search_extra_text():
    items = [
        SearchableSelectItem("Cafe Nord", 1, "Marktplatz 4", "", "0170 1234567"),
        SearchableSelectItem("Hotel Sued", 2, "Bahnhofstr. 1", "", "Ansprechpartner: Max Muster"),
    ]

    matches = filter_searchable_items(items, "1234567")

    assert [item.value for item in matches] == [1]
    assert [item.value for item in filter_searchable_items(items, "max muster")] == [2]
    assert filter_searchable_items(items, "nicht vorhanden") == []


def test_searchable_select_set_items_accepts_five_tuples_and_stays_compatible_with_shorter_ones():
    _app()
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Kunde suchen")
    select.set_items(
        [
            ("Cafe Nord", 1, "Marktplatz 4", "", "0170 1234567"),
            ("Hotel Sued", 2),
        ]
    )

    select.set_search_text("1234567")
    assert select.visible_labels() == ["Cafe Nord"]


def test_searchable_select_groups_alphabetically_when_browsing_all_customers():
    _app()
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Kunde suchen", group_alphabetically=True)
    select.set_items(
        [
            ("Cafe Nord", 1),
            ("Cafe Sued", 2),
            ("Hotel Blau", 3),
            ("123 Getraenke", 4),
        ]
    )

    assert select.visible_labels() == [
        "#",
        "123 Getraenke",
        "C",
        "Cafe Nord",
        "Cafe Sued",
        "H",
        "Hotel Blau",
    ]


def test_searchable_select_drops_alphabetical_groups_while_actively_filtering():
    _app()
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Kunde suchen", group_alphabetically=True)
    select.set_items([("Cafe Nord", 1), ("Cafe Sued", 2), ("Hotel Blau", 3)])

    select.set_search_text("Cafe")

    assert select.visible_labels() == ["Cafe Nord", "Cafe Sued"]


def test_searchable_select_group_alphabetically_off_by_default_keeps_explicit_groups():
    _app()
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Produkt suchen")
    select.set_items(
        [
            ("Wasser 12x0,7", 1, "letzte Menge 4", "Empfohlen für diesen Kunden"),
            ("Spezi 20x0,5", 2, "14,90 EUR", "Alle Artikel"),
        ]
    )

    assert select.visible_labels() == [
        "Empfohlen für diesen Kunden",
        "Wasser 12x0,7",
        "Alle Artikel",
        "Spezi 20x0,5",
    ]


def test_searchable_select_show_subtitle_sets_subtitle_role_only_when_enabled():
    _app()
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    with_subtitle = SearchableSelect("Kunde suchen", show_subtitle=True)
    with_subtitle.set_items([("Cafe Nord", 1, "Marktplatz 4 · 08161 1234")])
    assert with_subtitle.result_list.item(0).data(SUBTITLE_ROLE) == "Marktplatz 4 · 08161 1234"

    without_subtitle = SearchableSelect("Kunde suchen")
    without_subtitle.set_items([("Cafe Nord", 1, "Marktplatz 4 · 08161 1234")])
    assert without_subtitle.result_list.item(0).data(SUBTITLE_ROLE) is None


def test_searchable_select_delegate_is_always_installed_but_inert_without_subtitle():
    _app()
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect, _TwoLineDelegate

    plain = SearchableSelect("Produkt suchen")
    rich = SearchableSelect("Kunde suchen", show_subtitle=True)

    assert isinstance(plain.result_list.itemDelegate(), _TwoLineDelegate)
    assert isinstance(rich.result_list.itemDelegate(), _TwoLineDelegate)


def test_searchable_select_custom_list_height_only_applies_when_requested():
    _app()
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    default_height = SearchableSelect("Kunde suchen")
    default_height.set_items([("Cafe Nord", 1)])
    assert default_height.result_list.maximumHeight() == SearchableSelect.DEFAULT_LIST_HEIGHT

    taller = SearchableSelect("Kunde suchen", list_height=340)
    taller.set_items([("Cafe Nord", 1)])
    assert taller.result_list.maximumHeight() == 340


def test_searchable_select_arrow_keys_move_highlight_and_skip_headers():
    _app()
    from PySide6.QtTest import QTest
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Produkt suchen")
    select.set_items(
        [
            ("Wasser 12x0,7", 1, "", "Empfohlen"),
            ("Spezi 20x0,5", 2, "", "Empfohlen"),
        ]
    )
    assert select.visible_labels() == ["Empfohlen", "Wasser 12x0,7", "Spezi 20x0,5"]

    QTest.keyClick(select.search_input, Qt.Key.Key_Down)
    assert select.result_list.currentRow() == 1  # ueberspringt die Kopfzeile
    assert select.result_list.item(select.result_list.currentRow()).text() == "Wasser 12x0,7"

    QTest.keyClick(select.search_input, Qt.Key.Key_Down)
    assert select.result_list.item(select.result_list.currentRow()).text() == "Spezi 20x0,5"

    QTest.keyClick(select.search_input, Qt.Key.Key_Down)
    assert select.result_list.item(select.result_list.currentRow()).text() == "Spezi 20x0,5"  # kein Umlaufen

    QTest.keyClick(select.search_input, Qt.Key.Key_Up)
    assert select.result_list.item(select.result_list.currentRow()).text() == "Wasser 12x0,7"

    QTest.keyClick(select.search_input, Qt.Key.Key_Up)
    assert select.result_list.item(select.result_list.currentRow()).text() == "Wasser 12x0,7"  # kein Umlaufen ueber Kopfzeile


def test_searchable_select_arrow_keys_do_not_affect_text_cursor_movement():
    _app()
    from PySide6.QtTest import QTest
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Kunde suchen")
    select.set_items([("Cafe Nord", 1)])
    select.search_input.setText("Cafe Nord")
    select.search_input.setCursorPosition(len("Cafe Nord"))

    QTest.keyClick(select.search_input, Qt.Key.Key_Left)

    assert select.search_input.cursorPosition() == len("Cafe Nord") - 1


def test_searchable_select_enter_selects_the_highlighted_row_not_always_the_first():
    _app()
    from PySide6.QtTest import QTest
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Kunde suchen")
    select.set_items([("Cafe Nord", 1), ("Cafe Sued", 2), ("Cafe West", 3)])

    QTest.keyClick(select.search_input, Qt.Key.Key_Down)
    QTest.keyClick(select.search_input, Qt.Key.Key_Down)
    QTest.keyClick(select.search_input, Qt.Key.Key_Return)

    assert select.current_value() == 2
    assert select.search_input.text() == "Cafe Sued"


def test_searchable_select_enter_without_highlight_still_selects_first_visible():
    _app()
    from PySide6.QtTest import QTest
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Kunde suchen")
    select.set_items([("Cafe Nord", 1), ("Cafe Sued", 2)])

    QTest.keyClick(select.search_input, Qt.Key.Key_Return)

    assert select.current_value() == 1


def test_searchable_select_escape_after_a_selection_is_a_harmless_no_op():
    # Tippen loescht current_value() immer sofort (siehe
    # test_searchable_select_collapses_results_after_selection_and_reopens_while_typing) -
    # der einzige erreichbare Zustand mit "Auswahl vorhanden UND Liste eingeklappt"
    # ist direkt nach select_value(), ohne dass danach getippt wurde.
    _app()
    from unittest.mock import Mock
    from PySide6.QtTest import QTest
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Kunde suchen")
    select.set_items([("Cafe Nord", 1), ("Cafe Sued", 2)])
    select.select_value(1)
    assert select.result_list.maximumHeight() == 0

    spy = Mock()
    select.selection_changed.connect(spy)
    QTest.keyClick(select.search_input, Qt.Key.Key_Escape)

    assert select.result_list.maximumHeight() == 0
    assert select.current_value() == 1
    assert select.search_input.text() == "Cafe Nord"
    spy.assert_not_called()


def test_searchable_select_escape_without_prior_selection_leaves_typed_text():
    _app()
    from PySide6.QtTest import QTest
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Kunde suchen")
    select.set_items([("Cafe Nord", 1), ("Cafe Sued", 2)])
    select.set_search_text("Cafe")

    QTest.keyClick(select.search_input, Qt.Key.Key_Escape)

    assert select.result_list.maximumHeight() == 0
    assert select.current_value() is None
    assert select.search_input.text() == "Cafe"


def test_search_shows_names_starting_with_the_text_first():
    # Rueckmeldung 2026-11-08: "Ver" -> zuerst, was mit "Ver" beginnt.
    _app()
    from getraenkeladen_tool.ui.searchable_select import SearchableSelect

    select = SearchableSelect("Kunde suchen", group_alphabetically=True)
    select.set_items(
        (name, index, "")
        for index, name in enumerate(["Sportverein Eintracht", "Verlag Huber", "Hotel Vergissmeinnicht", "Vereinsheim TSV"])
    )
    select.search_input.setText("Ver")

    assert select.visible_labels() == [
        "Beginnt mit „Ver“",
        "Vereinsheim TSV",
        "Verlag Huber",
        "Weitere Treffer",
        "Hotel Vergissmeinnicht",
        "Sportverein Eintracht",
    ]
    # Enter nimmt den besten Treffer.
    select.select_first_visible_item()
    assert select.current_value() == 3


def test_search_keeps_recommended_group_first_and_ranks_inside_groups():
    items = [
        SearchableSelectItem("Sportlimo Silver", 1, group="Empfohlen für diesen Kunden"),
        SearchableSelectItem("Silvaner Wein", 2, group="Empfohlen für diesen Kunden"),
        SearchableSelectItem("Silberquelle Wasser", 3, group="Alle Artikel"),
    ]

    labels = [item.label for item in filter_searchable_items(items, "sil")]

    assert labels == ["Silvaner Wein", "Sportlimo Silver", "Silberquelle Wasser"]
