"""Entscheidet, ob eine Rechnung einen GiroCode bekommt (mit Schutz).

Nur wenn eingeschaltet (Verwaltung -> Einstellungen), bei Rechnungen mit Zahlart
Ueberweisung, mit echten Firmendaten (nicht "TESTDATEN") und einer IBAN mit
gueltiger Pruefziffer. Ein falscher Code wuerde Geld auf ein falsches Konto
lenken - deshalb lieber keiner.
"""

from sqlalchemy.orm import Session

from ..kern.regeln.girocode import GiroKonto
from ..kern.regeln.pruefziffern import iban_gueltig
from ..kern.regeln.zahlung import ist_ueberweisung
from ..models import CompanyProfile
from .settings_service import is_girocode_enabled


def girocode_konto(session: Session, belegart: str, zahlart: str | None) -> GiroKonto | None:
    if belegart != "Rechnung" or not ist_ueberweisung(zahlart) or not is_girocode_enabled(session):
        return None
    return konto_aus_firmendaten(session.get(CompanyProfile, 1))


def konto_aus_firmendaten(profile: CompanyProfile | None) -> GiroKonto | None:
    if profile is None or "TESTDATEN" in (profile.legal_name or "").upper():
        return None
    if not (profile.legal_name or "").strip() or not iban_gueltig(profile.iban):
        return None
    return GiroKonto(profile.legal_name.strip(), profile.iban, profile.bic)
