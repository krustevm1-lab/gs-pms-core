import datetime

from gs_pms.gmail_client import AIRBNB_CONFIRMATION_QUERY, airbnb_confirmation_query


def test_airbnb_confirmation_query_bounds_to_roughly_a_year_back():
    now = datetime.datetime(2026, 8, 15, 12, 0, tzinfo=datetime.timezone.utc)

    query = airbnb_confirmation_query(now)

    assert query.startswith(AIRBNB_CONFIRMATION_QUERY)
    assert "after:2025/08/15" in query


def test_airbnb_confirmation_query_never_changes_sender_or_subject():
    query = airbnb_confirmation_query(datetime.datetime.now(datetime.timezone.utc))

    assert 'from:automated@airbnb.com' in query
    assert 'subject:"Reservation confirmed"' in query
