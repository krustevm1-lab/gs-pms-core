"""Owner ledger: the digitized version of the spreadsheet register - one
row per active reservation, per owner, with the 60/40 net revenue split
already computed. Nothing here is stored; it's all derived live from
Reservation (price, commission, breakfast) so there's no separate ledger
table to keep in sync - same lazy-computation approach as housekeeping.py.
"""

from __future__ import annotations

import dataclasses
import datetime
import decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gs_pms.domain.enums import ReservationStatus
from gs_pms.domain.models import Apartment, Owner, Reservation

# Fixed for every apartment, every owner, KAMM included - not a per-owner
# setting (confirmed - this isn't a negotiated rate that varies).
OWNER_SHARE = decimal.Decimal("0.60")
MANAGER_SHARE = decimal.Decimal("0.40")

UNASSIGNED_OWNER_NAME = "Unassigned"

_CENTS = decimal.Decimal("0.01")


def get_or_create_owner(session: Session, name: str) -> Owner:
    """Matches by exact name - same simple, no-fuzzy-matching rationale as
    get_or_create_guest (a duplicate row is a low-cost mistake; silently
    merging two different owners is not)."""
    existing = session.execute(select(Owner).where(Owner.name == name)).scalar_one_or_none()

    if existing is not None:
        return existing

    owner = Owner(name=name)
    session.add(owner)
    session.flush()

    return owner


@dataclasses.dataclass
class OwnerLedgerRow:
    reservation_id: str
    apartment_code: str
    guest_name: str | None
    check_in: datetime.date
    check_out: datetime.date
    nights: int
    price: decimal.Decimal | None
    commission: decimal.Decimal | None
    breakfast: decimal.Decimal | None
    neto: decimal.Decimal | None
    owner_share: decimal.Decimal | None
    manager_share: decimal.Decimal | None
    currency: str | None


@dataclasses.dataclass
class OwnerLedgerGroup:
    owner_name: str
    rows: list[OwnerLedgerRow]


def build_owner_ledger(
    session: Session,
    *,
    from_date: datetime.date | None = None,
    to_date: datetime.date | None = None,
) -> list[OwnerLedgerGroup]:
    """One row per active reservation, grouped by the apartment's assigned
    owner (or "Unassigned" if none is set yet - so a booking is never
    silently hidden just because nobody's filled that in). Filters by
    check_in date when a range is given, matching how you'd pull "this
    month's" register in the old spreadsheet.
    """
    stmt = (
        select(Reservation)
        .options(
            selectinload(Reservation.apartment).selectinload(Apartment.owner),
            selectinload(Reservation.guest),
        )
        .where(Reservation.status == ReservationStatus.ACTIVE)
    )
    if from_date is not None:
        stmt = stmt.where(Reservation.check_in >= from_date)
    if to_date is not None:
        stmt = stmt.where(Reservation.check_in <= to_date)

    reservations = session.execute(stmt).scalars().all()

    groups: dict[str, list[OwnerLedgerRow]] = {}
    for reservation in reservations:
        owner_name = (
            reservation.apartment.owner.name if reservation.apartment.owner else UNASSIGNED_OWNER_NAME
        )

        neto = owner_share = manager_share = None
        if reservation.price is not None:
            commission = reservation.commission or decimal.Decimal("0")
            neto = reservation.price - commission
            owner_share = (neto * OWNER_SHARE).quantize(_CENTS)
            manager_share = (neto * MANAGER_SHARE).quantize(_CENTS)

        row = OwnerLedgerRow(
            reservation_id=reservation.id,
            apartment_code=reservation.apartment.code,
            guest_name=reservation.guest.full_name if reservation.guest else None,
            check_in=reservation.check_in,
            check_out=reservation.check_out,
            nights=(reservation.check_out - reservation.check_in).days,
            price=reservation.price,
            commission=reservation.commission,
            breakfast=reservation.breakfast,
            neto=neto,
            owner_share=owner_share,
            manager_share=manager_share,
            currency=reservation.currency,
        )
        groups.setdefault(owner_name, []).append(row)

    return [
        OwnerLedgerGroup(owner_name=name, rows=sorted(rows, key=lambda r: r.check_in))
        for name, rows in sorted(groups.items())
    ]
