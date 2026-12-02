from datetime import date
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .components.format import euro
from ..kern.regeln.betrag import parse_euro_cents, parse_euro_cents_or_zero
from ..kern.regeln import status as status_regeln
from ..kern.regeln.zahlung import fusstext
from ..kern.regeln.beleg import BelegParameter, PfandRueckgabe, Position, berechne_beleg, nettopreis
from ..schemas import DepositReturnCreate, DocumentLineItem
from ..services.automation_service import verify_document_assets
from ..services.number_suggestion_service import suggest_document_number
from ..services.order_service import (
    create_order_delivery_order,
    create_order_invoice,
    delivery_note_content,
    delivery_note_matches_order,
    get_order,
    linked_documents,
    list_active_orders,
    order_delivery_fee_cents,
    line_vat_rate,
    resolve_line_unit_price,
)
from ..services.belegausgabe_service import beleg_ausgeben
from ..services.customer_service import lieferhinweise_uebernehmen
from ..services.company_profile_service import get_company_profile
from ..services.document_service import bestellnummer_hinweis, kunden_rechnungsbezug
from ..services.e_invoice_service import e_invoice_hints
from ..services.settings_service import get_auto_outputs, get_payment_term_days, is_e_invoice_enabled
from .background_task import BackgroundTask
from .components.message_bar import report
from .date_input import DateInput, to_display_date
from ..kern.regeln import begriffe
from ..kern.regeln.lieferpauschale import lieferpauschale_vorschlag, traeger
from ..services.settings_service import get_fee_cents, get_fee_threshold, is_auto_fee_enabled
from .components.leergut import LeergutErfassung
from ..services.deposit_service import lieferschein_pfandstufen
from .file_open import open_in_file_manager
from .layouts import LinkedDocumentsLabel, NumberSuggestionHint, bind_table_height, ContentSurface, PageHeader, ResponsiveSplitter, WorkspaceCard, configure_form_layout, set_button_role
from .searchable_select import SearchableSelect


DOCUMENT_WORKFLOW_ACTIONS = {
    "suggestDocumentNumberButton": "Nummer vorschlagen",
    "removeDocumentLineButton": "Markierten Artikel entfernen",
}
DOCUMENT_WORKFLOW_BUTTON_ROLES = {
    "suggestDocumentNumberButton": "quiet",
    "removeDocumentLineButton": "danger",
}
DOCUMENT_LINE_COLUMNS = ("Artikel", "Menge", "Preis je Stück €", "Pfand je Stück €", "Summe €", "Vermerk")
# Zwischenueberschrift (z. B. zweiter Lieferort): nur Text, ohne Betraege.
HEADING_ROLE = Qt.ItemDataRole.UserRole + 7
# Menge vor "nicht lieferbar" - damit ein zweiter Klick sie wiederherstellt.
ORIGINAL_QUANTITY_ROLE = Qt.ItemDataRole.UserRole + 8
NICHT_LIEFERBAR = "nicht lieferbar"
# Vorbelegung des Betragsfelds; ueber die Haekchen-Checkbox bleibt die Pauschale
# an/aus, der Betrag selbst ist danach frei aenderbar (z. B. 4,50 EUR).
# Nur noch Rueckfall ohne Datenbank; der Betrag kommt aus den Einstellungen (5,90 EUR).
DEFAULT_DELIVERY_FEE_CENTS = 590
# Artikelbezug unsichtbar an der Zeile, wie der Steuersatz (UserRole).
PRODUCT_ID_ROLE = Qt.ItemDataRole.UserRole + 1


def _format_euro_amount(cents: int) -> str:
    return f"{cents / 100:.2f}".replace(".", ",")


@dataclass(frozen=True, slots=True)
class DocumentCreationRequest:
    order_id: int
    document_number: str
    line_items: tuple[DocumentLineItem, ...]
    deposit_returns: tuple[DepositReturnCreate, ...]
    delivery_fee_enabled: bool
    note: str | None
    assets: frozenset[str]
    delivery_fee_cents: int = DEFAULT_DELIVERY_FEE_CENTS
    datev_upload_dir: Path | None = None
    document_date: str | None = None
    # Nur Lieferschein: Lieferhinweise aus dem Kundenstamm, ggf. geaendert zurueckschreiben.
    customer_delivery_notes: str | None = None
    save_notes_to_customer: bool = False


@dataclass(frozen=True, slots=True)
class DocumentCreationResult:
    document_id: int
    document_number: str
    excel_path: str
    pdf_path: str
    excel_exists: bool
    pdf_exists: bool
    output_warnings: tuple[str, ...] = ()


def _create_document_in_background(session_factory, document_creator, request: DocumentCreationRequest) -> DocumentCreationResult:
    """Beleg speichern, danach die gewuenschten Dateien erzeugen (Belegausgabe).

    Der Beleg ist der Datensatz: Er bleibt gespeichert, auch wenn eine Datei nicht
    erzeugt werden kann (z. B. in Excel geoeffnet) - dann gibt es einen Hinweis und
    die Datei laesst sich spaeter auf der Karte erzeugen."""
    session = session_factory()
    try:
        document = document_creator(session, request)
        produced: set[str] = set()
        warnings: list[str] = []
        for asset in sorted(request.assets, key=lambda name: name != "pdf"):
            try:
                beleg_ausgeben(session, document.id, asset, datev_upload_dir=request.datev_upload_dir)
                produced.add(asset)
            except Exception as error:  # noqa: BLE001 - der Beleg selbst ist gespeichert
                session.rollback()
                warnings.append(f"{'PDF' if asset == 'pdf' else 'Excel'} konnte nicht erzeugt werden: {error}")
        verification = verify_document_assets(session, document.id, expected_assets=produced)
        if not verification.ok:
            failed_checks = "; ".join(check.message for check in verification.checks if not check.ok)
            raise RuntimeError(f"Belegprüfung fehlgeschlagen: {failed_checks or 'Erwartete Datei fehlt.'}")
        return DocumentCreationResult(
            document_id=document.id,
            document_number=document.document_number,
            excel_path=document.excel_path,
            pdf_path=document.pdf_path,
            excel_exists=Path(document.excel_path).is_file(),
            pdf_exists=Path(document.pdf_path).is_file(),
            output_warnings=tuple(warnings),
        )
    finally:
        session.close()


