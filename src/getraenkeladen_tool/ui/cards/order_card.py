"""Bestellkarte (Plan Q2.1): eine bestehende Bestellung zum Ansehen.

"Aendern" oeffnet den bekannten Bestelleditor; neue Bestellungen beginnen
weiterhin direkt im Editor (Telefon-Situation, Leitplanke).
"""

import html

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QMessageBox

from ...kern.regeln import begriffe
from ...kern.regeln import status as status_regeln
from ...services.document_view_service import order_card_data
from ...services.order_service import archive_order
from ..components.format import datum, euro
from ..components.message_bar import report
from ..components.object_card import ObjectCard

LINE_COLUMNS = ("Artikel", "Menge", "Preis", "Pfand", "Summe")


class OrderCard(ObjectCard):
    edit_requested = Signal(int)
    copy_requested = Signal(int)
    delivery_note_requested = Signal(int)
    invoice_requested = Signal(int)
    return_requested = Signal(int)
    document_requested = Signal(int)
    customer_requested = Signal(int)
    changed = Signal()

    def __init__(self, session_factory=None) -> None:
        super().__init__("bestellung", "Bestellungen", LINE_COLUMNS, stretch_column=0)
        self.session_factory = session_factory
        self.data = None
        bar = self.action_bar
        bar.add_action("edit", "Ändern", self._emit(self.edit_requested), role="primary", icon_name="bearbeiten")
        bar.add_action("delivery_note", "Lieferschein erstellen", self._emit(self.delivery_note_requested), icon_name="lieferschein")
        bar.add_action("invoice", "Rechnung erstellen", self._invoice_action, icon_name="rechnung")
        bar.add_separator()
        bar.add_action("copy", "Als neue Bestellung kopieren", self._emit(self.copy_requested), icon_name="kopieren")
        bar.add_action("archive", "Archivieren", self.archive, role="danger", icon_name="archiv")
        self.link_requested.connect(self._follow_link)
        self.open_requested.connect(self.load)

    def _emit(self, signal):
        return lambda: self.current_id is not None and signal.emit(self.current_id)

    def load(self, order_id: int) -> None:
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            self.data = order_card_data(session, order_id)
        finally:
            session.close()
        self.current_id = order_id
        self._render()
        self._update_navigation()

    def reload(self) -> None:
        if self.current_id is not None:
            self.load(self.current_id)
            self.changed.emit()

    def _render(self) -> None:
        data = self.data
        slot = f" {data.delivery_slot}" if data.delivery_slot else ""
        subtitle = (
            f'<a href="customer:{data.customer_id}">{html.escape(data.customer_name)}</a>'
            f" · Lieferung {datum(data.delivery_date)}{slot}"
        )
        self.banner.set_object(
            f"Bestellung {data.order_number}",
            subtitle,
            status_regeln.anzeige(data.status),
            status_regeln.ton(data.status),
        )
        self.left_fields.set_rows(
            [
                ("Kunde", data.customer_name),
                ("Adresse", (data.customer_address or "").replace("\n", ", ")),
                ("Lieferdatum", datum(data.delivery_date)),
                ("Zeitfenster", data.delivery_slot or ""),
                ("Zahlart", data.payment_method or "fehlt – bitte beim Kunden eintragen", "left", "" if data.payment_method else "warning"),
                ("Lieferhinweis", data.delivery_notes or ""),
            ]
        )
        right = [
            ("Warenwert inkl. Pfand", euro(data.goods_cents), "right"),
            (begriffe.LEERGUT_ZURUECK, euro(data.deposit_return_cents), "right"),
            ("Gesamt (ohne Lieferpauschale)", euro(data.total_cents), "right", "strong"),
        ]
        if data.special_price_count:
            right.append(("Sonderpreise", f"{data.special_price_count} Position(en)", "right"))
        self.right_fields.set_rows(right)
        rows = []
        for line in data.lines:
            if line.line_type == "deposit_return":
                rows.append((f"{begriffe.LEERGUT_ZURUECK}: {line.name}", str(line.quantity), "", euro(-line.deposit_cents), euro(line.total_cents)))
            else:
                name = f"{line.name} (Sonderpreis)" if line.line_type == "special" else line.name
                rows.append((name, str(line.quantity), euro(line.unit_price_cents), euro(line.deposit_cents), euro(line.total_cents)))
        self.fill_lines(rows)
        # Bestellungen haben keine eigenen Dateien - die Belege stehen unter "Gehoert zu".
        self.files_title.setVisible(False)
        self.files_label.setVisible(False)
        self.set_links([(link.label, link.key) for link in data.links])
        self.set_history(data.history)
        self.set_progress(data.progress)
        self._update_actions()

    def _update_actions(self) -> None:
        status = self.data.status
        bar = self.action_bar
        for key, action in (
            ("edit", status_regeln.BEARBEITEN),
            ("delivery_note", status_regeln.LIEFERSCHEIN_ERSTELLEN),
            ("archive", status_regeln.ARCHIVIEREN),
        ):
            bar.set_allowed(key, status_regeln.ist_erlaubt(status, action), status_regeln.sperrgrund(status, action) or "")
        invoice_button = bar.button("invoice")
        if status == status_regeln.LIEFERSCHEIN_RAUS:
            invoice_button.setText(begriffe.RUECKLAUF_ABRECHNEN)
        else:
            invoice_button.setText("Rechnung erstellen")
        bar.set_allowed(
            "invoice",
            status_regeln.ist_erlaubt(status, status_regeln.RECHNUNG_ERSTELLEN),
            status_regeln.sperrgrund(status, status_regeln.RECHNUNG_ERSTELLEN) or "",
        )
        # Rot ist immer der naechste Schritt, nicht "Aendern"
        # (Bedienbarkeits-Test 2026-10-17, B3).
        next_step = {status_regeln.GEPLANT: "delivery_note", status_regeln.LIEFERSCHEIN_RAUS: "invoice"}.get(status, "edit")
        for key in ("edit", "delivery_note", "invoice"):
            bar.button(key).set_role("primary" if key == next_step else "secondary")

    def _invoice_action(self) -> None:
        if self.data is None:
            return
        if self.data.status == status_regeln.LIEFERSCHEIN_RAUS:
            self.return_requested.emit(self.data.order_id)
        else:
            self.invoice_requested.emit(self.data.order_id)

    def _follow_link(self, key: str) -> None:
        kind, _, value = key.partition(":")
        if not value.isdigit():
            return
        if kind == "document":
            self.document_requested.emit(int(value))
        elif kind == "customer":
            self.customer_requested.emit(int(value))

    def confirm_archive(self, order_number: str, customer_name: str, status: str) -> bool:
        text = (
            f"Bestellung {order_number} ({customer_name}, {status_regeln.anzeige(status)}) archivieren?\n\n"
            "Sie verschwindet aus den Listen."
        )
        if status == status_regeln.LIEFERSCHEIN_RAUS:
            text += "\n\nAchtung: Der Lieferschein ist noch nicht berechnet."
        answer = QMessageBox.question(
            self,
            "Bestellung archivieren?",
            text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def archive(self) -> None:
        data = self.data
        if data is None or not self.confirm_archive(data.order_number, data.customer_name, data.status):
            return
        session = self.session_factory()
        try:
            archive_order(session, data.order_id)
        finally:
            session.close()
        report(self, f"Bestellung {data.order_number} archiviert.")
        self.reload()
