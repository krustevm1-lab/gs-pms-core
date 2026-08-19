import datetime

from sqlalchemy import select

from gs_pms.availability import create_reservation
from gs_pms.domain.enums import Channel
from gs_pms.domain.models import Apartment
from gs_pms.housekeeping import (
    cleaner_token,
    list_housekeeping_items,
    mark_reservation_clean,
    mark_reservation_pending,
    verify_cleaner_token,
)


def _apartment(session, code: str) -> Apartment:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()


def test_cleaner_token_is_stable_and_verifiable(seeded_session):
    token = cleaner_token()

    assert cleaner_token() == token
    assert verify_cleaner_token(token) is True
    assert verify_cleaner_token("not-the-token") is False


def test_list_defaults_to_pending_when_no_task_exists(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.DIRECT,
        check_in=datetime.date.today() - datetime.timedelta(days=1),
        check_out=datetime.date.today() + datetime.timedelta(days=1),
    )
    seeded_session.commit()

    items = list_housekeeping_items(seeded_session)

    match = next(i for i in items if i.apartment_code == "A5")
    assert match.status.value == "PENDING"
    assert match.completed_at is None


def test_mark_reservation_clean_returns_none_for_unknown_reservation(seeded_session):
    result = mark_reservation_clean(seeded_session, "does-not-exist")

    assert result is None


def test_mark_reservation_pending_returns_none_for_unknown_reservation(seeded_session):
    result = mark_reservation_pending(seeded_session, "does-not-exist")

    assert result is None


def test_mark_clean_then_pending_round_trips(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    reservation = create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.DIRECT,
        check_in=datetime.date.today() - datetime.timedelta(days=1),
        check_out=datetime.date.today() + datetime.timedelta(days=1),
    )
    seeded_session.commit()

    cleaned = mark_reservation_clean(seeded_session, reservation.id, "All good")
    assert cleaned is not None
    assert cleaned.status.value == "DONE"
    assert cleaned.notes == "All good"
    assert cleaned.completed_at is not None

    reverted = mark_reservation_pending(seeded_session, reservation.id)
    assert reverted is not None
    assert reverted.status.value == "PENDING"
    assert reverted.completed_at is None
