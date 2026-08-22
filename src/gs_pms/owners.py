"""Owner ledger: the digitized version of the spreadsheet register - one
section per apartment (every apartment gets one, even with zero bookings
in range, so the register always has a place for it), one row per active
reservation inside, with the 60/40 net revenue split already computed.
Nothing here is stored; it's all derived live from Reservation (price,
commission, breakfast) so there's no separate ledger table to keep in sync
- same lazy-computation approach as housekeeping.py. Neto is price minus
commission minus breakfast (breakfast is a cost that comes out of the
split, not a bonus on top of it).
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
class ApartmentLedgerGroup:
    apartment_id: str
    apartment_code: str
    owner_name: str
    rows: list[OwnerLedgerRow]


def build_owner_ledger(
    session: Session,
    *,
    from_date: datetime.date | None = None,
    to_date: datetime.date | None = None,
    owner_id: str | None = None,
) -> list[ApartmentLedgerGroup]:
    """One section per apartment (every apartment, in code order - an
    apartment with nothing booked in range still gets an empty section
    rather than vanishing from the register), one row per active
    reservation inside. Filters by check_in date when a range is given,
    matching how you'd pull "this month's" register in the old spreadsheet.
    owner_id further restricts to just that owner's apartments - used by
    the owner portal (owner_portal.py), where showing every apartment would
    leak other owners' data.
    """
    apartments_stmt = select(Apartment).options(selectinload(Apartment.owner)).order_by(Apartment.code)
    if owner_id is not None:
        apartments_stmt = apartments_stmt.where(Apartment.owner_id == owner_id)

    apartments = session.execute(apartments_stmt).scalars().all()

    stmt = (
        select(Reservation)
        .options(selectinload(Reservation.guest))
        .where(Reservation.status == ReservationStatus.ACTIVE)
    )
    if from_date is not None:
        stmt = stmt.where(Reservation.check_in >= from_date)
    if to_date is not None:
        stmt = stmt.where(Reservation.check_in <= to_date)

    reservations_by_apartment: dict[str, list[Reservation]] = {}
    for reservation in session.execute(stmt).scalars().all():
        reservations_by_apartment.setdefault(reservation.apartment_id, []).append(reservation)

    groups = []
    for apartment in apartments:
        reservations = sorted(
            reservations_by_apartment.get(apartment.id, []), key=lambda r: r.check_in
        )

        rows = []
        for reservation in reservations:
            neto = owner_share = manager_share = None
            if reservation.price is not None:
                commission = reservation.commission or decimal.Decimal("0")
                breakfast = reservation.breakfast or decimal.Decimal("0")
                neto = reservation.price - commission - breakfast
                owner_share = (neto * OWNER_SHARE).quantize(_CENTS)
                manager_share = (neto * MANAGER_SHARE).quantize(_CENTS)

            rows.append(
                OwnerLedgerRow(
                    reservation_id=reservation.id,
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
            )

        groups.append(
            ApartmentLedgerGroup(
                apartment_id=apartment.id,
                apartment_code=apartment.code,
                owner_name=apartment.owner.name if apartment.owner else UNASSIGNED_OWNER_NAME,
                rows=rows,
            )
        )

    return groups
