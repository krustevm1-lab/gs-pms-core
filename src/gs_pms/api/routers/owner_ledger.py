import datetime

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import OwnerLedgerGroupOut, OwnerLedgerRowOut
from gs_pms.owners import build_owner_ledger

router = APIRouter(prefix="/owner-ledger", tags=["owner-ledger"])


@router.get("", response_model=list[OwnerLedgerGroupOut])
def get_owner_ledger(
    from_date: datetime.date | None = None,
    to_date: datetime.date | None = None,
    session: Session = Depends(get_session),
) -> list[OwnerLedgerGroupOut]:
    groups = build_owner_ledger(session, from_date=from_date, to_date=to_date)

    return [
        OwnerLedgerGroupOut(
            apartment_id=group.apartment_id,
            apartment_code=group.apartment_code,
            owner_name=group.owner_name,
            rows=[
                OwnerLedgerRowOut(
                    reservation_id=row.reservation_id,
                    guest_name=row.guest_name,
                    check_in=row.check_in,
                    check_out=row.check_out,
                    nights=row.nights,
                    price=row.price,
                    commission=row.commission,
                    breakfast=row.breakfast,
                    neto=row.neto,
                    owner_share=row.owner_share,
                    manager_share=row.manager_share,
                    currency=row.currency,
                )
                for row in group.rows
            ],
        )
        for group in groups
    ]
