"""The owner's own read-only view of their apartments' ledger - protected
by require_owner_session (api/deps.py), never require_active_session. The
owner_id filter on build_owner_ledger is what keeps this from leaking
other owners' data; there is deliberately no from_date/to_date override
exposed here beyond what the frontend needs to group by month - an owner
sees their whole history, not a scoped window like the internal register.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_current_owner, get_session
from gs_pms.api.schemas import OwnerLedgerGroupOut, OwnerLedgerRowOut
from gs_pms.domain.models import Owner
from gs_pms.owners import build_owner_ledger

router = APIRouter(prefix="/owner", tags=["owner-portal"])


@router.get("/ledger", response_model=list[OwnerLedgerGroupOut])
def get_own_ledger(
    owner: Owner = Depends(get_current_owner), session: Session = Depends(get_session)
) -> list[OwnerLedgerGroupOut]:
    groups = build_owner_ledger(session, owner_id=owner.id)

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
