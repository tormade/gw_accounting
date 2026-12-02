"""Schreibsperre fuer "Nummer pruefen bzw. vergeben, dann speichern".

Im Mehrplatzbetrieb lesen zwei PCs sonst im selben Moment dieselbe hoechste
Nummer (Kunde K-00042, Rechnung RE-...) und vergeben sie doppelt; der zweite
scheiterte dann mit einem technischen Fehler. Mit der Sperre (SQLite
``BEGIN IMMEDIATE``) wartet der zweite PC die Sekunde, bis der erste gespeichert
hat, und bekommt danach die naechste freie Nummer bzw. eine klare Meldung.
"""

from functools import wraps

from sqlalchemy.orm import Session


def schreibsperre(session: Session) -> None:
    """Sofort die Schreibsperre nehmen, falls diese Sitzung noch keine Transaktion hat.

    Laeuft schon eine Schreib-Transaktion, haelt sie die Sperre bereits.
    Freigegeben wird mit ``session.commit()`` oder ``session.rollback()``.
    """
    connection = session.connection()
    raw = connection.connection.dbapi_connection
    if raw is None or getattr(raw, "in_transaction", True):
        return
    connection.exec_driver_sql("BEGIN IMMEDIATE")


def mit_schreibsperre(func):
    """Service-Funktion ``func(session, ...)`` unter Schreibsperre ausfuehren.

    Scheitert sie (z. B. "Nummer schon vergeben"), wird sofort zurueckgerollt -
    sonst hielte die offene Transaktion die anderen PCs bis zu 30 Sekunden auf.
    """

    @wraps(func)
    def wrapper(session: Session, *args, **kwargs):
        schreibsperre(session)
        try:
            return func(session, *args, **kwargs)
        except Exception:
            session.rollback()
            raise

    return wrapper
