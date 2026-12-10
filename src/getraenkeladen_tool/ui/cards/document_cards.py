"""Karten fuer Rechnung/Gutschrift und Lieferschein (Plan Q2.2/Q2.3).

Aufbau wie Dolibarrs Rechnungskarte: Kopf mit Nummer und Status, links
Kunde und Daten, rechts Betraege mit "Bereits bezahlt" und "Restbetrag",
Positionen, Aktionsleiste, Dateien, "Gehoert zu" und Verlauf.
"""

import html
from datetime import date
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel, QMessageBox

from ...kern.regeln import begriffe
from ...kern.regeln import status as status_regeln
from ...services.belegausgabe_service import beleg_ausgeben
from ...services.druck_service import DRUCK_ORDNER, beleg_drucken
from ...services.rechnungsmail_service import MAIL_ORDNER, rechnungsmail_entwurf
from ...services.settings_service import get_auto_outputs
from ...services.document_service import cancel_invoice
from ...services.document_view_service import STATUS_LABELS, document_card_data
from ...services.number_suggestion_service import suggest_document_number
from ...services.report_service import OverpaymentError, delete_payment, mark_open_item_paid, record_payment
from .. import invoice_dialogs
from ..components.format import datum, euro
from ..components.message_bar import report
from ..components.object_card import ObjectCard
from ..file_open import open_in_file_manager

LINE_COLUMNS = ("Artikel", "Menge", "Preis", "Pfand", "Summe")


def _line_rows(data) -> list[tuple[str, ...]]:
    rows = []
    for line in data.lines:
        if line.line_type == "heading":
            rows.append((line.name, "", "", "", ""))
        elif line.line_type == "surcharge":
            rows.append((line.name, "", euro(line.unit_price_cents), "", euro(line.total_cents)))
        elif line.line_type == "deposit_return":
            rows.append((f"{begriffe.LEERGUT_ZURUECK}: {line.name}", str(line.quantity), "", euro(-line.deposit_cents), euro(line.total_cents)))
        elif line.line_type == "delivery_fee":
            rows.append(("Lieferpauschale", "1", euro(line.unit_price_cents), "", euro(line.total_cents)))
        else:
            rows.append((line.name, str(line.quantity), euro(line.unit_price_cents), euro(line.deposit_cents), euro(line.total_cents)))
    return rows


def _add_print_actions(bar, card: "DocumentCard") -> None:
    """"Drucken" fuer den Ausdruck (bei Briefbogenpapier im Drucker ohne Briefbogen),
    "PDF" oeffnet die abgelegte Datei mit Briefbogen zum Mailen und Ablegen."""
    bar.add_action("print", "Drucken", card.print_document, icon_name="drucken")
    bar.add_action("pdf", "PDF", card.open_pdf, icon_name="pdf")


