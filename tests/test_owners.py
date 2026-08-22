import datetime
import decimal

from sqlalchemy import select

from gs_pms.availability import cancel_reservation, create_reservation
from gs_pms.domain.enums import Channel
from gs_pms.domain.models import Apartment
from gs_pms.owners import UNASSIGNED_OWNER_NAME, build_owner_ledger, get_or_create_owner


def _apartment(session, code: str) -> Apartment:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()


def _group_for(groups, code: str):
    return next(g for g in groups if g.apartment_code == code)


def test_get_or_create_owner_matches_by_exact_name(seeded_session):
    first = get_or_create_owner(seeded_session, "Ivan Georgiev")
    second = get_or_create_owner(seeded_session, "Ivan Georgiev")

    assert first.id == second.id


def test_ledger_computes_neto_and_60_40_split(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    owner = get_or_create_owner(seeded_session, "Ivan Georgiev")
    a5.owner_id = owner.id

    reservation = create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.BOOKING,
        check_in=datetime.date(2026, 9, 1), check_out=datetime.date(2026, 9, 4),
        price=decimal.Decimal("300.00"), commission=decimal.Decimal("50.00"),
    )
    reservation.breakfast = decimal.Decimal("20.00")
    seeded_session.commit()

    groups = build_owner_ledger(seeded_session)

    group = _group_for(groups, "A5")
    assert group.owner_name == "Ivan Georgiev"
    row = group.rows[0]
    assert row.nights == 3
    assert row.price == decimal.Decimal("300.00")
    assert row.commission == decimal.Decimal("50.00")
    assert row.breakfast == decimal.Decimal("20.00")
    assert row.neto == decimal.Decimal("230.00")
    assert row.owner_share == decimal.Decimal("138.00")
    assert row.manager_share == decimal.Decimal("92.00")


def test_every_apartment_gets_a_section_even_with_no_bookings(seeded_session):
    groups = build_owner_ledger(seeded_session)

    a5_group = _group_for(groups, "A5")
    assert a5_group.rows == []


def test_apartments_without_an_owner_show_as_unassigned(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    assert a5.owner_id is None

    groups = build_owner_ledger(seeded_session)

    assert _group_for(groups, "A5").owner_name == UNASSIGNED_OWNER_NAME


def test_shared_apartments_get_separate_sections_with_the_same_owner(seeded_session):
    g2 = _apartment(seeded_session, "G2")
    g6 = _apartment(seeded_session, "G6")
    owner = get_or_create_owner(seeded_session, "Shared Owner")
    g2.owner_id = owner.id
    g6.owner_id = owner.id

    create_reservation(
        seeded_session, apartment_id=g2.id, channel=Channel.AIRBNB,
        check_in=datetime.date(2026, 9, 1), check_out=datetime.date(2026, 9, 3),
        price=decimal.Decimal("100.00"),
    )
    create_reservation(
        seeded_session, apartment_id=g6.id, channel=Channel.AIRBNB,
        check_in=datetime.date(2026, 9, 5), check_out=datetime.date(2026, 9, 7),
        price=decimal.Decimal("100.00"),
    )
    seeded_session.commit()

    groups = build_owner_ledger(seeded_session)

    g2_group = _group_for(groups, "G2")
    g6_group = _group_for(groups, "G6")
    assert g2_group.owner_name == "Shared Owner"
    assert g6_group.owner_name == "Shared Owner"
    assert len(g2_group.rows) == 1
    assert len(g6_group.rows) == 1


def test_owner_id_filter_scopes_to_only_that_owners_apartments(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    a2 = _apartment(seeded_session, "A2")
    owner_a = get_or_create_owner(seeded_session, "Owner A")
    owner_b = get_or_create_owner(seeded_session, "Owner B")
    a5.owner_id = owner_a.id
    a2.owner_id = owner_b.id
    seeded_session.commit()

    groups = build_owner_ledger(seeded_session, owner_id=owner_a.id)

    codes = {g.apartment_code for g in groups}
    assert codes == {"A5"}


def test_ledger_excludes_cancelled_reservations(seeded_session):
    a5 = _apartment(seeded_session, "A5")

    reservation = create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.BOOKING,
        check_in=datetime.date(2026, 9, 1), check_out=datetime.date(2026, 9, 4),
        price=decimal.Decimal("300.00"),
    )
    cancel_reservation(seeded_session, reservation)
    seeded_session.commit()

    groups = build_owner_ledger(seeded_session)

    assert _group_for(groups, "A5").rows == []


def test_ledger_filters_by_check_in_date_range(seeded_session):
    a5 = _apartment(seeded_session, "A5")

    create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.BOOKING,
        check_in=datetime.date(2026, 8, 1), check_out=datetime.date(2026, 8, 4),
        price=decimal.Decimal("100.00"),
    )
    create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.AIRBNB,
        check_in=datetime.date(2026, 9, 10), check_out=datetime.date(2026, 9, 12),
        price=decimal.Decimal("100.00"),
    )
    seeded_session.commit()

    groups = build_owner_ledger(
        seeded_session, from_date=datetime.date(2026, 9, 1), to_date=datetime.date(2026, 9, 30)
    )

    group = _group_for(groups, "A5")
    assert len(group.rows) == 1
    assert group.rows[0].check_in == datetime.date(2026, 9, 10)


def test_neto_is_none_when_price_is_missing(seeded_session):
    a5 = _apartment(seeded_session, "A5")

    create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.BOOKING,
        check_in=datetime.date(2026, 9, 1), check_out=datetime.date(2026, 9, 4),
    )
    seeded_session.commit()

    groups = build_owner_ledger(seeded_session)

    row = _group_for(groups, "A5").rows[0]
    assert row.price is None
    assert row.neto is None
    assert row.owner_share is None
    assert row.manager_share is None
