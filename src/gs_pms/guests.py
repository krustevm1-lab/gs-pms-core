"""Guest record helpers."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.domain.models import Guest


def get_or_create_guest(session: Session, full_name: str) -> Guest:
    """Matches by exact full_name. Deliberately simple - no fuzzy matching,
    which could silently merge two different guests who happen to share a
    name. A duplicate Guest row for the same real person is a low-cost
    mistake; merging two different people's data is not.
    """
    existing = session.execute(
        select(Guest).where(Guest.full_name == full_name)
    ).scalar_one_or_none()

    if existing is not None:
        return existing

    guest = Guest(full_name=full_name)
    session.add(guest)
    session.flush()

    return guest
