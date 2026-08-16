from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_current_user, get_session
from gs_pms.api.schemas import (
    ResolveSharedQueueIn,
    SharedApartmentOptionOut,
    SharedQueueItemOut,
    SharedResolveOut,
)
from gs_pms.domain.models import SharedInventoryGroup, SharedQueueItem, User
from gs_pms.shared_inventory import (
    SharedAssignmentBlockedError,
    evaluate_shared_assignment,
    resolve_shared_queue_item,
)

router = APIRouter(prefix="/shared-queue", tags=["shared-queue"])


def _to_out(session: Session, item: SharedQueueItem, group: SharedInventoryGroup) -> SharedQueueItemOut:
    evaluation = evaluate_shared_assignment(session, group, item.check_in, item.check_out)

    return SharedQueueItemOut(
        id=item.id,
        group_code=group.code,
        external_event_id=item.external_event_id,
        check_in=item.check_in,
        check_out=item.check_out,
        decision=evaluation.decision,
        apartment_options=[
            SharedApartmentOptionOut(
                apartment_id=option.apartment.id,
                apartment_code=option.apartment.code,
                available=option.available,
            )
            for option in evaluation.options
        ],
        automatic_apartment_code=(
            evaluation.automatic_apartment.code if evaluation.automatic_apartment else None
        ),
        raw_summary=item.raw_summary,
        created_at=item.created_at,
    )


@router.get("", response_model=list[SharedQueueItemOut])
def list_shared_queue(session: Session = Depends(get_session)) -> list[SharedQueueItemOut]:
    stmt = (
        select(SharedQueueItem)
        .where(SharedQueueItem.resolved_reservation_id.is_(None))
        .order_by(SharedQueueItem.created_at.desc())
    )
    items = session.execute(stmt).scalars().all()

    out = []
    for item in items:
        group = session.get(SharedInventoryGroup, item.shared_inventory_group_id)
        out.append(_to_out(session, item, group))

    return out


@router.post("/{item_id}/resolve", response_model=SharedResolveOut)
def resolve_shared_queue_endpoint(
    item_id: str,
    payload: ResolveSharedQueueIn,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> SharedResolveOut:
    item = session.get(SharedQueueItem, item_id)

    if item is None:
        raise HTTPException(status_code=404, detail="Shared queue item not found.")

    group = session.get(SharedInventoryGroup, item.shared_inventory_group_id)

    try:
        reservation, decision = resolve_shared_queue_item(
            session,
            item,
            group,
            apartment_id=payload.apartment_id,
            note=payload.note,
            actor=current_user.display_name,
        )
        session.commit()
    except SharedAssignmentBlockedError as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return SharedResolveOut(
        reservation_id=reservation.id,
        apartment_code=reservation.apartment.code,
        decision=decision,
    )
