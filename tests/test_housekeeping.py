import datetime

from sqlalchemy import select

from gs_pms.availability import create_reservation
from gs_pms.domain.enums import Channel, CleaningTaskType
from gs_pms.domain.models import Apartment, CleaningTask
from gs_pms.housekeeping import (
    cleaner_token,
    interim_task_date,
    list_cleaning_tasks,
    list_recent_activity,
    mark_task_clean,
    mark_task_pending,
    verify_cleaner_token,
)


def _apartment(session, code: str) -> Apartment:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()


def test_cleaner_token_is_stable_and_verifiable(seeded_session):
    token = cleaner_token()

    assert cleaner_token() == token
    assert verify_cleaner_token(token) is True
    assert verify_cleaner_token("not-the-token") is False


def test_interim_task_date_matches_confirmed_examples():
    check_in = datetime.date(2026, 9, 1)

    assert interim_task_date(check_in, nights=3) is None
    assert interim_task_date(check_in, nights=4) == datetime.date(2026, 9, 3)
    assert interim_task_date(check_in, nights=5) == datetime.date(2026, 9, 3)
    assert interim_task_date(check_in, nights=7) == datetime.date(2026, 9, 4)
    assert interim_task_date(check_in, nights=10) == datetime.date(2026, 9, 6)


def test_a_stay_produces_arrival_and_departure_tasks(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.DIRECT,
        check_in=datetime.date(2026, 9, 1), check_out=datetime.date(2026, 9, 3),
    )
    seeded_session.commit()

    items = list_cleaning_tasks(
        seeded_session, from_date=datetime.date(2026, 8, 25), to_date=datetime.date(2026, 9, 10)
    )
    a5_items = [i for i in items if i.apartment_code == "A5"]

    types = {i.task_type for i in a5_items}
    assert types == {CleaningTaskType.ARRIVAL, CleaningTaskType.DEPARTURE}


def test_a_3_night_stay_gets_no_interim_task(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.DIRECT,
        check_in=datetime.date(2026, 9, 1), check_out=datetime.date(2026, 9, 4),
    )
    seeded_session.commit()

    items = list_cleaning_tasks(
        seeded_session, from_date=datetime.date(2026, 8, 25), to_date=datetime.date(2026, 9, 10)
    )
    a5_items = [i for i in items if i.apartment_code == "A5"]

    assert CleaningTaskType.INTERIM not in {i.task_type for i in a5_items}


def test_a_5_night_stay_gets_one_interim_task_on_day_3(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.DIRECT,
        check_in=datetime.date(2026, 9, 1), check_out=datetime.date(2026, 9, 6),
    )
    seeded_session.commit()

    items = list_cleaning_tasks(
        seeded_session, from_date=datetime.date(2026, 8, 25), to_date=datetime.date(2026, 9, 10)
    )
    interim = [i for i in items if i.apartment_code == "A5" and i.task_type == CleaningTaskType.INTERIM]

    assert len(interim) == 1
    assert interim[0].task_date == datetime.date(2026, 9, 3)


def test_list_defaults_to_pending_when_no_task_row_exists(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.DIRECT,
        check_in=datetime.date.today() - datetime.timedelta(days=1),
        check_out=datetime.date.today() + datetime.timedelta(days=1),
    )
    seeded_session.commit()

    items = list_cleaning_tasks(seeded_session)

    match = next(i for i in items if i.apartment_code == "A5" and i.task_type == CleaningTaskType.DEPARTURE)
    assert match.status.value == "PENDING"
    assert match.completed_at is None


def test_mark_task_clean_returns_none_for_unknown_reservation(seeded_session):
    result = mark_task_clean(seeded_session, "does-not-exist", CleaningTaskType.DEPARTURE)

    assert result is None


def test_mark_task_pending_returns_none_for_unknown_reservation(seeded_session):
    result = mark_task_pending(seeded_session, "does-not-exist", CleaningTaskType.DEPARTURE)

    assert result is None


def test_mark_clean_then_pending_round_trips(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    reservation = create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.DIRECT,
        check_in=datetime.date.today() - datetime.timedelta(days=1),
        check_out=datetime.date.today() + datetime.timedelta(days=1),
    )
    seeded_session.commit()

    cleaned = mark_task_clean(seeded_session, reservation.id, CleaningTaskType.DEPARTURE, "All good")
    assert cleaned is not None
    assert cleaned.status.value == "DONE"
    assert cleaned.notes == "All good"
    assert cleaned.completed_at is not None

    reverted = mark_task_pending(seeded_session, reservation.id, CleaningTaskType.DEPARTURE)
    assert reverted is not None
    assert reverted.status.value == "PENDING"
    assert reverted.completed_at is None


def test_departure_and_interim_are_independent_tasks_on_the_same_reservation(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    reservation = create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.DIRECT,
        check_in=datetime.date(2026, 9, 1), check_out=datetime.date(2026, 9, 6),
    )
    seeded_session.commit()

    mark_task_clean(seeded_session, reservation.id, CleaningTaskType.INTERIM)

    items = list_cleaning_tasks(
        seeded_session, from_date=datetime.date(2026, 8, 25), to_date=datetime.date(2026, 9, 10)
    )
    a5_items = {i.task_type: i for i in items if i.apartment_code == "A5"}

    assert a5_items[CleaningTaskType.INTERIM].status.value == "DONE"
    assert a5_items[CleaningTaskType.DEPARTURE].status.value == "PENDING"


def test_recent_activity_shows_completed_tasks_most_recent_first(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    a2 = _apartment(seeded_session, "A2")
    r1 = create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.DIRECT,
        check_in=datetime.date(2026, 9, 1), check_out=datetime.date(2026, 9, 3),
    )
    r2 = create_reservation(
        seeded_session, apartment_id=a2.id, channel=Channel.DIRECT,
        check_in=datetime.date(2026, 9, 1), check_out=datetime.date(2026, 9, 3),
    )
    seeded_session.commit()

    mark_task_clean(seeded_session, r1.id, CleaningTaskType.DEPARTURE)
    mark_task_clean(seeded_session, r2.id, CleaningTaskType.DEPARTURE)

    # completed_at is wall-clock time, and both marks above can land in the
    # same microsecond on fast hardware - pin them apart explicitly so the
    # ordering assertion below is deterministic rather than a timing race.
    task1 = seeded_session.execute(
        select(CleaningTask).where(CleaningTask.reservation_id == r1.id)
    ).scalar_one()
    task2 = seeded_session.execute(
        select(CleaningTask).where(CleaningTask.reservation_id == r2.id)
    ).scalar_one()
    task1.completed_at = datetime.datetime(2026, 1, 1, 10, 0, tzinfo=datetime.timezone.utc)
    task2.completed_at = datetime.datetime(2026, 1, 1, 11, 0, tzinfo=datetime.timezone.utc)
    seeded_session.commit()

    activity = list_recent_activity(seeded_session)

    assert activity[0].apartment_code == "A2"
    assert activity[1].apartment_code == "A5"
