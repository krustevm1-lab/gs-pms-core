import datetime
import decimal

from sqlalchemy import select

from gs_pms.availability import cancel_reservation, create_reservation
from gs_pms.domain.enums import Channel
from gs_pms.domain.models import Apartment
from gs_pms.owners import UNASSIGNED_OWNER_NAME, build_owner_ledger, get_or_create_owner


def _apartment(session, code: str) -> Apartment:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()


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

    group = next(g for g in groups if g.owner_name == "Ivan Georgiev")
    row = group.rows[0]
    assert row.nights == 3
    assert row.price == decimal.Decimal("300.00")
    assert row.commission == decimal.Decimal("50.00")
    assert row.breakfast == decimal.Decimal("20.00")
    assert row.neto == decimal.Decimal("250.00")
    assert row.owner_share == decimal.Decimal("150.00")
    assert row.manager_share == decimal.Decimal("100.00")


def test_reservations_on_apartments_without_an_owner_group_as_unassigned(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    assert a5.owner_id is None

    create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.BOOKING,
        check_in=datetime.date(2026, 9, 1), check_out=datetime.date(2026, 9, 4),
        price=decimal.Decimal("300.00"),
    )
    seeded_session.commit()

    groups = build_owner_ledger(seeded_session)

    group = next(g for g in groups if g.owner_name == UNASSIGNED_OWNER_NAME)
    assert group.rows[0].apartment_code == "A5"


def test_shared_apartments_can_share_one_owner(seeded_session):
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

    group = next(g for g in groups if g.owner_name == "Shared Owner")
    assert {row.apartment_code for row in group.rows} == {"G2", "G6"}


def test_ledger_excludes_cancelled_reservations(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    owner = get_or_create_owner(seeded_session, "Ivan Georgiev")
    a5.owner_id = owner.id

    reservation = create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.BOOKING,
        check_in=datetime.date(2026, 9, 1), check_out=datetime.date(2026, 9, 4),
        price=decimal.Decimal("300.00"),
    )
    cancel_reservation(seeded_session, reservation)
    seeded_session.commit()

    groups = build_owner_ledger(seeded_session)

    assert groups == []


def test_ledger_filters_by_check_in_date_range(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    owner = get_or_create_owner(seeded_session, "Ivan Georgiev")
    a5.owner_id = owner.id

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

    group = next(g for g in groups if g.owner_name == "Ivan Georgiev")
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

    row = groups[0].rows[0]
    assert row.price is None
    assert row.neto is None
    assert row.owner_share is None
    assert row.manager_share is None