class DocumentWorkflowPanel(QWidget):
    back_requested = Signal()
    document_created = Signal(int)
    document_type = ""
    document_singular = ""
    page_title = ""
    number_label = ""
    note_label = "Freitext"
    shows_customer_delivery_notes = False
    default_note_text = ""
    create_excel_button_text = ""
    create_pdf_button_text = ""
    create_both_button_text = ""
    show_work_overview_button = False
    creation_action = status_regeln.LIEFERSCHEIN_ERSTELLEN
    # Kommt die Seite aus einer bestimmten Bestellung (Dialog, Ruecklauf), gibt es
    # nichts zu wechseln - der Knopf "Andere Bestellung waehlen" lenkte dort nur ab.
    allow_order_change = True
    page_subtitle = "Mengen, Preise und Pfand aus der Bestellung prüfen, dann den Beleg erstellen."

    def __init__(self, session_factory=None, datev_upload_dir: Path | None = None) -> None:
        super().__init__()
        self.session_factory = session_factory
        self.creation_block_reason: str | None = None
        # Kommt aus der App-Konfiguration statt aus dem Startordner: Unter Windows
        # per Verknuepfung gestartet, waere ``Path.cwd()`` ein beliebiger Ort.
        self.datev_upload_dir = datev_upload_dir
        self.order_ids_by_row = {}
        self.current_order_id = None
        self.last_excel_path: Path | None = None
        self.last_pdf_path: Path | None = None
        self._document_task = BackgroundTask(self)

        self.order_select = SearchableSelect("Kunde, Bestellnummer oder Lieferdatum suchen")
        self.order_select.search_input.setObjectName("tableSearchField")
        self.order_select.setMaximumHeight(180)

        self.order_summary = QLabel("Noch keine Bestellung ausgewählt.")
        self.order_summary.setObjectName("sectionSubtitle")
        self.order_summary.setWordWrap(True)
        self.linked_documents_label = LinkedDocumentsLabel()
        self.linked_documents_label.document_requested.connect(lambda path: self._open_local_file(Path(path)))
        self.document_number = QLineEdit()
        self.document_number.setPlaceholderText(self.number_label)
        # Rechnungsdatum (Ausstellung), vorbelegt mit heute; das Lieferdatum bleibt das
        # der Bestellung. Nur bei Rechnungen sichtbar (§ 14 UStG: beide Daten).
        self.document_date = DateInput(date.today().isoformat())
        self.document_date.setMaximumWidth(320)
        self.number_hint = NumberSuggestionHint(self.document_number)
        self.suggest_document_number_button = self._button("suggestDocumentNumberButton")
        # Ob ueberhaupt eine Pauschale berechnet wird, bleibt ein Haken; der Betrag ist
        # aber frei einstellbar (mal 3,90, mal 4,50 oder mehr) statt fest auf 3,90 EUR.
        self.delivery_fee_checkbox = QCheckBox("Lieferpauschale berechnen")
        self.delivery_fee_amount = QLineEdit(_format_euro_amount(DEFAULT_DELIVERY_FEE_CENTS))
        self.delivery_fee_amount.setPlaceholderText(_format_euro_amount(DEFAULT_DELIVERY_FEE_CENTS))
        self.delivery_fee_amount.setMaximumWidth(90)
        self.delivery_fee_amount.setEnabled(False)
        self.document_note = QLineEdit()
        self.document_note.setPlaceholderText(self.default_note_text)
        # Lieferanweisungen aus dem Kundenstamm (nur Lieferschein): hier sichtbar und
        # aenderbar; mit dem Haken gelten Aenderungen auch fuer die naechsten Lieferungen.
        self.customer_delivery_notes = QLineEdit()
        self.customer_delivery_notes.setPlaceholderText("z. B. Kellerabgang links, Leergut in der Garage")
        self.customer_delivery_notes.setToolTip(
            "Lieferhinweise aus dem Kundenstamm, für Fahrer und Tourliste. Werden nicht auf den Lieferschein gedruckt."
        )
        # Ein Klick statt Abtippen: interne Lieferhinweise bewusst auf den Lieferschein (Familie Wagner).
        self.copy_notes_to_document_button = QPushButton("Auf Lieferschein drucken")
        set_button_role(self.copy_notes_to_document_button, "secondary")
        self.copy_notes_to_document_button.setToolTip(
            "Text der Lieferhinweise in den Hinweis auf dem Lieferschein übernehmen - der Kunde sieht ihn dann."
        )
        self.copy_notes_to_document_button.setEnabled(False)
        self.copy_notes_to_document_button.clicked.connect(self.copy_delivery_notes_to_document)
        self.customer_delivery_notes.textChanged.connect(
            lambda text: self.copy_notes_to_document_button.setEnabled(bool(text.strip()))
        )
        self.save_notes_to_customer = QCheckBox("Änderungen im Kundenstamm speichern")
        self.save_notes_to_customer.setChecked(True)
        self.save_notes_to_customer.setToolTip(
            "Lieferhinweise und Hinweis auf dem Lieferschein beim Kunden übernehmen. "
            "Ohne Haken gilt eine Änderung nur für diesen Lieferschein."
        )
        self.lines_table = QTableWidget(0, len(DOCUMENT_LINE_COLUMNS))
        self.lines_table.setHorizontalHeaderLabels(DOCUMENT_LINE_COLUMNS)
        # Artikelnamen bekommen den Platz, Zahlen nur so viel wie noetig (vorher abgeschnitten).
        self.lines_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.lines_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        bind_table_height(self.lines_table, min_rows=4, max_rows=14)
        # Leergut getrennt vom Vollgut: je Pfandstufe eine Zeile, nur Anzahl eintippen.
        self.leergut = LeergutErfassung()
        self.returns_table = self.leergut.table
        self.total_label = QLabel("Gesamtsumme: 0,00 €")
        self.total_label.setObjectName("stepTitle")
        self.total_breakdown_label = QLabel("")
        self.total_breakdown_label.setObjectName("totalBreakdown")
        self.status_label = QLabel("Bestellung auswählen, Artikel prüfen, dann als Excel oder PDF erstellen.")
        self.status_label.setObjectName("muted")
        # Lange Hinweise umbrechen statt die Seite zu verbreitern (150 % Skalierung).
        self.status_label.setWordWrap(True)
        self.result_label = QLabel("Noch keine Datei erstellt.")
        self.result_label.setObjectName("sectionSubtitle")
        self.result_label.setWordWrap(True)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        surface = ContentSurface()
        root_layout.addWidget(surface)
        layout = surface.layout

        page_action = None
        if self.show_work_overview_button:
            self.back_button = QPushButton("Zurück zur Übersicht")
            self.back_button.setObjectName("secondaryActionButton")
            set_button_role(self.back_button, "quiet")
            self.back_button.clicked.connect(lambda _checked=False: self.back_requested.emit())
            page_action = self.back_button

        layout.addWidget(
            PageHeader(self.page_title or self.document_type, "", page_action)
        )

        body = ResponsiveSplitter()
        layout.addWidget(body)

        order_box, order_layout = self._section(
            "Kundenbestellung suchen",
            "Kunde, Bestellnummer oder Lieferdatum eingeben. Danach diese Bestellung verwenden.",
            tone="route",
        )
        self.order_box = order_box
        order_layout.addWidget(self.order_select)
        self.refresh_button = QPushButton("Liste aktualisieren")
        self.load_button = QPushButton("Diese Bestellung verwenden")
        self.reset_order_button = QPushButton("Suche zurücksetzen")
        set_button_role(self.refresh_button, "quiet")
        set_button_role(self.load_button, "secondary")
        set_button_role(self.reset_order_button, "quiet")
        # Hauptaktion auf eigener Zeile, Nebenaktionen darunter: haelt die Suchspalte schmal.
        order_layout.addWidget(self.load_button)
        refresh_row = QHBoxLayout()
        refresh_row.addWidget(self.refresh_button)
        refresh_row.addWidget(self.reset_order_button)
        refresh_row.addStretch()
        order_layout.addLayout(refresh_row)
        body.addWidget(order_box)

        document_box, document_layout = self._section(
            "Artikel und Beträge prüfen",
            "Nur Beleg-Korrektur: Diese Änderungen speichern keine neue Vorlage im Kundenordner.",
            tone="document",
        )
        document_layout.addWidget(self.order_summary)
        document_layout.addWidget(self.linked_documents_label)
        self.change_order_button = QPushButton("Andere Bestellung wählen")
        self.change_order_button.setObjectName("secondaryActionButton")
        set_button_role(self.change_order_button, "quiet")
        self.change_order_button.setVisible(False)
        change_order_row = QHBoxLayout()
        change_order_row.addWidget(self.change_order_button)
        change_order_row.addStretch()
        document_layout.addLayout(change_order_row)

        self.create_both_button = QPushButton(self.create_both_button_text)
        self.create_both_button.setObjectName("primaryAction")
        set_button_role(self.create_both_button, "primary")

        # Artikel und Leergut stehen untereinander statt in Reitern: Im Reiter "Pfand"
        # wurde die Rueckgabe leicht uebersehen (Rueckmeldung 2026-11-08).
        articles_title = QLabel("Artikel (Vollgut)")
        articles_title.setObjectName("subsectionTitle")
        document_layout.addWidget(articles_title)
        document_layout.addWidget(self.lines_table)
        line_action_row = QHBoxLayout()
        # Christiane (30.11.2026): Zwischenueberschrift fuer einen zweiten Lieferort und
        # "nicht lieferbar" neben der Summe, wie auf ihren Belegen.
        self.add_heading_button = QPushButton("Überschrift einfügen")
        set_button_role(self.add_heading_button, "secondary")
        self.add_heading_button.clicked.connect(self.add_heading_line)
        self.not_available_button = QPushButton("Nicht lieferbar")
        set_button_role(self.not_available_button, "secondary")
        self.not_available_button.setToolTip(
            "Markierte Zeile auf Menge 0 setzen und „nicht lieferbar“ vermerken. "
            "Ein zweiter Klick stellt die Menge wieder her."
        )
        self.not_available_button.clicked.connect(self.mark_selected_not_available)
        self.add_surcharge_button = QPushButton("Zuschlag hinzufügen")
        set_button_role(self.add_surcharge_button, "secondary")
        self.add_surcharge_button.setToolTip("Zeile für einen Zuschlag, z. B. Stockwerkszuschlag; Text und Betrag änderbar")
        self.add_surcharge_button.clicked.connect(self.add_surcharge_line)
        line_action_row.addWidget(self.add_heading_button)
        line_action_row.addWidget(self.not_available_button)
        line_action_row.addWidget(self.add_surcharge_button)
        self.remove_line_button = QPushButton(DOCUMENT_WORKFLOW_ACTIONS["removeDocumentLineButton"])
        self.remove_line_button.setObjectName("dangerAction")
        set_button_role(self.remove_line_button, "danger")
        line_action_row.addStretch()
        line_action_row.addWidget(self.remove_line_button)
        document_layout.addLayout(line_action_row)

        self.leergut_box = WorkspaceCard("↩ Leergut zurück", tone="leergut")
        self.leergut_box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        leergut_hint = QLabel(
            "Leere Kisten, die der Kunde zurückgegeben hat – ihr Pfand wird abgezogen. "
            "Je Pfandstufe nur die Anzahl eintippen."
        )
        leergut_hint.setObjectName("sectionSubtitle")
        leergut_hint.setWordWrap(True)
        self.leergut_box.layout.addWidget(leergut_hint)
        self.leergut_box.layout.addWidget(self.leergut)
        document_layout.addWidget(self.leergut_box)

        total_bar = QWidget()
        total_bar.setObjectName("totalBar")
        self.total_bar = total_bar
        total_layout = QHBoxLayout(total_bar)
        # Innenabstand im Layout: Das Stylesheet-Padding wirkt bei einem schlichten
        # QWidget nicht, die Summe stand sonst halb auf dem Rahmen.
        total_layout.setContentsMargins(14, 8, 14, 8)
        total_layout.addWidget(self.total_breakdown_label)
        total_layout.addStretch()
        total_layout.addWidget(self.total_label)

        self.create_excel_button = QPushButton(self.create_excel_button_text)
        self.create_pdf_button = QPushButton(self.create_pdf_button_text)
        self.open_excel_button = QPushButton("Excel öffnen")
        self.open_pdf_button = QPushButton("PDF öffnen")
        set_button_role(self.create_excel_button, "secondary")
        set_button_role(self.create_pdf_button, "secondary")
        set_button_role(self.open_excel_button, "quiet")
        set_button_role(self.open_pdf_button, "quiet")
        self.open_excel_button.setEnabled(False)
        self.open_pdf_button.setEnabled(False)
        self.more_output_box = QGroupBox("Dateien (normalerweise nicht nötig)")
        self.more_output_box.setCheckable(True)
        self.more_output_box.setChecked(False)
        # Zugeklappt nur die Titelzeile, kein leerer Rahmen.
        self.more_output_box.setFlat(True)
        self.more_output_box.toggled.connect(lambda checked: self.more_output_box.setFlat(not checked))
        more_output_layout = QVBoxLayout(self.more_output_box)
        normal_hint = QLabel("Normalerweise reicht der Hauptknopf. Welche Dateien entstehen, steht unter Verwaltung → Einstellungen.")
        normal_hint.setObjectName("sectionSubtitle")
        normal_hint.setWordWrap(True)
        more_output_layout.addWidget(normal_hint)
        secondary_action_row = QHBoxLayout()
        secondary_action_row.addWidget(self.create_excel_button)
        secondary_action_row.addWidget(self.create_pdf_button)
        # Ein Hauptweg pro Beleg: immer Excel + PDF zusammen. Teil-Exporte fuehrten
        # zu Belegen mit nur einer Datei; fehlende Dateien erzeugt das Belegarchiv
        # gezielt aus dem gespeicherten Belegstand neu.
        self.create_excel_button.setVisible(False)
        self.create_pdf_button.setVisible(False)
        secondary_action_row.addWidget(self.open_excel_button)
        secondary_action_row.addWidget(self.open_pdf_button)
        secondary_action_row.addStretch()
        more_output_layout.addLayout(secondary_action_row)
        more_output_layout.addWidget(self.result_label)
        # Inhalt nur zeigen, wenn aufgeklappt (Haken im Titel).
        for child in (normal_hint, self.result_label, self.open_excel_button, self.open_pdf_button):
            child.setVisible(False)
            self.more_output_box.toggled.connect(child.setVisible)
        document_layout.addWidget(self.more_output_box)
        document_layout.addWidget(total_bar)

        finish_bar = QWidget()
        finish_bar.setObjectName("documentFinishBar")
        self.finish_bar = finish_bar
        self.document_layout = document_layout
        finish_outer = QVBoxLayout(finish_bar)
        finish_outer.setContentsMargins(14, 10, 14, 10)
        finish_outer.setSpacing(8)
        finish_layout = QHBoxLayout()
        finish_outer.addLayout(finish_layout)
        finish_form = QFormLayout()
        configure_form_layout(finish_form)
        document_number_row = QHBoxLayout()
        document_number_row.addWidget(self.document_number)
        document_number_row.addWidget(self.suggest_document_number_button)
        finish_form.addRow(self.number_label, document_number_row)
        finish_form.addRow("", self.number_hint)
        finish_form.addRow("Rechnungsdatum", self.document_date)
        is_invoice = self.document_singular == "Rechnung"
        self.document_date.setVisible(is_invoice)
        if is_invoice:
            self.document_date.dateChanged.connect(self._refresh_payment_hint_preview)
        label = finish_form.labelForField(self.document_date)
        if label is not None:
            label.setVisible(is_invoice)
        delivery_fee_row = QHBoxLayout()
        delivery_fee_row.addWidget(self.delivery_fee_checkbox)
        delivery_fee_row.addWidget(self.delivery_fee_amount)
        delivery_fee_row.addWidget(QLabel("€"))
        # Automatischer Vorschlag (Vorschlag Automationen 3.4 a): sichtbar, ueberschreibbar.
        self.delivery_fee_hint = QLabel("")
        self.delivery_fee_hint.setObjectName("muted")
        # Eigene Zeile mit Umbruch: Neben Haken und Betrag machte der ganze Satz die
        # Seite bei 150 % Skalierung breiter als das Fenster.
        self.delivery_fee_hint.setWordWrap(True)
        delivery_fee_row.addStretch()
        finish_form.addRow("Lieferpauschale", delivery_fee_row)
        finish_form.addRow("", self.delivery_fee_hint)
        # Ein Klick auf den Haken ist eine Entscheidung - dann schlaegt das Programm nichts mehr vor.
        self.delivery_fee_checkbox.clicked.connect(self._fee_decided_by_user)
        finish_layout.addLayout(finish_form, 1)
        finish_layout.addWidget(self.create_both_button)
        # Der Hinweistext bekommt die ganze Breite unter Formular und Knopf: Neben dem
        # Knopf war der vorbelegte Zahlungshinweis bei 150 % Skalierung abgeschnitten.
        self.customer_notes_box = QWidget()
        customer_notes_row = QHBoxLayout(self.customer_notes_box)
        customer_notes_row.setContentsMargins(0, 0, 0, 0)
        customer_notes_row.setSpacing(10)
        customer_notes_row.addWidget(QLabel("Lieferhinweise (Fahrer, nicht gedruckt)"))
        customer_notes_row.addWidget(self.customer_delivery_notes, 1)
        customer_notes_row.addWidget(self.copy_notes_to_document_button)
        self.customer_notes_box.setVisible(self.shows_customer_delivery_notes)
        finish_outer.addWidget(self.customer_notes_box)
        note_row = QHBoxLayout()
        note_row.setSpacing(10)
        note_row.addWidget(QLabel(self.note_label))
        note_row.addWidget(self.document_note, 1)
        finish_outer.addLayout(note_row)
        self.save_notes_to_customer.setVisible(self.shows_customer_delivery_notes)
        finish_outer.addWidget(self.save_notes_to_customer)
        document_layout.addWidget(finish_bar)

        body.addWidget(document_box)
        body.setStretchFactor(0, 1)
        body.setStretchFactor(1, 2)
        layout.addStretch()
        layout.addWidget(self.status_label)

        self.refresh_button.clicked.connect(self.refresh_orders)
        self.load_button.clicked.connect(self.load_selected_order)
        self.reset_order_button.clicked.connect(self.reset_order_selection)
        self.change_order_button.clicked.connect(self.reset_order_selection)
        self.suggest_document_number_button.clicked.connect(self.apply_suggested_document_number)
        self.document_number.textChanged.connect(self._update_suggest_button)
        self._update_suggest_button()
        self.remove_line_button.clicked.connect(self.remove_selected_line)
        self.create_both_button.clicked.connect(self.create_complete_document)
        self.create_excel_button.clicked.connect(self.create_excel_document)
        self.create_pdf_button.clicked.connect(self.create_pdf_document)
        self.open_excel_button.clicked.connect(lambda: self._open_local_file(self.last_excel_path))
        self.open_pdf_button.clicked.connect(lambda: self._open_local_file(self.last_pdf_path))
        self.lines_table.itemChanged.connect(self.update_total)
        self.lines_table.currentCellChanged.connect(self._update_not_available_button)
        self.leergut.changed.connect(self.update_total)
        self.delivery_fee_checkbox.toggled.connect(self.delivery_fee_amount.setEnabled)
        # Umschalten rechnet nur neu - die Automatik darf eine Hand-Entscheidung nicht kippen.
        self.delivery_fee_checkbox.toggled.connect(lambda _checked: self.update_total(apply_automatic=False))
        self.delivery_fee_amount.textChanged.connect(self.update_total)
        self.refresh_master_data()
        self.refresh_orders()

    def detach_footer(self) -> QWidget:
        """Summe und Abschlussleiste herausloesen, damit ein Dialog sie fest unten zeigt.

        Im Dialog rollt der restliche Inhalt; Belegnummer, Summe und der Knopf
        zum Erstellen bleiben so auch auf kleinen oder skalierten Bildschirmen
        immer sichtbar (vorher lagen sie unter der Windows-Taskleiste).
        """
        footer = QWidget()
        footer.setObjectName("documentDialogFooter")
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(16, 8, 16, 12)
        footer_layout.setSpacing(8)
        for part in (self.total_bar, self.finish_bar):
            self.document_layout.removeWidget(part)
            footer_layout.addWidget(part)
        return footer

    def _button(self, object_name: str) -> QPushButton:
        return set_button_role(
            QPushButton(DOCUMENT_WORKFLOW_ACTIONS[object_name]),
            DOCUMENT_WORKFLOW_BUTTON_ROLES[object_name],
        )

    def _section(self, title: str, subtitle: str = "", tone: str = "default", kicker: str = "") -> tuple[QWidget, QVBoxLayout]:
        box = WorkspaceCard(title, "", tone=tone)
        return box, box.layout

    def refresh_master_data(self) -> None:
        return

    def refresh_orders(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        session = self.session_factory()
        try:
            # Gleiche Reihenfolge wie auf dem Lieferschein: haeufigste Pfandstufe zuerst.
            self.leergut.set_stages(lieferschein_pfandstufen(session))
            orders = list_active_orders(session)
        finally:
            session.close()
        self.order_ids_by_row = {}
        self.order_select.set_items(
            (
                (
                    f"{order.order_number} | {order.customer.name} | Lieferung {to_display_date(order.delivery_date)}",
                    order.id,
                    f"{status_regeln.anzeige(order.status)} {order.delivery_slot or ''}",
                )
                for order in orders
            )
        )
        self.status_label.setText(f"{len(orders)} Bestellungen für die Suche geladen.")

    def load_selected_order(self) -> None:
        order_id = self.order_select.current_value()
        if order_id is None or self.session_factory is None:
            self.status_label.setText("Bitte zuerst eine Bestellung auswählen.")
            return
        self.select_order(order_id)

    def reset_order_selection(self) -> None:
        self.current_order_id = None
        self.order_box.setVisible(True)
        self.change_order_button.setVisible(False)
        self.order_select.clear_selection()
        self.order_summary.setText("Noch keine Bestellung ausgewählt.")
        self.lines_table.setRowCount(0)
        self.leergut.clear()
        self._customer_prices_net = False
        self.document_number.clear()
        self.number_hint.set_suggestion(None)
        self.document_note.clear()
        self.customer_delivery_notes.clear()
        self.save_notes_to_customer.setChecked(True)
        self.delivery_fee_checkbox.setChecked(False)
        self.delivery_fee_amount.setText(_format_euro_amount(DEFAULT_DELIVERY_FEE_CENTS))
        self._fee_auto = None  # (ab_traegern) solange das Programm vorschlagen darf
        self.delivery_fee_hint.setText("")
        self.last_excel_path = None
        self.last_pdf_path = None
        self.open_excel_button.setEnabled(False)
        self.open_pdf_button.setEnabled(False)
        self.result_label.setText("Noch keine Datei erstellt.")
        self.total_label.setText("Gesamtsumme: 0,00 €")
        self.status_label.setText("Bitte Kundenbestellung suchen und verwenden.")
        self._apply_creation_block(None)
        self.linked_documents_label.set_links(None, [])

    def select_order(self, order_id: int) -> None:
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            order = get_order(session, order_id)
            self.current_order_id = order.id
            self.order_box.setVisible(False)
            self.change_order_button.setVisible(self.allow_order_change)
            self.order_summary.setText(
                "Ausgewählte Bestellung: "
                f"{order.order_number} | {order.customer.name} | Lieferung {to_display_date(order.delivery_date)} | "
                f"{len(order.lines)} Positionen"
            )
            self.lines_table.setRowCount(0)
            self.leergut.clear()
            self._customer_prices_net = bool(getattr(order.customer, "prices_net", False))
            self.document_note.setText(self._default_note_for_order(order))
            self.customer_delivery_notes.setText(getattr(order.customer, "delivery_notes", None) or "")
            source_hint = self._fill_from_delivery_note(session, order)
            if source_hint is None:
                # Zentraler Preis zum Zeitpunkt des Belegs; nur Sonderpreise bleiben.
                for line in order.lines:
                    self._append_line(
                        line.product_name,
                        line.quantity,
                        resolve_line_unit_price(line),
                        line.deposit_cents,
                        line_vat_rate(line),
                        getattr(line, "product_id", None),
                    )
                for deposit_return in order.deposit_returns:
                    self._append_return(deposit_return.name, deposit_return.quantity, deposit_return.deposit_cents)
                # Fester Zuschlag des Kunden (z. B. Stockwerk) - aus dem Lieferschein kommt er schon mit.
                self._apply_customer_surcharge(order.customer)
                fee_hint = self._apply_delivery_fee_from_existing_documents(session, order.id)
                if not fee_hint:
                    self._start_automatic_fee(session, order.customer)
                source_hint = "Positionen aus der Bestellung übernommen. Bitte prüfen und unten erstellen." + fee_hint
            self.status_label.setText(source_hint)
            self._apply_creation_block(getattr(order, "status", None))
            self.linked_documents_label.set_links(order.order_number, linked_documents(session, order.id))
            if self.creation_block_reason is None:
                self._prefill_document_number(session)
        finally:
            session.close()

    def _fill_from_delivery_note(self, session, order) -> str | None:
        """Lieferschein-Panels fuellen immer aus der Bestellung (``None``)."""
        return None

    def _apply_creation_block(self, order_status: str | None) -> None:
        """Gesperrte Erstellung sichtbar machen statt erst beim Klick scheitern zu lassen."""
        self.creation_block_reason = status_regeln.sperrgrund(order_status, self.creation_action)
        for button in (self.create_both_button, self.create_excel_button, self.create_pdf_button):
            button.setEnabled(self.creation_block_reason is None)
            button.setToolTip(self.creation_block_reason or "")
        if self.creation_block_reason:
            self.status_label.setText(
                f"{self.document_singular} kann nicht mehr erstellt werden: {self.creation_block_reason}"
            )

    def create_excel_document(self) -> None:
        self.create_document({"excel"})

    def create_pdf_document(self) -> None:
        self.create_document({"pdf"})

    def create_complete_document(self) -> None:
        # Hauptknopf: Beleg speichern und die Dateien laut Einstellungen erzeugen.
        self.create_document(self.auto_assets())

    def auto_assets(self) -> set[str]:
        """Dateien, die beim Erstellen automatisch entstehen (Verwaltung -> Einstellungen)."""
        if self.session_factory is None:
            return set()
        session = self.session_factory()
        try:
            return get_auto_outputs(session, self.document_singular or "Lieferschein")
        finally:
            session.close()

    def create_document(self, assets: set[str]) -> None:
        asset_label = self._created_asset_label(assets)
        if self.current_order_id is None:
            self.load_selected_order()
        if self.current_order_id is None:
            message = "Bitte zuerst eine Bestellung auswählen."
            self.status_label.setText(message)
            QMessageBox.warning(self, f"{self._document_name()} erstellen", message)
            return
        if self.session_factory is None:
            message = "Keine Datenbankverbindung vorhanden."
            self.status_label.setText(message)
            QMessageBox.critical(self, "Erstellung fehlgeschlagen", message)
            return
        if self.creation_block_reason:
            QMessageBox.warning(self, f"{self._document_name()} erstellen", self.creation_block_reason)
            return
        try:
            request = self._document_creation_request(assets)
        except Exception as error:
            self._show_document_creation_error(asset_label, error)
            return
        if not self._confirm_before_creation(request):
            return
        self._start_document_creation(request, asset_label)

    def _confirm_before_creation(self, request: DocumentCreationRequest) -> bool:
        """Zusammenfassung wie in Dolibarr vor allem, was sich nicht zuruecknehmen laesst."""
        labels = {"pdf": "PDF", "excel": "Excel"}
        produced = " und ".join(labels[asset] for asset in sorted(request.assets, key=lambda name: name != "pdf"))
        self._output_hint = (
            f"Der Beleg wird gespeichert, {produced} wird im Kundenordner abgelegt."
            if produced
            else "Der Beleg wird gespeichert. PDF oder Excel jederzeit über die Belegkarte."
        )
        session = self.session_factory()
        try:
            order = get_order(session, request.order_id)
            customer = order.customer
            customer_name = customer.name
            hints = []
            reference_line = ""
            master_update = self._customer_note_changes(customer, request)
            if self.document_singular == "Rechnung":
                reference_line = kunden_rechnungsbezug(customer, order.customer_order_reference).kopfzeile()
                order_hint = bestellnummer_hinweis(customer, order)
                if order_hint:
                    hints.append(order_hint)
                if is_e_invoice_enabled(session):
                    # Vorabpruefung wie Odoo: alle Luecken der E-Rechnung auf einmal nennen.
                    hints += e_invoice_hints(get_company_profile(session), customer)
        finally:
            session.close()
        summary = self._creation_summary(request, customer_name)
        if reference_line:
            summary += f"\n{reference_line}"
        if hints:
            summary += "\n\nHinweise zur Rechnung:\n" + "\n".join(f"• {hint}" for hint in hints)
        if master_update:
            summary += "\n\nIm Kundenstamm wird geändert: " + ", ".join(master_update)
        if self.confirm_document_summary(summary):
            return True
        self.status_label.setText(f"{self.document_singular} nicht erstellt.")
        return False

    @staticmethod
    def _customer_note_changes(customer, request: DocumentCreationRequest) -> list[str]:
        """Welche Lieferanweisungen das Erstellen im Kundenstamm aendert (fuer die Rueckfrage)."""
        if not request.save_notes_to_customer:
            return []
        changes = []
        for label, old, new in (
            ("Lieferhinweise", getattr(customer, "delivery_notes", None), request.customer_delivery_notes),
            ("Hinweis auf Lieferschein", getattr(customer, "delivery_document_note", None), request.note),
        ):
            if ((old or "").strip() or None) != ((new or "").strip() or None):
                changes.append(label)
        return changes

    def _creation_summary(self, request: DocumentCreationRequest, customer_name: str) -> str:
        totals = berechne_beleg(
            positionen=[
                Position(
                    item.name,
                    item.quantity,
                    self._vorschau_preis(item.unit_price_cents, item.vat_rate_percent / 100),
                    item.deposit_cents,
                    item.vat_rate_percent / 100,
                )
                for item in request.line_items
            ],
            ruecknahmen=[
                PfandRueckgabe(item.name, item.quantity, item.deposit_cents) for item in request.deposit_returns
            ],
            parameter=self._vorschau_parameter(request.delivery_fee_enabled, request.delivery_fee_cents),
        )
        delivered = sum(1 for item in request.line_items if item.quantity > 0)
        fee = (
            f"Lieferpauschale {self._format_euro_cents(request.delivery_fee_cents)}"
            if request.delivery_fee_enabled
            else "ohne Lieferpauschale"
        )
        lines = [
            f"{self.document_singular} {request.document_number} für {customer_name}",
            f"{delivered} Positionen mit Menge, {len(request.deposit_returns)} Zeilen Leergut zurück, {fee}",
            f"Gesamt: {self._format_euro_cents(totals.brutto_cents)}"
            + (" (Netto-Preise, MwSt. obendrauf)" if self._customer_prices_net else ""),
        ]
        return "\n".join(lines)

    def confirm_document_summary(self, summary: str) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(f"{self.document_singular} erstellen?")
        box.setText(summary)
        box.setInformativeText(getattr(self, "_output_hint", "Der Beleg wird gespeichert."))
        create_button = box.addButton("Erstellen", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(create_button)
        box.exec()
        return box.clickedButton() == create_button

    def _document_creation_request(self, assets: set[str]) -> DocumentCreationRequest:
        if self.current_order_id is None:
            raise ValueError("Bitte zuerst eine Bestellung auswählen.")
        return DocumentCreationRequest(
            order_id=self.current_order_id,
            document_number=self.document_number.text().strip(),
            line_items=tuple(self._line_items_from_table()),
            deposit_returns=tuple(self._deposit_returns_from_table()),
            delivery_fee_enabled=self._delivery_fee_enabled(),
            note=self.document_note.text().strip() or None,
            assets=frozenset(assets),
            delivery_fee_cents=self._delivery_fee_cents(),
            datev_upload_dir=self.datev_upload_dir,
            document_date=(self.document_date.iso_date() or None) if self.document_singular == "Rechnung" else None,
            customer_delivery_notes=self.customer_delivery_notes.text().strip() or None,
            save_notes_to_customer=self.shows_customer_delivery_notes and self.save_notes_to_customer.isChecked(),
        )

    def _start_document_creation(self, request: DocumentCreationRequest, asset_label: str) -> None:
        if self._document_task.is_running:
            self.status_label.setText("Die Belegerstellung läuft bereits.")
            return
        self._set_document_creation_running(True)
        self.status_label.setText(f"{self._document_name()} wird als {asset_label} erstellt …")
        started = self._document_task.start(
            partial(
                _create_document_in_background,
                self.session_factory,
                type(self)._create_document_for_order,
                request,
            ),
            on_success=lambda result: self._handle_document_created(result, asset_label),
            on_error=lambda error: self._show_document_creation_error(asset_label, error),
            on_finished=self._finish_document_task,
        )
        if not started:
            self.status_label.setText("Die Belegerstellung läuft bereits.")

    def _set_document_creation_running(self, running: bool) -> None:
        enabled = not running
        for control in (
            self.refresh_button,
            self.load_button,
            self.reset_order_button,
            self.change_order_button,
            self.suggest_document_number_button,
            self.remove_line_button,
            self.document_number,
            self.delivery_fee_checkbox,
            self.document_note,
            self.customer_delivery_notes,
            self.copy_notes_to_document_button,
            self.save_notes_to_customer,
            self.lines_table,
            self.leergut,
        ):
            control.setEnabled(enabled)
        for button in (self.create_both_button, self.create_excel_button, self.create_pdf_button):
            button.setEnabled(enabled and self.creation_block_reason is None)
        self.copy_notes_to_document_button.setEnabled(enabled and bool(self.customer_delivery_notes.text().strip()))
        # Betragsfeld nur mit-freischalten, wenn die Pauschale ueberhaupt angehakt ist -
        # sonst wuerde ein blindes Wieder-Freischalten den deaktivierten Zustand aufheben.
        self.delivery_fee_amount.setEnabled(enabled and self.delivery_fee_checkbox.isChecked())

    def _finish_document_task(self) -> None:
        self._set_document_creation_running(False)

    def _handle_document_created(self, result: DocumentCreationResult, asset_label: str) -> None:
        self.refresh_orders()
        self.last_excel_path = Path(result.excel_path)
        self.last_pdf_path = Path(result.pdf_path)
        self.open_excel_button.setEnabled(result.excel_exists)
        self.open_pdf_button.setEnabled(result.pdf_exists)
        self.result_label.setText(self._created_asset_result(asset_label))
        if result.output_warnings:
            # Beleg ist gespeichert; nur die Datei fehlt - auf der Karte erneut versuchen.
            report(
                self,
                f"{self._document_name()} {result.document_number} gespeichert. "
                + " ".join(result.output_warnings)
                + " Die Datei lässt sich auf der Belegkarte erneut erzeugen.",
                "warning",
            )
        else:
            report(self, f"{self._document_name()} {result.document_number} gespeichert ({asset_label}).")
        self.document_created.emit(result.document_id)

    def _show_document_creation_error(self, asset_label: str, error: Exception | str) -> None:
        self.status_label.setText(f"Erstellung fehlgeschlagen: {error}")
        QMessageBox.critical(
            self,
            "Erstellung fehlgeschlagen",
            f"{self._document_name()} konnte nicht als {asset_label} erstellt werden.\n\nGrund: {error}",
        )

    def _document_name(self) -> str:
        return self.document_singular or self.document_type

    def _created_asset_label(self, assets: set[str]) -> str:
        if not assets:
            return "ohne Dateien"
        if assets == {"excel", "pdf"}:
            return "Excel + PDF"
        return "Excel" if assets == {"excel"} else "PDF"

    def _created_asset_result(self, asset_label: str) -> str:
        if asset_label == "ohne Dateien":
            return "Gespeichert. PDF oder Excel jederzeit über die Belegkarte."
        if asset_label == "Excel + PDF":
            return f"Excel + PDF erstellt:\nExcel: {self.last_excel_path}\nPDF: {self.last_pdf_path}"
        if asset_label == "Excel":
            return f"Excel erstellt:\nExcel: {self.last_excel_path}"
        return f"PDF erstellt:\nPDF: {self.last_pdf_path}"

    def _created_asset_path(self, asset_label: str) -> Path | None:
        if asset_label == "Excel + PDF":
            return self.last_pdf_path
        return self.last_excel_path if asset_label == "Excel" else self.last_pdf_path

    @staticmethod
    def _create_document_for_order(session, request: DocumentCreationRequest):
        raise NotImplementedError

    def _default_note_for_order(self, order) -> str:
        return self.default_note_text

    def _row_vat_rate(self, row: int) -> float:
        item = self.lines_table.item(row, 0)
        rate = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        return float(rate) if rate else 19.0

    def _line_items_from_table(self) -> list[DocumentLineItem]:
        items = []
        for row in range(self.lines_table.rowCount()):
            name_item = self.lines_table.item(row, 0)
            quantity_item = self.lines_table.item(row, 1)
            price_item = self.lines_table.item(row, 2)
            deposit_item = self.lines_table.item(row, 3)
            if name_item is None or not name_item.text().strip():
                continue
            items.append(
                DocumentLineItem(
                    name=name_item.text().strip(),
                    quantity=int(quantity_item.text()) if quantity_item is not None else 1,
                    unit_price_cents=self._parse_euro_cents(price_item.text() if price_item is not None else "0"),
                    deposit_cents=self._parse_euro_cents(deposit_item.text() if deposit_item is not None else "0"),
                    vat_rate_percent=self._row_vat_rate(row),
                    product_id=name_item.data(PRODUCT_ID_ROLE),
                    note=self._item_text(self.lines_table.item(row, 5)).strip() or None,
                    is_heading=bool(name_item.data(HEADING_ROLE)),
                )
            )
        return items

    def add_heading_line(self) -> None:
        """Zwischenueberschrift am Ende einfuegen; Text direkt in der Tabelle aendern."""
        self._append_line("Lieferort / Überschrift", 0, 0, 0, is_heading=True)
        self.lines_table.editItem(self.lines_table.item(self.lines_table.rowCount() - 1, 0))

    def copy_delivery_notes_to_document(self) -> None:
        """Lieferhinweise in den gedruckten Hinweis uebernehmen; vorhandener Text bleibt, nichts doppelt."""
        notes = self.customer_delivery_notes.text().strip()
        current = self.document_note.text().strip()
        if not notes or notes.casefold() in current.casefold():
            return
        self.document_note.setText(f"{current}, {notes}" if current else notes)
        self.status_label.setText("Lieferhinweise stehen jetzt im Hinweis auf dem Lieferschein.")

    def _row_not_available(self, row: int) -> bool:
        return row >= 0 and self._item_text(self.lines_table.item(row, 5)).strip().casefold() == NICHT_LIEFERBAR

    def mark_selected_not_available(self) -> None:
        """Umschalter: Menge 0 + Vermerk; ein zweiter Klick nimmt beides zurueck (01.12.2026)."""
        row = self.lines_table.currentRow()
        if row < 0:
            self.status_label.setText("Bitte zuerst die Zeile markieren, die nicht lieferbar ist.")
            return
        quantity_item = self.lines_table.item(row, 1)
        name = self._item_text(self.lines_table.item(row, 0)).strip()
        if self._row_not_available(row):
            original = quantity_item.data(ORIGINAL_QUANTITY_ROLE) if quantity_item is not None else None
            if quantity_item is not None and original is not None:
                quantity_item.setText(str(original))
                quantity_item.setData(ORIGINAL_QUANTITY_ROLE, None)
            self.lines_table.item(row, 5).setText("")
            self.status_label.setText(f"{name}: wieder lieferbar" + (f", Menge {original}." if original is not None else "."))
        else:
            quantity_item.setData(ORIGINAL_QUANTITY_ROLE, self._parse_int(quantity_item))
            quantity_item.setText("0")
            note_item = self.lines_table.item(row, 5) or QTableWidgetItem()
            note_item.setText(NICHT_LIEFERBAR)
            self.lines_table.setItem(row, 5, note_item)
            self.status_label.setText(f"{name}: nicht lieferbar. Nochmal klicken nimmt das zurück.")
        self.update_total()
        self._update_not_available_button()

    def _update_not_available_button(self, *_args) -> None:
        reversible = self._row_not_available(self.lines_table.currentRow())
        self.not_available_button.setText("Wieder lieferbar" if reversible else "Nicht lieferbar")

    def add_surcharge_line(self, label: str | None = None, cents: int | None = None) -> None:
        self._append_line(label or "Zuschlag", 1, cents or 0, 0)

    def _apply_customer_surcharge(self, customer) -> None:
        """Fester Zuschlag des Kunden (z. B. Stockwerk) als Zeile, wenn er noch fehlt."""
        cents = int(getattr(customer, "surcharge_cents", 0) or 0)
        label = (getattr(customer, "surcharge_label", None) or "").strip() or "Zuschlag"
        if cents <= 0:
            return
        names = {self._item_text(self.lines_table.item(row, 0)).strip() for row in range(self.lines_table.rowCount())}
        if label not in names:
            self.add_surcharge_line(label, cents)

    def _deposit_returns_from_table(self) -> list[DepositReturnCreate]:
        """Nur Leergut-Zeilen mit Anzahl > 0 (die festen Pfandstufen-Zeilen stehen immer da)."""
        return [
            DepositReturnCreate(name=name, quantity=quantity, deposit_cents=cents)
            for name, quantity, cents in self.leergut.returns()
        ]

    def apply_suggested_document_number(self) -> None:
        if self.session_factory is None:
            self.status_label.setText("Keine Datenbankverbindung vorhanden.")
            return
        session = self.session_factory()
        try:
            suggestion = self._number_suggestion(session)
        finally:
            session.close()
        self.document_number.setText(suggestion)
        self.status_label.setText(f"Vorschlag übernommen: {suggestion}. Die Nummer kann frei geändert werden.")

    def _number_suggestion(self, session) -> str:
        suggestion = suggest_document_number(session, self.document_singular, fallback_date=date.today().isoformat())
        self.number_hint.set_suggestion(suggestion)
        self._update_suggest_button()
        return suggestion

    def _update_suggest_button(self, _text: str = "") -> None:
        """"Nummer vorschlagen" nur zeigen, wenn es etwas vorzuschlagen gibt.

        Die Nummer ist vorbelegt; der Knopf stand trotzdem immer neben dem Feld. Er
        erscheint, sobald das Feld leer ist oder vom Vorschlag abweicht.
        """
        entered = self.document_number.text().strip()
        self.suggest_document_number_button.setVisible(not entered or entered != (self.number_hint.suggestion or ""))

    def _prefill_document_number(self, session) -> None:
        """Vorschlag direkt ins leere Feld - bleibt frei ueberschreibbar."""
        try:
            suggestion = self._number_suggestion(session)
        except Exception:
            return
        if not self.document_number.text().strip():
            self.document_number.setText(suggestion)

    def remove_selected_line(self) -> None:
        row = self.lines_table.currentRow()
        if row >= 0:
            self.lines_table.removeRow(row)
            self.update_total()

    def _append_line(
        self,
        product_name: str,
        quantity: int,
        unit_price_cents: int,
        deposit_cents: int,
        vat_rate_percent: float = 19.0,
        product_id: int | None = None,
        note: str | None = None,
        is_heading: bool = False,
    ) -> None:
        row = self.lines_table.rowCount()
        self.lines_table.blockSignals(True)
        self.lines_table.insertRow(row)
        values = (
            product_name,
            str(quantity),
            f"{unit_price_cents / 100:.2f}".replace(".", ","),
            f"{deposit_cents / 100:.2f}".replace(".", ","),
            self._format_euro_cents((unit_price_cents + deposit_cents) * quantity),
            note or "",
        )
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            if column == 0:
                # Steuersatz unsichtbar an der Zeile, damit er bis zum Beleg erhalten bleibt.
                item.setData(Qt.ItemDataRole.UserRole, float(vat_rate_percent))
                item.setData(PRODUCT_ID_ROLE, product_id)
                item.setData(HEADING_ROLE, bool(is_heading))
                if is_heading:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
            if column == 4:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.lines_table.setItem(row, column, item)
        self.lines_table.blockSignals(False)
        self.update_total()

    def _append_return(self, name: str, quantity: int, deposit_cents: int) -> None:
        self.leergut.add_return(name, quantity, deposit_cents)

    def update_total(self, _item=None, apply_automatic: bool = True) -> None:
        if apply_automatic:
            self._apply_automatic_fee()
        self.lines_table.blockSignals(True)
        try:
            result = berechne_beleg(
                positionen=[
                    Position(
                        self._item_text(self.lines_table.item(row, 0)),
                        self._parse_int(self.lines_table.item(row, 1)),
                        self._vorschau_preis(
                            self._parse_euro_cents_or_zero(self._item_text(self.lines_table.item(row, 2))),
                            self._row_vat_rate(row) / 100,
                        ),
                        self._parse_euro_cents_or_zero(self._item_text(self.lines_table.item(row, 3))),
                        self._row_vat_rate(row) / 100,
                    )
                    for row in range(self.lines_table.rowCount())
                    if self._item_text(self.lines_table.item(row, 0)).strip()
                ],
                ruecknahmen=[
                    PfandRueckgabe(name, quantity, cents) for name, quantity, cents in self.leergut.returns()
                ],
                parameter=self._vorschau_parameter(self._delivery_fee_enabled(), self._delivery_fee_cents()),
            )
            for row in range(self.lines_table.rowCount()):
                total = result.positionssummen_cents[row] if row < len(result.positionssummen_cents) else 0
                self._set_total_item(self.lines_table, row, 4, total)
        finally:
            self.lines_table.blockSignals(False)
        self.total_label.setText(
            f"Gesamtsumme: {self._format_euro_cents(result.brutto_cents)}"
            + (" – Netto-Kunde: Zeilensummen netto, MwSt. kommt obendrauf" if self._customer_prices_net else "")
        )
        # Aufschluesselung aus derselben Kernberechnung wie Beleg und PDF.
        parts = [f"Artikel inkl. Pfand {self._format_euro_cents(result.lieferwert_cents)}"]
        if result.pfand_rueckgabe_cents:
            parts.append(f"Leergut zurück {self._format_euro_cents(-result.pfand_rueckgabe_cents)}")
        if result.lieferpauschale_cents:
            parts.append(f"Lieferpauschale {self._format_euro_cents(result.lieferpauschale_cents)}")
        self.total_breakdown_label.setText(
            parts[0] + "".join(("   −   " if part.startswith("Leergut") else "   +   ") + part for part in parts[1:])
        )

    # Gewerbekunde mit Netto-Preisen: Die Vorschau rechnet wie die Belegerzeugung
    # (Artikelpreis brutto -> netto, Pfand beim Nennwert, MwSt. obendrauf).
    _customer_prices_net = False

    def _vorschau_preis(self, brutto_cents: int, mwst_satz: float) -> int:
        return nettopreis(brutto_cents, mwst_satz) if self._customer_prices_net else brutto_cents

    def _vorschau_parameter(self, fee_enabled: bool, fee_cents: int) -> BelegParameter:
        return BelegParameter(
            lieferpauschale_aktiv=fee_enabled,
            lieferpauschale_cents=self._vorschau_preis(fee_cents, 0.19),
            preise_netto=self._customer_prices_net,
        )

    def _set_total_item(self, table: QTableWidget, row: int, column: int, cents: int) -> None:
        item = table.item(row, column)
        if item is None:
            item = QTableWidgetItem()
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            table.setItem(row, column, item)
        item.setText(self._format_euro_cents(cents))

    def _line_total_cents(self, row: int) -> int:
        quantity = self._parse_int(self.lines_table.item(row, 1))
        price = self._parse_euro_cents_or_zero(self._item_text(self.lines_table.item(row, 2)))
        deposit = self._parse_euro_cents_or_zero(self._item_text(self.lines_table.item(row, 3)))
        return (price + deposit) * quantity

    def _open_local_file(self, path: Path | None) -> None:
        if path is None or not path.exists():
            self.status_label.setText("Die Datei wurde nicht gefunden.")
            return
        if not open_in_file_manager(path):
            self.status_label.setText(f"Die Datei konnte nicht geöffnet werden. ({path})")

    def _parse_int(self, item: QTableWidgetItem | None) -> int:
        try:
            return int(item.text()) if item is not None else 0
        except ValueError:
            return 0

    def _parse_quantity(self, value: str) -> int:
        try:
            return int(value.strip())
        except ValueError:
            return 0

    def _item_text(self, item: QTableWidgetItem | None) -> str:
        return item.text() if item is not None else ""

    def _parse_euro_cents(self, value: str) -> int:
        return parse_euro_cents(value)

    def _parse_euro_cents_or_zero(self, value: str) -> int:
        return parse_euro_cents_or_zero(value)

    def _format_euro_cents(self, cents: int) -> str:
        return euro(cents)

    def _delivery_fee_enabled(self) -> bool:
        return self.delivery_fee_checkbox.isChecked()

    def _delivery_fee_cents(self) -> int:
        cents = self._parse_euro_cents_or_zero(self.delivery_fee_amount.text())
        return cents if cents > 0 else DEFAULT_DELIVERY_FEE_CENTS

    def _apply_delivery_fee_from_existing_documents(self, session, order_id: int) -> str:
        """Uebernimmt eine bereits berechnete Lieferpauschale in den naechsten Beleg.

        Stand die Pauschale auf dem Lieferschein, muss sie auch auf der Rechnung
        stehen - mit demselben Betrag, sonst weicht die Rechnung still vom
        ausgelieferten Lieferschein ab. Der Vorschlag bleibt aenderbar.
        """
        fee_cents = order_delivery_fee_cents(session, order_id)
        if fee_cents is None:
            return ""
        self._set_delivery_fee_enabled(True)
        self._set_delivery_fee_cents(fee_cents)
        return " Die Lieferpauschale vom Lieferschein wurde übernommen."

    def _set_delivery_fee_enabled(self, enabled: bool) -> None:
        self.delivery_fee_checkbox.setChecked(enabled)

    def _start_automatic_fee(self, session, customer=None) -> None:
        """Lieferpauschale vorschlagen: unter n Traegern ja, ab n nein (Einstellungen).

        Betrag aus den Einstellungen; ein Kunde ohne Pauschale bekommt keinen Vorschlag."""
        self._customer_no_fee = bool(getattr(customer, "no_delivery_fee", False))
        try:
            self._set_delivery_fee_cents(get_fee_cents(session))
            self._fee_auto = get_fee_threshold(session) if is_auto_fee_enabled(session) else None
        except Exception:  # noqa: BLE001 - ohne Einstellungen bleibt es bei der Hand-Entscheidung
            self._fee_auto = None
        if self._customer_no_fee:
            self._fee_auto = None
            self._set_delivery_fee_enabled(False)
            self.delivery_fee_hint.setText("Kunde zahlt keine Lieferpauschale")
            return
        self._apply_automatic_fee()

    def _apply_automatic_fee(self) -> None:
        threshold = getattr(self, "_fee_auto", None)
        if threshold is None:
            return
        count = traeger(
            [
                (self._parse_int(self.lines_table.item(row, 1)),
                 self._parse_euro_cents_or_zero(self._item_text(self.lines_table.item(row, 3))))
                for row in range(self.lines_table.rowCount())
            ]
        )
        charge = lieferpauschale_vorschlag(count, threshold)
        if self.delivery_fee_checkbox.isChecked() != charge:
            self.delivery_fee_checkbox.blockSignals(True)
            self.delivery_fee_checkbox.setChecked(charge)
            self.delivery_fee_checkbox.blockSignals(False)
            self.delivery_fee_amount.setEnabled(charge)
        self.delivery_fee_hint.setText(begriffe.lieferpauschale_hinweis(count, threshold, charge))

    def _fee_decided_by_user(self, _checked: bool = False) -> None:
        self._fee_auto = None
        self.delivery_fee_hint.setText("von Hand gewählt")

    def _set_delivery_fee_cents(self, cents: int) -> None:
        self.delivery_fee_amount.setText(_format_euro_amount(cents))


class DeliveryNotePanel(DocumentWorkflowPanel):
    document_type = "Lieferscheine"
    document_singular = "Lieferschein"
    page_title = "Lieferschein aus Bestellung erstellen"
    number_label = "Lieferschein-Nummer"
    note_label = "Hinweis auf dem Lieferschein"
    default_note_text = ""
    shows_customer_delivery_notes = True
    create_excel_button_text = "Nur Excel-Lieferschein"
    create_pdf_button_text = "Nur PDF-Lieferschein"
    create_both_button_text = "Lieferschein erstellen"

    def _default_note_for_order(self, order) -> str:
        # Nicht die "Lieferhinweise": Sie stammen aus den Bemerkungen der
        # Lieferkunden-Liste und enthalten auch interne Notizen ("meldet sich" ...).
        # Vorgeschlagen wird nur der eigens gepflegte "Hinweis auf Lieferschein"
        # (Zeitfenster, Stockwerk); er bleibt hier vor dem Erstellen aenderbar.
        return order.customer.delivery_document_note or ""

    @staticmethod
    def _create_document_for_order(session, request: DocumentCreationRequest):
        delivery_note = create_order_delivery_order(
            session,
            request.order_id,
            request.document_number,
            line_items=list(request.line_items),
            deposit_returns=list(request.deposit_returns),
            delivery_fee_enabled=request.delivery_fee_enabled,
            delivery_fee_cents=request.delivery_fee_cents,
            delivery_comment=request.note,
            footer_text=None,
            # Nur den Beleg speichern; die Dateien erzeugt danach die Belegausgabe.
            assets=set(),
        )
        # Erst nach dem gespeicherten Lieferschein: scheitert er, bleibt der Kundenstamm unveraendert.
        if request.save_notes_to_customer:
            lieferhinweise_uebernehmen(
                session, delivery_note.customer_id, request.customer_delivery_notes, request.note
            )
            session.refresh(delivery_note)
        return delivery_note


class InvoicePanel(DocumentWorkflowPanel):
    creation_action = status_regeln.RECHNUNG_ERSTELLEN
    document_type = "Rechnungen"
    document_singular = "Rechnung"
    page_title = "Rechnung aus Bestellung erstellen"
    number_label = "Rechnungsnummer"
    note_label = "Zahlungshinweis auf Rechnung"
    default_note_text = "Rechnungsbetrag wird per Sepa Basis Lastschrift Mandat eingezogen."
    create_excel_button_text = "Nur Excel-Rechnung"
    create_pdf_button_text = "Nur PDF-Rechnung"
    create_both_button_text = "Rechnung erstellen"

    def _confirm_before_creation(self, request: DocumentCreationRequest) -> bool:
        session = self.session_factory()
        try:
            customer = get_order(session, request.order_id).customer
            customer_name, payment_method = customer.name, (customer.payment_method or "").strip()
        finally:
            session.close()
        if not payment_method and not self.confirm_missing_payment_method(customer_name):
            self.status_label.setText("Rechnung nicht erstellt. Bitte zuerst die Zahlart beim Kunden eintragen.")
            return False
        return super()._confirm_before_creation(request)

    def confirm_missing_payment_method(self, customer_name: str) -> bool:
        answer = QMessageBox.question(
            self,
            "Zahlart fehlt",
            f"Für {customer_name} ist keine Zahlart hinterlegt.\n\n"
            "Die Rechnung bekommt dann keinen Lastschrift- oder Überweisungstext und kein "
            "Fälligkeitsdatum (außer Sie haben unten einen Zahlungshinweis eingetragen).\n\n"
            "Trotzdem erstellen?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _default_note_for_order(self, order) -> str:
        # Leer = automatischer Zahlungshinweis. Er wird beim Erstellen im Dienst aus
        # Zahlart, Rechnungsdatum und Zahlungsziel berechnet (eine Regel, kein UI-Text,
        # der beim Aendern des Rechnungsdatums veraltet). Hier nur als Vorschau.
        self._current_payment_method = order.customer.payment_method
        self._refresh_payment_hint_preview()
        return ""

    def _refresh_payment_hint_preview(self, *_args) -> None:
        text = self._automatic_payment_hint(
            getattr(self, "_current_payment_method", None),
            self.document_date.iso_date() or date.today().isoformat(),
            self._payment_term_days(),
        )
        placeholder = f"Automatisch: {text}" if text else "Kein Zahlungshinweis (Zahlart fehlt)"
        self.document_note.setPlaceholderText(placeholder)
        # Ganzer Text auch als Tooltip, falls das Feld einmal schmaler ist.
        self.document_note.setToolTip(placeholder)

    @staticmethod
    def _automatic_payment_hint(payment_method: str | None, invoice_date: str, payment_term_days: int) -> str:
        return fusstext("Rechnung", payment_method, invoice_date, zahlungsziel_tage=payment_term_days) or ""

    def _payment_term_days(self) -> int:
        if self.session_factory is None:
            return 7
        session = self.session_factory()
        try:
            return get_payment_term_days(session)
        finally:
            session.close()

    def _fill_from_delivery_note(self, session, order) -> str | None:
        """Die Rechnung uebernimmt den Stand des Lieferscheins.

        Wurde die Bestellung nach dem Lieferschein noch geaendert (Ruecklauf-
        Korrektur in der Bestellung), wird nachgefragt, welcher Stand gilt.
        """
        content = delivery_note_content(session, order.id)
        if content is None:
            return None
        if not delivery_note_matches_order(content, order) and not self.use_delivery_note_for_invoice(
            content.document_number
        ):
            return None
        for item in content.line_items:
            self._append_line(
                item.name,
                item.quantity,
                item.unit_price_cents,
                item.deposit_cents,
                item.vat_rate_percent,
                item.product_id,
                note=item.note,
                is_heading=item.is_heading,
            )
        for item in content.deposit_returns:
            self._append_return(item.name, item.quantity, item.deposit_cents)
        self._set_delivery_fee_enabled(content.delivery_fee_enabled)
        if content.delivery_fee_enabled:
            self._set_delivery_fee_cents(content.delivery_fee_cents)
        fee_hint = " Die Lieferpauschale vom Lieferschein wurde übernommen." if content.delivery_fee_enabled else ""
        return (
            f"Positionen aus Lieferschein {content.document_number} übernommen. "
            "Mengen und Leergut mit dem zurückgebrachten Lieferschein vergleichen, dann die Rechnung erstellen."
            + fee_hint
        )

    def use_delivery_note_for_invoice(self, delivery_note_number: str) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Welcher Stand gilt für die Rechnung?")
        box.setText(
            f"Bestellung und Lieferschein {delivery_note_number} unterscheiden sich "
            "(Artikel, Mengen oder Pfand)."
        )
        box.setInformativeText(
            "Lieferschein: so wie ausgeliefert.\n"
            "Bestellung: mit den Änderungen, die danach in der Bestellung gemacht wurden."
        )
        note_button = box.addButton("Lieferschein übernehmen", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Bestellung übernehmen", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(note_button)
        box.exec()
        return box.clickedButton() == note_button

    @staticmethod
    def _create_document_for_order(session, request: DocumentCreationRequest):
        return create_order_invoice(
            session,
            request.order_id,
            request.document_number,
            line_items=list(request.line_items),
            deposit_returns=list(request.deposit_returns),
            delivery_fee_enabled=request.delivery_fee_enabled,
            delivery_fee_cents=request.delivery_fee_cents,
            footer_text=request.note,
            datev_upload_dir=request.datev_upload_dir,
            # Nur den Beleg speichern; die Dateien erzeugt danach die Belegausgabe.
            assets=set(),
            document_date=request.document_date,
        )


class ReturnInvoicePanel(InvoicePanel):
    # Ein Name fuer den Schritt, ueberall: Knopf, Seitentitel, Hilfe.
    page_title = begriffe.RUECKLAUF_ABRECHNEN
    page_subtitle = "Mengen vom zurückgebrachten Lieferschein prüfen und die Rechnung erstellen."
    create_both_button_text = begriffe.RECHNUNG_ERSTELLEN
    allow_order_change = False
    show_work_overview_button = True