class DocumentCard(ObjectCard):
    """Gemeinsame Basis: Laden, Dateien, Verknuepfungen, Navigation."""

    order_requested = Signal(int)
    document_requested = Signal(int)
    customer_requested = Signal(int)
    changed = Signal()

    def __init__(self, icon_name: str, back_label: str, session_factory=None) -> None:
        super().__init__(icon_name, back_label, LINE_COLUMNS, stretch_column=0)
        self.session_factory = session_factory
        self.data = None
        self.file_requested.connect(self._open_file)
        self.link_requested.connect(self._follow_link)
        self.open_requested.connect(self.load)

    def load(self, document_id: int) -> None:
        if self.session_factory is None:
            return
        session = self.session_factory()
        try:
            self.data = document_card_data(session, document_id)
        finally:
            session.close()
        self.current_id = document_id
        self._render()
        self._update_navigation()

    def reload(self) -> None:
        if self.current_id is not None:
            self.load(self.current_id)
            self.changed.emit()

    def _render(self) -> None:
        raise NotImplementedError

    def _subtitle(self) -> str:
        data = self.data
        parts = [f'<a href="customer:{data.customer_id}">{html.escape(data.customer_name)}</a>']
        if data.delivery_date:
            slot = f" {data.delivery_slot}" if data.delivery_slot else ""
            parts.append(f"Lieferung {datum(data.delivery_date)}{slot}")
        return " · ".join(parts)

    def _render_common(self) -> None:
        data = self.data
        label, tone = STATUS_LABELS.get(data.status_key, ("", "neutral"))
        self.banner.set_object(f"{data.document_type} {data.document_number}", self._subtitle(), label, tone)
        self.fill_lines(_line_rows(data))
        files = [
            (Path(path).name, path, exists)
            for path, exists, missing in (
                (data.pdf_path, data.pdf_exists, data.pdf_missing),
                (data.excel_path, data.excel_exists, data.excel_missing),
            )
            if exists or missing
        ]
        self.set_files(files)
        if not files:
            self.files_label.setText("Noch keine Datei – „Drucken“, „PDF“ oder „Als Excel“ erzeugt sie.")
        self.set_links([(link.label, link.key) for link in data.links])
        self.set_history(data.history)
        self.set_progress(data.progress)

    def _open_file(self, path: str) -> None:
        target = Path(path)
        if not target.exists() or not open_in_file_manager(target):
            report(self, f"Die Datei wurde nicht gefunden: {target.name}", "error")

    def _follow_link(self, key: str) -> None:
        kind, _, value = key.partition(":")
        if not value.isdigit():
            return
        if kind == "order":
            self.order_requested.emit(int(value))
        elif kind == "document":
            self.document_requested.emit(int(value))
        elif kind == "customer":
            self.customer_requested.emit(int(value))

    def open_pdf(self) -> None:
        self._output_and_open("pdf")

    def print_document(self) -> None:
        """Druckfassung oeffnen: auf Briefbogenpapier ohne Briefbogen-Hintergrund, die
        abgelegte PDF (zum Mailen) behaelt ihn. Gedruckt wird im PDF-Programm."""
        if self.data is None or self.session_factory is None:
            return
        session = self.session_factory()
        try:
            path = beleg_drucken(
                session,
                self.data.document_id,
                print_dir=getattr(self, "print_dir", DRUCK_ORDNER),
                datev_upload_dir=getattr(self, "datev_upload_dir", None),
            )
        except Exception as error:  # noqa: BLE001 - Meldung statt Absturz
            report(self, f"Druckfassung konnte nicht erzeugt werden: {error}", "error")
            return
        finally:
            session.close()
        self._open_file(str(path))
        if not self.data.pdf_exists:
            self.reload()

    def open_excel(self) -> None:
        self._output_and_open("excel")

    def send_by_mail(self) -> None:
        """Mail-Entwurf mit der Rechnungs-PDF im Mailprogramm oeffnen (nichts wird gesendet)."""
        if self.data is None or self.session_factory is None:
            return
        session = self.session_factory()
        try:
            path = rechnungsmail_entwurf(
                session,
                self.data.document_id,
                ziel_ordner=getattr(self, "mail_dir", MAIL_ORDNER),
                datev_upload_dir=getattr(self, "datev_upload_dir", None),
            )
        except Exception as error:  # noqa: BLE001 - Meldung statt Absturz
            report(self, f"Mail-Entwurf konnte nicht angelegt werden: {error}", "error")
            return
        finally:
            session.close()
        self._open_file(str(path))
        report(self, "Mail-Entwurf geöffnet – bitte prüfen und im Mailprogramm senden.")
        self.reload()

    def _output_and_open(self, asset: str) -> None:
        """Belegausgabe: vorhandene Datei oeffnen, sonst aus dem Beleg erzeugen und oeffnen."""
        if self.data is None or self.session_factory is None:
            return
        session = self.session_factory()
        try:
            path = beleg_ausgeben(
                session, self.data.document_id, asset, datev_upload_dir=getattr(self, "datev_upload_dir", None)
            )
        except Exception as error:  # noqa: BLE001 - Meldung statt Absturz
            report(self, f"{'PDF' if asset == 'pdf' else 'Excel'} konnte nicht erzeugt werden: {error}", "error")
            return
        finally:
            session.close()
        created = not (self.data.pdf_exists if asset == "pdf" else self.data.excel_exists)
        self._open_file(str(path))
        if created:
            report(self, f"{'PDF' if asset == 'pdf' else 'Excel'} erzeugt.")
            self.reload()

    def open_order(self) -> None:
        if self.data is not None and self.data.order_id is not None:
            self.order_requested.emit(self.data.order_id)


