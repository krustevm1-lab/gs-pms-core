from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_current_user, get_session
from gs_pms.api.schemas import ResolveUnmatchedImportIn, UnmatchedImportItemOut
from gs_pms.audit import record_audit_event
from gs_pms.domain.enums import AuditAction, ImportItemStatus
from gs_pms.domain.models import Apartment, UnmatchedImportItem, User
from gs_pms.importers.kamm_import import resolve_unmatched_import_item

router = APIRouter(prefix="/kamm/unmatched", tags=["kamm"])


@router.get("", response_model=list[UnmatchedImportItemOut])
def list_unmatched(session: Session = Depends(get_session)) -> list[UnmatchedImportItem]:
    stmt = (
        select(UnmatchedImportItem)
        .where(UnmatchedImportItem.status == ImportItemStatus.PENDING)
        .order_by(UnmatchedImportItem.created_at.desc())
    )

    return list(session.execute(stmt).scalars().all())


@router.post("/{item_id}/resolve", response_model=UnmatchedImportItemOut)
def resolve_unmatched(
    item_id: str,
    payload: ResolveUnmatchedImportIn,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> UnmatchedImportItem:
    item = session.get(UnmatchedImportItem, item_id)

    if item is None:
        raise HTTPException(status_code=404, detail="Queue item not found.")

    try:
        reservation = resolve_unmatched_import_item(
            session,
            item,
            payload.apartment_id,
            check_in=payload.check_in,
            check_out=payload.check_out,
            guest_name=payload.guest_name,
        )
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    apartment = session.get(Apartment, payload.apartment_id)

    record_audit_event(
        session,
        action=AuditAction.KAMM_ITEM_RESOLVED,
        entity_type="UnmatchedImportItem",
        entity_id=item.id,
        summary=(
            f"Resolved KAMM reservation {item.external_reservation_id} to apartment "
            f"{apartment.code if apartment else payload.apartment_id} "
            f"({reservation.check_in} -> {reservation.check_out})."
        ),
        before_state="status=PENDING",
        after_state="status=RESOLVED",
        actor=current_user.display_name,
    )
    session.commit()

    return item


@router.post("/{item_id}/dismiss", response_model=UnmatchedImportItemOut)
def dismiss_unmatched(
    item_id: str,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> UnmatchedImportItem:
    """For a queue item nobody intends to chase down - a stale, already-over
    stay where the apartment is unrecoverable without guesswork. Distinct
    from resolving: no reservation is created, so no revenue is recorded for
    it. That's a deliberate, visible decision, not a fix, hence its own
    audit action rather than reusing KAMM_ITEM_RESOLVED.
    """
    item = session.get(UnmatchedImportItem, item_id)

    if item is None:
        raise HTTPException(status_code=404, detail="Queue item not found.")

    if item.status != ImportItemStatus.PENDING:
        raise HTTPException(status_code=409, detail="This item is no longer pending.")

    item.status = ImportItemStatus.DISMISSED

    record_audit_event(
        session,
        action=AuditAction.KAMM_ITEM_DISMISSED,
        entity_type="UnmatchedImportItem",
        entity_id=item.id,
        summary=f"Dismissed unresolved {item.channel.value} item {item.external_reservation_id} without creating a reservation.",
        before_state="status=PENDING",
        after_state="status=DISMISSED",
        actor=current_user.display_name,
    )
    session.commit()

    return item
