import datetime

import pytest

from gs_pms import gmail_client
from gs_pms.gmail_client import (
    AIRBNB_CONFIRMATION_QUERY,
    GmailNotAuthorizedError,
    airbnb_confirmation_query,
    load_credentials,
)


def test_airbnb_confirmation_query_bounds_to_roughly_a_year_back():
    now = datetime.datetime(2026, 8, 15, 12, 0, tzinfo=datetime.timezone.utc)

    query = airbnb_confirmation_query(now)

    assert query.startswith(AIRBNB_CONFIRMATION_QUERY)
    assert "after:2025/08/15" in query


def test_airbnb_confirmation_query_never_changes_sender_or_subject():
    query = airbnb_confirmation_query(datetime.datetime.now(datetime.timezone.utc))

    assert 'from:automated@airbnb.com' in query
    assert 'subject:"Reservation confirmed"' in query


def test_seed_token_from_env_writes_file_when_missing(tmp_path, monkeypatch):
    token_path = tmp_path / "gmail_token.json"
    monkeypatch.setattr(gmail_client, "TOKEN_PATH", token_path)
    monkeypatch.setenv("GS_PMS_GMAIL_TOKEN_JSON", '{"fake": "token"}')

    gmail_client._seed_token_from_env()

    assert token_path.read_text() == '{"fake": "token"}'


def test_seed_token_from_env_does_not_overwrite_an_existing_file(tmp_path, monkeypatch):
    """A redeploy shouldn't stomp a token this same process already refreshed
    - env var seeding only fills in when the file is genuinely gone."""
    token_path = tmp_path / "gmail_token.json"
    token_path.write_text('{"existing": "token"}')
    monkeypatch.setattr(gmail_client, "TOKEN_PATH", token_path)
    monkeypatch.setenv("GS_PMS_GMAIL_TOKEN_JSON", '{"fake": "token"}')

    gmail_client._seed_token_from_env()

    assert token_path.read_text() == '{"existing": "token"}'


def test_seed_token_from_env_is_a_noop_without_the_env_var(tmp_path, monkeypatch):
    token_path = tmp_path / "gmail_token.json"
    monkeypatch.setattr(gmail_client, "TOKEN_PATH", token_path)
    monkeypatch.delenv("GS_PMS_GMAIL_TOKEN_JSON", raising=False)

    gmail_client._seed_token_from_env()

    assert not token_path.exists()


def test_load_credentials_still_raises_when_file_and_env_var_are_both_missing(tmp_path, monkeypatch):
    token_path = tmp_path / "gmail_token.json"
    monkeypatch.setattr(gmail_client, "TOKEN_PATH", token_path)
    monkeypatch.delenv("GS_PMS_GMAIL_TOKEN_JSON", raising=False)

    with pytest.raises(GmailNotAuthorizedError):
        load_credentials()