class InvoiceCard(DocumentCard):
    def __init__(self, session_factory=None, datev_upload_dir: Path | None = None) -> None:
        super().__init__("rechnung", "Rechnungen", session_factory)
        self.datev_upload_dir = datev_upload_dir
        bar = self.action_bar
        bar.add_action("payment", "Zahlung erfassen", self.record_payment, role="primary", icon_name="zahlung")
        bar.add_action("paid", "Als bezahlt markieren", self.mark_paid, icon_name="ok")
        bar.add_separator()
        _add_print_actions(bar, self)
        # Christiane (30.11.2026): Rechnung per Mail - Entwurf mit PDF, gesendet wird von Hand.
        bar.add_action("mail", "Per E-Mail", self.send_by_mail, icon_name="mail")
        bar.add_action("excel", "Als Excel", self.open_excel, icon_name="excel")
        bar.add_action("order", "Zur Bestellung", self.open_order, icon_name="bestellung")
        bar.add_separator()
        bar.add_action("delete_payment", "Letzte Zahlung löschen", self.delete_last_payment, role="danger", icon_name="loeschen")
        bar.add_action("cancel", "Stornieren", self.cancel_invoice, role="danger", icon_name="storno")
        self.payments_label = QLabel("")
        self.payments_label.setObjectName("cardHistory")
        self.payments_label.setWordWrap(True)
        self.right_extra.addWidget(self.payments_label)

    def _render(self) -> None:
        data = self.data
        self._render_common()
        is_credit_note = data.document_type == "Gutschrift"
        payment_warning = "" if data.payment_method else "warning"
        left = [
            ("Kunde", data.customer_name),
            ("Adresse", (data.customer_address or "").replace("\n", ", ")),
            ("Zahlart", data.payment_method or "fehlt – bitte beim Kunden eintragen", "left", payment_warning),
            ("Rechnungsdatum" if not is_credit_note else "Datum", datum(data.document_date or data.delivery_date)),
            ("Lieferdatum", datum(data.delivery_date)),
        ]
        if is_credit_note:
            left.append(("Zu Rechnung", data.reference_number or "–"))
        else:
            left.append(("Zahlbar bis", datum(data.due_date)))
            if data.credit_note_number:
                left.append(("Storniert durch", f"Gutschrift {data.credit_note_number}"))
        if data.order_number:
            left.append(("Bestellung", data.order_number))
        self.left_fields.set_rows(left)
        vat_rows = [(f"MwSt. {rate:g} %", euro(cents), "right") for rate, cents in data.vat_groups] or [
            ("MwSt. 19 %", euro(data.mwst_cents), "right")
        ]
        right = [
            ("Netto", euro(data.netto_cents), "right"),
            *vat_rows,
            ("Gesamt", euro(data.brutto_cents), "right", "strong"),
        ]
        if not is_credit_note:
            right += [
                ("Bereits bezahlt", euro(data.paid_cents), "right"),
                ("Restbetrag", euro(data.remaining_cents), "right", "strong"),
            ]
        self.right_fields.set_rows(right)
        if data.payments:
            lines = [
                f"{datum(p.payment_date)} · {euro(p.amount_cents)}"
                + (f" · {html.escape(p.method)}" if p.method else "")
                + (f" · {html.escape(p.note)}" if p.note else "")
                for p in data.payments
            ]
            if data.write_off_cents:
                lines.append(f"Rest {euro(data.write_off_cents)} ausgebucht ({html.escape(data.write_off_reason or '')})")
            self.payments_label.setText("<b>Zahlungen</b><br>" + "<br>".join(lines))
        else:
            self.payments_label.setText("" if is_credit_note else "Noch keine Zahlung erfasst.")
        self._update_actions()

    def _update_actions(self) -> None:
        data = self.data
        bar = self.action_bar
        is_credit_note = data.document_type == "Gutschrift"
        cancelled = data.status_key == "storniert"
        for key in ("payment", "paid", "delete_payment", "cancel"):
            bar.button(key).setVisible(not is_credit_note)
        payable = not cancelled and data.remaining_cents > 0
        reason = "Rechnung ist storniert." if cancelled else "Bereits vollständig bezahlt."
        bar.set_allowed("payment", payable, reason)
        bar.set_allowed("paid", payable, reason)
        bar.set_allowed("delete_payment", data.paid_cents > 0, "Es ist keine Zahlung erfasst.")
        if cancelled:
            bar.set_allowed("cancel", False, f"Bereits storniert durch Gutschrift {data.credit_note_number}.")
        elif data.paid_cents > 0:
            bar.set_allowed("cancel", False, "Erst die erfassten Zahlungen löschen.")
        else:
            bar.set_allowed("cancel", True)
        # PDF/Excel gibt es immer: vorhanden = oeffnen, sonst aus dem Beleg erzeugen.
        bar.set_allowed("print", True)
        bar.set_allowed("pdf", True)
        bar.set_allowed("excel", True)
        bar.set_allowed("order", data.order_id is not None, "Zu diesem Beleg gibt es keine Bestellung.")

    # --- Aktionen ---------------------------------------------------------------------

    def ask_payment(self, document_number: str, remaining_cents: int):
        return invoice_dialogs.ask_payment(
            self,
            document_number,
            remaining_cents,
            default_method=self.data.payment_method if self.data else None,
            customer_name=self.data.customer_name if self.data else None,
        )

    def confirm_overpayment(self, overpaid_cents: int, remaining_cents: int) -> bool:
        return invoice_dialogs.confirm_overpayment(self, overpaid_cents, remaining_cents)

    def confirm_delete_payment(self, amount: str, payment_date: str) -> bool:
        return invoice_dialogs.confirm_delete_payment(self, amount, payment_date)

    def ask_credit_note_number(self, invoice_number: str, amount: str, customer_name: str, suggestion: str):
        return invoice_dialogs.ask_credit_note_number(self, invoice_number, amount, customer_name, suggestion)

    def confirm_mark_paid(self, document_number: str, remaining: str) -> bool:
        answer = QMessageBox.question(
            self,
            "Als bezahlt markieren?",
            f"Restbetrag {remaining} für {document_number} als heute bezahlt erfassen?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        return answer == QMessageBox.StandardButton.Yes

    def record_payment(self) -> None:
        data = self.data
        if data is None or data.open_item_id is None:
            return
        entry = self.ask_payment(data.document_number, data.remaining_cents)
        if entry is None:
            return
        # (Betrag, Datum, Notiz[, Zahlungsart, Grund fuer ausgebuchten Rest])
        amount_cents, payment_date, note, *rest = entry
        method = rest[0] if rest else None
        write_off_reason = rest[1] if len(rest) > 1 else None
        session = self.session_factory()
        try:
            try:
                item = record_payment(
                    session, data.open_item_id, amount_cents, payment_date, note,
                    method=method, write_off_reason=write_off_reason,
                )
            except OverpaymentError as overpayment:
                session.rollback()
                if not self.confirm_overpayment(overpayment.overpaid_cents, overpayment.remaining_cents):
                    report(self, "Zahlung nicht erfasst.", "info")
                    return
                item = record_payment(
                    session, data.open_item_id, amount_cents, payment_date, note, allow_overpayment=True, method=method
                )
            status = item.status
        except ValueError as error:
            report(self, str(error), "error")
            return
        finally:
            session.close()
        report(self, f"Zahlung über {euro(amount_cents)} erfasst – Rechnung ist {status}.")
        self.reload()

    def mark_paid(self) -> None:
        data = self.data
        if data is None or data.open_item_id is None:
            return
        if not self.confirm_mark_paid(data.document_number, euro(data.remaining_cents)):
            return
        session = self.session_factory()
        try:
            mark_open_item_paid(session, data.open_item_id)
        finally:
            session.close()
        report(self, f"{data.document_number} als bezahlt markiert.")
        self.reload()

    def delete_last_payment(self) -> None:
        data = self.data
        if data is None or not data.payments:
            return
        last = data.payments[-1]
        if not self.confirm_delete_payment(euro(last.amount_cents), datum(last.payment_date)):
            return
        session = self.session_factory()
        try:
            delete_payment(session, last.payment_id)
        finally:
            session.close()
        report(self, "Letzte Zahlung gelöscht.")
        self.reload()

    def cancel_invoice(self) -> None:
        data = self.data
        if data is None or self.session_factory is None:
            return
        session = self.session_factory()
        try:
            suggestion = suggest_document_number(session, "Gutschrift", fallback_date=date.today().isoformat())
        finally:
            session.close()
        number = self.ask_credit_note_number(data.document_number, euro(data.brutto_cents), data.customer_name, suggestion)
        if not number:
            return
        session = self.session_factory()
        try:
            credit_note = cancel_invoice(session, data.document_id, number, datev_upload_dir=self.datev_upload_dir, assets=set())
            # Belegausgabe: Dateien der Gutschrift laut Einstellungen (Voreinstellung: PDF).
            for asset in sorted(get_auto_outputs(session, "Gutschrift"), key=lambda name: name != "pdf"):
                try:
                    beleg_ausgeben(session, credit_note.id, asset, datev_upload_dir=self.datev_upload_dir)
                except Exception as error:  # noqa: BLE001 - die Gutschrift selbst ist gespeichert
                    session.rollback()
                    report(self, f"Gutschrift gespeichert, {asset.upper()} konnte nicht erzeugt werden: {error}", "warning")
            credit_number = credit_note.document_number
        except Exception as error:
            session.rollback()
            report(self, f"Nicht storniert: {error}", "error")
            return
        finally:
            session.close()
        report(self, f"{data.document_number} storniert, Gutschrift {credit_number} erstellt. Die Bestellung kann neu abgerechnet werden.")
        self.reload()


class DeliveryNoteCard(DocumentCard):
    return_requested = Signal(int)

    def __init__(self, session_factory=None) -> None:
        super().__init__("lieferschein", "Lieferscheine", session_factory)
        bar = self.action_bar
        bar.add_action("return", begriffe.RUECKLAUF_ABRECHNEN, self.request_return, role="primary", icon_name="rechnung")
        bar.add_separator()
        _add_print_actions(bar, self)
        bar.add_action("excel", "Als Excel", self.open_excel, icon_name="excel")
        bar.add_action("order", "Zur Bestellung", self.open_order, icon_name="bestellung")

    def _render(self) -> None:
        data = self.data
        self._render_common()
        self.left_fields.set_rows(
            [
                ("Kunde", data.customer_name),
                ("Adresse", (data.customer_address or "").replace("\n", ", ")),
                ("Lieferdatum", datum(data.delivery_date)),
                ("Zeitfenster", data.delivery_slot or ""),
                ("Bestellung", data.order_number or ""),
                ("Rechnung", data.invoice_for_delivery_note or "noch nicht abgerechnet"),
            ]
        )
        self.right_fields.set_rows([("Summe (brutto)", euro(data.brutto_cents), "right", "strong")])
        bar = self.action_bar
        if data.status_key == "abgerechnet":
            bar.set_allowed("return", False, f"Schon berechnet mit {data.invoice_for_delivery_note}.")
        elif data.status_key != "ruecklauf_offen":
            bar.set_allowed("return", False, "Zu diesem Lieferschein gibt es nichts mehr abzurechnen.")
        else:
            bar.set_allowed("return", True)
        # PDF/Excel gibt es immer: vorhanden = oeffnen, sonst aus dem Beleg erzeugen.
        bar.set_allowed("print", True)
        bar.set_allowed("pdf", True)
        bar.set_allowed("excel", True)
        bar.set_allowed("order", data.order_id is not None, "Zu diesem Beleg gibt es keine Bestellung.")

    def request_return(self) -> None:
        if self.data is not None and self.data.order_id is not None:
            self.return_requested.emit(self.data.order_id)
