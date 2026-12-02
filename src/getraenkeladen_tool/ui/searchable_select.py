from collections.abc import Iterable
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics
from PySide6.QtWidgets import (
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from .components.search import NAME_BEGINNT, such_schluessel, trefferguete

# Zusaetzliche Datenrolle fuer den sichtbaren Untertext (siehe _TwoLineDelegate).
# Getrennt von Qt.ItemDataRole.UserRole, das bereits den Auswahlwert traegt.
SUBTITLE_ROLE = Qt.ItemDataRole.UserRole + 1


@dataclass(slots=True)
class SearchableSelectItem:
    label: str
    value: object
    detail: str = ""
    group: str = ""
    # Zusaetzlicher Suchtext, der nicht zwingend sichtbar sein muss (z. B.
    # Telefonnummer, Ansprechpartner, Ordnerpfad) - macht die Suche "variabler",
    # ohne die sichtbare Zeile mit Informationen zu ueberladen.
    search_extra: str = ""


def _rank(item: SearchableSelectItem, search_text: str) -> int | None:
    return trefferguete(search_text, item.label, item.detail, item.search_extra)


def filter_searchable_items(items: Iterable[SearchableSelectItem], search_text: str) -> list[SearchableSelectItem]:
    """Treffer zur Suche, das Beste zuerst: genau so benannt, beginnt so, Wort beginnt so, enthaelt.

    Gruppen (z. B. "Empfohlen fuer diesen Kunden" vor "Alle Artikel") behalten ihre
    Reihenfolge; sortiert wird innerhalb der Gruppe (Rueckmeldung 2026-11-08).
    """
    items = list(items)
    if not search_text.strip():
        return items
    group_order: dict[str, int] = {}
    for item in items:
        group_order.setdefault(item.group, len(group_order))
    ranked = []
    for item in items:
        rank = _rank(item, search_text)
        if rank is not None:
            ranked.append((group_order[item.group], rank, such_schluessel(item.label), item))
    ranked.sort(key=lambda entry: entry[:3])
    return [entry[3] for entry in ranked]


def _alpha_group(label: str) -> str:
    """Erster Buchstabe (Grossbuchstabe) fuer die alphabetische Durchstoeber-Ansicht."""
    stripped = label.strip()
    if not stripped:
        return "#"
    first = stripped[0].upper()
    return first if first.isalpha() else "#"


def _is_selectable(item: QListWidgetItem) -> bool:
    return bool(item.flags() & Qt.ItemFlag.ItemIsSelectable)


class _TwoLineDelegate(QStyledItemDelegate):
    """Malt Name (fett) + Untertext (gedaempft) statt einer einzeiligen Zeile.

    Rein datengetrieben: Eine Zeile ohne gesetzte SUBTITLE_ROLE (Gruppenkoepfe,
    der "Kein Treffer gefunden"-Platzhalter, und jede Zeile in Widgets, die
    ``show_subtitle`` nicht aktiviert haben) faellt einfach auf die
    Standarddarstellung zurueck - fuer Produkt-/Belegsuche also unveraendert.
    """

    _PADDING_X = 10
    _PADDING_Y = 6
    _LINE_GAP = 2

    def _subtitle(self, index) -> str | None:
        if not (index.flags() & Qt.ItemFlag.ItemIsSelectable):
            return None
        subtitle = index.data(SUBTITLE_ROLE)
        return subtitle or None

    def _fonts(self, option) -> tuple[QFont, QFont]:
        name_font = QFont(option.font)
        name_font.setBold(True)
        sub_font = QFont(option.font)
        sub_font.setPointSize(max(sub_font.pointSize() - 1, 7))
        return name_font, sub_font

    def paint(self, painter, option, index) -> None:
        subtitle = self._subtitle(index)
        if not subtitle:
            super().paint(painter, option, index)
            return

        painter.save()
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, option.palette.highlight())
            name_color = option.palette.highlightedText().color()
            sub_color = name_color
        else:
            if option.state & QStyle.StateFlag.State_MouseOver:
                painter.fillRect(option.rect, QColor("#f5f5f7"))
            name_color = QColor("#1d1d1f")
            sub_color = QColor("#6e6e73")

        name_font, sub_font = self._fonts(option)
        name_metrics = QFontMetrics(name_font)
        sub_metrics = QFontMetrics(sub_font)
        text_rect = option.rect.adjusted(self._PADDING_X, self._PADDING_Y, -self._PADDING_X, -self._PADDING_Y)

        name_rect = QRect(text_rect.left(), text_rect.top(), text_rect.width(), name_metrics.height())
        painter.setFont(name_font)
        painter.setPen(name_color)
        painter.drawText(
            name_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            name_metrics.elidedText(index.data(Qt.ItemDataRole.DisplayRole) or "", Qt.TextElideMode.ElideRight, name_rect.width()),
        )

        sub_rect = QRect(text_rect.left(), name_rect.bottom() + self._LINE_GAP, text_rect.width(), sub_metrics.height())
        painter.setFont(sub_font)
        painter.setPen(sub_color)
        painter.drawText(
            sub_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            sub_metrics.elidedText(subtitle, Qt.TextElideMode.ElideRight, sub_rect.width()),
        )
        painter.restore()

    def sizeHint(self, option, index) -> QSize:
        subtitle = self._subtitle(index)
        base = super().sizeHint(option, index)
        if not subtitle:
            return base
        name_font, sub_font = self._fonts(option)
        height = (
            QFontMetrics(name_font).height()
            + QFontMetrics(sub_font).height()
            + self._LINE_GAP
            + 2 * self._PADDING_Y
        )
        return QSize(base.width(), max(height, base.height()))


