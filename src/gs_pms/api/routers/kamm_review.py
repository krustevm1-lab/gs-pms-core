from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import ResolveUnmatchedImportIn, UnmatchedImportItemOut
from gs_pms.domain.enums import ImportItemStatus
from gs_pms.domain.models import UnmatchedImportItem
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
    item_id: str, payload: ResolveUnmatchedImportIn, session: Session = Depends(get_session)
) -> UnmatchedImportItem:
    item = session.get(UnmatchedImportItem, item_id)

    if item is None:
        raise HTTPException(status_code=404, detail="Queue item not found.")

    try:
        resolve_unmatched_import_item(
            session,
            item,
            payload.apartment_id,
            check_in=payload.check_in,
            check_out=payload.check_out,
        )
        session.commit()
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return item
