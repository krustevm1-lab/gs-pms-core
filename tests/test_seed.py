from sqlalchemy import select

from gs_pms.domain.enums import OwnershipModel
from gs_pms.domain.models import Apartment, Organization


def test_seeded_portfolio_has_17_apartments(seeded_session):
    apartments = seeded_session.execute(select(Apartment)).scalars().all()
    assert len(apartments) == 17

    codes = {a.code for a in apartments}
    assert "A54" in codes


def test_amm_and_kamm_ownership_models(seeded_session):
    amm = seeded_session.execute(
        select(Organization).where(Organization.name == "AMM 95 EOOD")
    ).scalar_one()
    kamm = seeded_session.execute(
        select(Organization).where(Organization.name == "KAMM 2000 EOOD")
    ).scalar_one()

    assert amm.ownership_model == OwnershipModel.MANAGED_FOR_OWNER
    assert kamm.ownership_model == OwnershipModel.CO_OWNED
    assert len(amm.apartments) == 11
    assert len(kamm.apartments) == 6