class SearchableSelect(QWidget):
    selection_changed = Signal()
    DEFAULT_LIST_HEIGHT = 190

    def __init__(
        self,
        placeholder: str = "Suchen",
        *,
        show_subtitle: bool = False,
        group_alphabetically: bool = False,
        list_height: int | None = None,
        expand_on_typing: bool = False,
    ) -> None:
        super().__init__()
        # True: Die Trefferliste klappt erst beim Tippen oder beim Klick ins Feld auf.
        # Fuer Stellen, an denen die immer offene Liste nur Platz kostet (Artikel
        # hinzufuegen in der Bestellung, Pruefung 2026-11-14).
        self.expand_on_typing = expand_on_typing
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        # Standardmaessig aus: Produkt-/Belegsuche sehen und verhalten sich damit
        # exakt wie bisher. Nur Kundenauswahl-Stellen schalten das gezielt ein.
        self.show_subtitle = show_subtitle
        self.group_alphabetically = group_alphabetically
        self._list_height = list_height if list_height is not None else self.DEFAULT_LIST_HEIGHT
        self._items: list[SearchableSelectItem] = []
        self._current_value = None
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(placeholder)
        self.help_label = QLabel("Aus Liste wählen oder Namen tippen.")
        self.help_label.setObjectName("sectionSubtitle")
        self.help_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.result_list = QListWidget()
        self._delegate = _TwoLineDelegate(self.result_list)
        self.result_list.setItemDelegate(self._delegate)
        self._collapse_result_list()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.search_input)
        layout.addWidget(self.help_label)
        layout.addWidget(self.result_list)

        self.search_input.textChanged.connect(self._filter_items)
        self.search_input.returnPressed.connect(self._handle_return_pressed)
        self.search_input.installEventFilter(self)
        self.result_list.itemClicked.connect(self._select_item)
        self.result_list.itemDoubleClicked.connect(self._select_item)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt-Signatur
        if obj is self.search_input and self.expand_on_typing and event.type() == QEvent.Type.MouseButtonPress:
            self.show_all()
        if obj is self.search_input and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Down and self.expand_on_typing and not self._is_expanded():
                self.show_all()
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and self._is_expanded():
                self._move_highlight(1 if key == Qt.Key.Key_Down else -1)
                return True
            if key == Qt.Key.Key_Escape:
                self._handle_escape()
                return True
        return super().eventFilter(obj, event)

    def _move_highlight(self, step: int) -> None:
        """Bewegt die Markierung in der Trefferliste, ohne die Textcursor-Tasten
        im Suchfeld zu beeintraechtigen (siehe eventFilter). Kein Umlaufen an den
        Raendern; ueberspringt Gruppenkoepfe und den Leer-Platzhalter."""
        count = self.result_list.count()
        if count == 0:
            return
        row = self.result_list.currentRow()
        row = row if row >= 0 else (-1 if step > 0 else count)
        next_row = row + step
        while 0 <= next_row < count:
            item = self.result_list.item(next_row)
            if _is_selectable(item):
                self.result_list.setCurrentRow(next_row)
                self.result_list.scrollToItem(item)
                return
            next_row += step

    def _handle_escape(self) -> None:
        """Klappt die Liste zu, ohne current_value()/selection_changed zu aendern."""
        self.result_list.clear()
        self._collapse_result_list()
        if self._current_value is None:
            return
        for searchable_item in self._items:
            if searchable_item.value == self._current_value:
                self.search_input.blockSignals(True)
                self.search_input.setText(searchable_item.label)
                self.search_input.blockSignals(False)
                return

    def _handle_return_pressed(self) -> None:
        row = self.result_list.currentRow()
        if row >= 0:
            item = self.result_list.item(row)
            if item is not None and _is_selectable(item):
                self._select_item(item)
                return
        self.select_first_visible_item()

    def _collapse_result_list(self) -> None:
        """Liste komplett einklappen, ohne dass Leerraum im Layout zurückbleibt."""
        self.result_list.setMaximumHeight(0)
        self.result_list.setVisible(False)
        self.updateGeometry()

    def _is_expanded(self) -> bool:
        # Nicht ueber result_list.isVisible() pruefen: Das haengt zusaetzlich davon
        # ab, ob das gesamte Fenster bereits angezeigt wurde (z. B. in Tests ohne
        # sichtbares Top-Level-Fenster immer False) - die tatsaechliche Quelle der
        # Wahrheit ist die von _expand_result_list/_collapse_result_list gesetzte Hoehe.
        return self.result_list.maximumHeight() > 0

    def _expand_result_list(self) -> None:
        self.result_list.setMaximumHeight(self._list_height)
        self.result_list.setVisible(True)
        self.updateGeometry()

    def set_items(self, items: Iterable[tuple]) -> None:
        self._items = [
            SearchableSelectItem(
                item[0],
                item[1],
                item[2] if len(item) >= 3 else "",
                item[3] if len(item) >= 4 else "",
                item[4] if len(item) >= 5 else "",
            )
            for item in items
        ]
        self._current_value = None
        self._filter_items(self.search_input.text())

    def current_value(self):
        return self._current_value

    def set_search_text(self, text: str) -> None:
        self.search_input.setText(text)

    def clear_selection(self, help_text: str | None = None) -> None:
        self._current_value = None
        self.search_input.setText("")
        if help_text is not None:
            self.help_label.setText(help_text)

    def visible_labels(self) -> list[str]:
        return [
            self.result_list.item(row).text()
            for row in range(self.result_list.count())
            if not self.result_list.item(row).isHidden()
        ]

    def select_value(self, value: object) -> None:
        for searchable_item in self._items:
            if searchable_item.value == value:
                self._current_value = searchable_item.value
                self.search_input.blockSignals(True)
                self.search_input.setText(searchable_item.label)
                self.search_input.blockSignals(False)
                self.result_list.clear()
                self._collapse_result_list()
                self.help_label.setText("Ausgewählt. Zum Ändern einfach neuen Namen tippen.")
                self.selection_changed.emit()
                return
        for row in range(self.result_list.count()):
            item = self.result_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == value:
                self.result_list.setCurrentRow(row)
                self._select_item(item)
                return
        self._current_value = None
        self.selection_changed.emit()

    def select_first_visible_item(self) -> None:
        for row in range(self.result_list.count()):
            item = self.result_list.item(row)
            if item.flags() & Qt.ItemFlag.ItemIsEnabled:
                self._select_item(item)
                return
        self.help_label.setText("Kein Treffer gefunden. Bitte Suchtext prüfen.")

    def _ordered_matches_with_groups(
        self, matches: list[SearchableSelectItem], text: str
    ) -> list[tuple[SearchableSelectItem, str]]:
        if not self.group_alphabetically:
            return [(item, item.group) for item in matches]
        if text.strip():
            # Waehrend aktiv gesucht wird, zaehlt Relevanz - keine Buchstaben-
            # Abschnitte. Gibt es beides, trennt eine Ueberschrift die Namen, die mit
            # dem Suchtext beginnen, von den weiteren Treffern.
            starts = [_rank(item, text) <= NAME_BEGINNT for item in matches]
            if all(starts) or not any(starts):
                return [(item, "") for item in matches]
            heading = f"Beginnt mit „{text.strip()}“"
            return [(item, heading if begins else "Weitere Treffer") for item, begins in zip(matches, starts)]
        # Zum Durchstoebern (leeres Suchfeld) alphabetisch sortieren, damit die
        # Buchstaben-Abschnitte tatsaechlich zusammenhaengend erscheinen - die
        # Reihenfolge von set_items() wird hier bewusst nicht vorausgesetzt.
        ordered = sorted(matches, key=lambda item: item.label.casefold())
        return [(item, _alpha_group(item.label)) for item in ordered]

    def show_all(self) -> None:
        """Liste aufklappen, auch ohne Suchtext (Klick ins Feld, Pfeil nach unten)."""
        if self._current_value is None and not self._is_expanded():
            self._expand_result_list()

    def _filter_items(self, text: str) -> None:
        self.result_list.clear()
        if self.expand_on_typing and not text.strip():
            self._collapse_result_list()
        else:
            self._expand_result_list()
        self.help_label.setText("Treffer in der Liste anklicken." if text.strip() else "Aus Liste wählen oder Namen tippen.")
        matches = filter_searchable_items(self._items, text)
        current_group = None
        for item, group in self._ordered_matches_with_groups(matches, text):
            if group and group != current_group:
                current_group = group
                group_item = QListWidgetItem(group)
                group_item.setFlags(Qt.ItemFlag.NoItemFlags)
                group_item.setData(Qt.ItemDataRole.UserRole, None)
                group_font = QFont(group_item.font())
                group_font.setBold(True)
                group_font.setPointSize(10)
                group_item.setFont(group_font)
                group_item.setForeground(QColor("#1d1d1f"))
                group_item.setBackground(QColor("#f5f5f7"))
                self.result_list.addItem(group_item)
            list_item = QListWidgetItem(item.label)
            list_item.setToolTip(item.detail)
            list_item.setData(Qt.ItemDataRole.UserRole, item.value)
            if self.show_subtitle and item.detail:
                list_item.setData(SUBTITLE_ROLE, item.detail)
            self.result_list.addItem(list_item)
        if not matches and text.strip():
            empty_item = QListWidgetItem("Kein Treffer gefunden")
            empty_item.setFlags(empty_item.flags() & ~Qt.ItemFlag.ItemIsSelectable & ~Qt.ItemFlag.ItemIsEnabled)
            self.result_list.addItem(empty_item)

        self._current_value = None
        if len(matches) == 1 and text.strip():
            self.help_label.setText("Eindeutiger Treffer. Mit Enter oder Klick auswählen.")
        self.selection_changed.emit()

    def _select_item(self, item: QListWidgetItem) -> None:
        if not (item.flags() & Qt.ItemFlag.ItemIsEnabled) or item.data(Qt.ItemDataRole.UserRole) is None:
            return
        self._current_value = item.data(Qt.ItemDataRole.UserRole)
        self.search_input.blockSignals(True)
        self.search_input.setText(item.text())
        self.search_input.blockSignals(False)
        self._collapse_result_list()
        self.help_label.setText("Ausgewählt. Zum Ändern einfach neuen Namen tippen.")
        self.selection_changed.emit()
