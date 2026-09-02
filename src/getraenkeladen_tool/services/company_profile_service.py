from sqlalchemy.orm import Session

from ..models import CompanyProfile
from ..schemas import CompanyProfileUpdate

# Es gibt bewusst nur eine Zeile Firmenstammdaten. id=1 ist die einzige, die je
# gelesen/geschrieben wird.
COMPANY_PROFILE_ID = 1

PLACEHOLDER_LEGAL_NAME = "TODO: echten Firmennamen eintragen"
PLACEHOLDER_STREET = "TODO: echte Strasse eintragen"
PLACEHOLDER_POSTAL_CODE = "00000"
PLACEHOLDER_CITY = "TODO: echten Ort eintragen"
PLACEHOLDER_UST_ID_NR = "TODO: echte USt-IdNr eintragen"
PLACEHOLDER_STEUERNUMMER = "TODO: echte Steuernummer eintragen"
PLACEHOLDER_IBAN = "TODO: echte IBAN eintragen"
PLACEHOLDER_BIC = "TODO: echte BIC eintragen"

# Jedes Feld, das mit "TODO:" beginnt, ist noch ein Platzhalter. Damit kann die
# Oberflaeche warnen, bevor jemand mit unvollstaendigen Daten eine E-Rechnung
# aktiviert.
PLACEHOLDER_MARKER = "TODO:"


def ensure_company_profile_seeded(session: Session) -> CompanyProfile:
    """Legt beim ersten Start die einzige Firmenprofil-Zeile mit Platzhaltern an."""
    existing = session.get(CompanyProfile, COMPANY_PROFILE_ID)
    if existing is not None:
        return existing
    profile = CompanyProfile(
        id=COMPANY_PROFILE_ID,
        legal_name=PLACEHOLDER_LEGAL_NAME,
        street=PLACEHOLDER_STREET,
        postal_code=PLACEHOLDER_POSTAL_CODE,
        city=PLACEHOLDER_CITY,
        country_code="DE",
        ust_id_nr=PLACEHOLDER_UST_ID_NR,
        steuernummer=PLACEHOLDER_STEUERNUMMER,
        iban=PLACEHOLDER_IBAN,
        bic=PLACEHOLDER_BIC,
    )
    session.add(profile)
    session.commit()
    session.refresh(profile)
    return profile


def get_company_profile(session: Session) -> CompanyProfile:
    profile = session.get(CompanyProfile, COMPANY_PROFILE_ID)
    if profile is None:
        # Sollte durch _seed_defaults beim Start immer schon existieren; dieser
        # Zweig faengt nur einen unwahrscheinlichen Zwischenzustand ab.
        profile = ensure_company_profile_seeded(session)
    return profile


def update_company_profile(session: Session, payload: CompanyProfileUpdate) -> CompanyProfile:
    profile = get_company_profile(session)
    for field_name, value in payload.model_dump().items():
        setattr(profile, field_name, value)
    session.commit()
    session.refresh(profile)
    return profile


def company_profile_has_placeholders(profile: CompanyProfile) -> bool:
    """True, solange mindestens ein Pflichtfeld noch den Platzhaltertext traegt."""
    values = (
        profile.legal_name,
        profile.street,
        profile.postal_code,
        profile.city,
        profile.ust_id_nr,
        profile.steuernummer,
        profile.iban,
        profile.bic,
    )
    return any(value is None or value.startswith(PLACEHOLDER_MARKER) for value in values)
