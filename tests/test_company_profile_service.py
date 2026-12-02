import pytest

from getraenkeladen_tool.models import CompanyProfile
from getraenkeladen_tool.schemas import CompanyProfileUpdate
from getraenkeladen_tool.services.company_profile_service import (
    company_profile_has_placeholders,
    ensure_company_profile_seeded,
    get_company_profile,
    update_company_profile,
)


def test_ensure_company_profile_seeded_creates_exactly_one_placeholder_row(session):
    profile = ensure_company_profile_seeded(session)

    assert profile.id == 1
    assert profile.legal_name.startswith("TODO:")
    assert profile.country_code == "DE"
    assert session.query(CompanyProfile).count() == 1

    # Zweiter Aufruf legt keine zweite Zeile an.
    again = ensure_company_profile_seeded(session)
    assert again.id == profile.id
    assert session.query(CompanyProfile).count() == 1


def test_placeholder_row_is_flagged_as_incomplete(session):
    profile = ensure_company_profile_seeded(session)

    assert company_profile_has_placeholders(profile) is True


def test_update_company_profile_persists_real_values_and_clears_placeholder_flag(session):
    ensure_company_profile_seeded(session)

    updated = update_company_profile(
        session,
        CompanyProfileUpdate(
            legal_name="Getraenke Winklmeier GmbH",
            street="Hauptstr. 1",
            postal_code="85368",
            city="Moosburg",
            ust_id_nr="DE123456789",
            steuernummer="123/456/78901",
            iban="DE00123456780000000000",
            bic="TESTDEFFXXX",
        ),
    )

    assert updated.legal_name == "Getraenke Winklmeier GmbH"
    assert updated.iban == "DE00123456780000000000"
    assert company_profile_has_placeholders(updated) is False

    reloaded = get_company_profile(session)
    assert reloaded.legal_name == "Getraenke Winklmeier GmbH"


def test_update_company_profile_rejects_empty_required_fields(session):
    ensure_company_profile_seeded(session)

    with pytest.raises(Exception):
        CompanyProfileUpdate(legal_name="", street="X", postal_code="1", city="Y")
