import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gs_pms.api.deps import get_current_user, get_session
from gs_pms.api.schemas import ReservationCreateIn, ReservationOut, ReservationUpdateIn
from gs_pms.audit import record_audit_event
from gs_pms.availability import (
    ReservationConflictError,
    cancel_reservation,
    create_reservation,
    update_reservation_guest,
)
from gs_pms.domain.enums import AuditAction, ImportItemStatus, ReservationStatus
from gs_pms.domain.models import Reservation, UnmatchedImportItem, User
from gs_pms.guests import get_or_create_guest

router = APIRouter(prefix="/reservations", tags=["reservations"])


def reservation_to_out(reservation: Reservation) -> ReservationOut:
    return ReservationOut(
        id=reservation.id,
        apartment_id=reservation.apartment_id,
        apartment_code=reservation.apartment.code,
        channel=reservation.channel,
        external_reservation_id=reservation.external_reservation_id,
        check_in=reservation.check_in,
        check_out=reservation.check_out,
        check_in_time=reservation.check_in_time,
        check_out_time=reservation.check_out_time,
        status=reservation.status,
        negotiated_by=reservation.negotiated_by,
        guest_name=reservation.guest.full_name if reservation.guest else None,
        notes=reservation.notes,
        price=reservation.price,
        commission=reservation.commission,
        currency=reservation.currency,
        paid=reservation.paid,
        amount_paid=reservation.amount_paid,
        breakfast=reservation.breakfast,
        created_at=reservation.created_at,
        updated_at=reservation.updated_at,
        cancelled_at=reservation.cancelled_at,
    )


@router.get("", response_model=list[ReservationOut])
def list_reservations(
    apartment_id: str | None = None,
    status: ReservationStatus | None = None,
    from_date: datetime.date | None = None,
    to_date: datetime.date | None = None,
    session: Session = Depends(get_session),
) -> list[ReservationOut]:
    stmt = select(Reservation).options(
        selectinload(Reservation.apartment), selectinload(Reservation.guest)
    )

    if apartment_id:
        stmt = stmt.where(Reservation.apartment_id == apartment_id)
    if status:
        stmt = stmt.where(Reservation.status == status)
    if from_date:
        stmt = stmt.where(Reservation.check_out > from_date)
    if to_date:
        stmt = stmt.where(Reservation.check_in < to_date)

    stmt = stmt.order_by(Reservation.check_in)

    reservations = session.execute(stmt).scalars().all()

    return [reservation_to_out(reservation) for reservation in reservations]


@router.post("", response_model=ReservationOut, status_code=201)
def create_reservation_endpoint(
    payload: ReservationCreateIn,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ReservationOut:
    guest_id = get_or_create_guest(session, payload.guest_name).id if payload.guest_name else None

    try:
        reservation = create_reservation(
            session,
            apartment_id=payload.apartment_id,
            channel=payload.channel,
            check_in=payload.check_in,
            check_out=payload.check_out,
            external_reservation_id=payload.external_reservation_id,
            negotiated_by=payload.negotiated_by,
            guest_id=guest_id,
            notes=payload.notes,
            price=payload.price,
            commission=payload.commission,
            currency=payload.currency,
        )
        session.commit()
    except ReservationConflictError as exc:
        conflicting_ids = [c.id for c in exc.conflicts]
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail={
                "message": "This apartment is not available for the requested dates.",
                "conflicting_reservation_ids": conflicting_ids,
            },
        ) from exc

    record_audit_event(
        session,
        action=AuditAction.RESERVATION_CREATED,
        entity_type="Reservation",
        entity_id=reservation.id,
        summary=(
            f"Created {reservation.channel.value} reservation for "
            f"{reservation.apartment.code} ({reservation.check_in} -> {reservation.check_out})."
        ),
        after_state=f"status={reservation.status.value}",
        actor=current_user.display_name,
    )
    session.commit()

    return reservation_to_out(reservation)


@router.patch("/{reservation_id}", response_model=ReservationOut)
def update_reservation_endpoint(
    reservation_id: str,
    payload: ReservationUpdateIn,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ReservationOut:
    reservation = session.get(Reservation, reservation_id)

    if reservation is None:
        raise HTTPException(status_code=404, detail="Reservation not found.")

    # Only touch fields actually present in the request body - PATCH is a
    # partial update. Checking payload.guest_name/paid for None isn't enough
    # to mean "not provided", since None is also a legitimate value (clear
    # the guest, or "not marking paid"); a payment-only PATCH with guest_name
    # absent would otherwise silently wipe the guest via update_reservation_guest.
    fields_set = payload.model_fields_set

    if "guest_name" in fields_set:
        before_guest = reservation.guest.full_name if reservation.guest else None
        update_reservation_guest(session, reservation, payload.guest_name)
        after_guest = reservation.guest.full_name if reservation.guest else None

        if before_guest != after_guest:
            record_audit_event(
                session,
                action=AuditAction.RESERVATION_UPDATED,
                entity_type="Reservation",
                entity_id=reservation.id,
                summary=(
                    f"Updated guest on {reservation.channel.value} reservation for "
                    f"{reservation.apartment.code} ({reservation.check_in} -> {reservation.check_out})."
                ),
                before_state=f"guest={before_guest or '—'}",
                after_state=f"guest={after_guest or '—'}",
                actor=current_user.display_name,
            )

    if "paid" in fields_set:
        before_paid, before_amount = reservation.paid, reservation.amount_paid
        reservation.paid = payload.paid if payload.paid is not None else reservation.paid
        reservation.amount_paid = payload.amount_paid

        if before_paid != reservation.paid or before_amount != reservation.amount_paid:
            record_audit_event(
                session,
                action=AuditAction.RESERVATION_UPDATED,
                entity_type="Reservation",
                entity_id=reservation.id,
                summary=(
                    f"Updated payment on {reservation.channel.value} reservation for "
                    f"{reservation.apartment.code} ({reservation.check_in} -> {reservation.check_out})."
                ),
                before_state=f"paid={before_paid}, amount={before_amount if before_amount is not None else '—'}",
                after_state=(
                    f"paid={reservation.paid}, "
                    f"amount={reservation.amount_paid if reservation.amount_paid is not None else '—'}"
                ),
                actor=current_user.display_name,
            )

    if "breakfast" in fields_set:
        before_breakfast = reservation.breakfast
        reservation.breakfast = payload.breakfast

        if before_breakfast != reservation.breakfast:
            record_audit_event(
                session,
                action=AuditAction.RESERVATION_UPDATED,
                entity_type="Reservation",
                entity_id=reservation.id,
                summary=(
                    f"Updated breakfast charge on {reservation.channel.value} reservation for "
                    f"{reservation.apartment.code} ({reservation.check_in} -> {reservation.check_out})."
                ),
                before_state=f"breakfast={before_breakfast if before_breakfast is not None else '—'}",
                after_state=f"breakfast={reservation.breakfast if reservation.breakfast is not None else '—'}",
                actor=current_user.display_name,
            )

    if "commission" in fields_set:
        before_commission = reservation.commission
        reservation.commission = payload.commission

        if before_commission != reservation.commission:
            record_audit_event(
                session,
                action=AuditAction.RESERVATION_UPDATED,
                entity_type="Reservation",
                entity_id=reservation.id,
                summary=(
                    f"Updated commission on {reservation.channel.value} reservation for "
                    f"{reservation.apartment.code} ({reservation.check_in} -> {reservation.check_out})."
                ),
                before_state=f"commission={before_commission if before_commission is not None else '—'}",
                after_state=f"commission={reservation.commission if reservation.commission is not None else '—'}",
                actor=current_user.display_name,
            )

    if "check_in_time" in fields_set or "check_out_time" in fields_set:
        before_in, before_out = reservation.check_in_time, reservation.check_out_time
        if "check_in_time" in fields_set:
            reservation.check_in_time = payload.check_in_time
        if "check_out_time" in fields_set:
            reservation.check_out_time = payload.check_out_time

        if before_in != reservation.check_in_time or before_out != reservation.check_out_time:
            record_audit_event(
                session,
                action=AuditAction.RESERVATION_UPDATED,
                entity_type="Reservation",
                entity_id=reservation.id,
                summary=(
                    f"Updated arrival/departure time on {reservation.channel.value} reservation for "
                    f"{reservation.apartment.code} ({reservation.check_in} -> {reservation.check_out})."
                ),
                before_state=(
                    f"check_in_time={before_in or '—'}, check_out_time={before_out or '—'}"
                ),
                after_state=(
                    f"check_in_time={reservation.check_in_time or '—'}, "
                    f"check_out_time={reservation.check_out_time or '—'}"
                ),
                actor=current_user.display_name,
            )

    session.commit()

    return reservation_to_out(reservation)


@router.post("/{reservation_id}/cancel", response_model=ReservationOut)
def cancel_reservation_endpoint(
    reservation_id: str,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ReservationOut:
    reservation = session.get(Reservation, reservation_id)

    if reservation is None:
        raise HTTPException(status_code=404, detail="Reservation not found.")

    before_status = reservation.status.value
    cancel_reservation(session, reservation, reason="Cancelled via API.")

    record_audit_event(
        session,
        action=AuditAction.RESERVATION_CANCELLED,
        entity_type="Reservation",
        entity_id=reservation.id,
        summary=(
            f"Cancelled {reservation.channel.value} reservation for "
            f"{reservation.apartment.code} ({reservation.check_in} -> {reservation.check_out})."
        ),
        before_state=f"status={before_status}",
        after_state=f"status={reservation.status.value}",
        actor=current_user.display_name,
    )
    session.commit()

    return reservation_to_out(reservation)


@router.post("/{reservation_id}/reopen-for-review", response_model=ReservationOut)
def reopen_for_review(
    reservation_id: str,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ReservationOut:
    """For a reservation that was resolved wrong enough to redo from scratch,
    not just correct in place - cancels it and puts it (back) into the
    KAMM/Airbnb review queue as a fresh PENDING item, so it can be
    re-resolved to a different apartment/dates from scratch.

    Works for any active reservation, not only ones that originally came
    from a queue item: if a RESOLVED item already points at this
    reservation, that item is reused; otherwise a new queue item is built
    from the reservation's own data. The new item's external_reservation_id
    is always synthesized from the reservation's own id (never the
    reservation's real external id) so it can never collide with the
    uniqueness constraint against a genuine external id from that channel -
    the original external id, if any, is preserved in `reason` instead.
    """
    reservation = session.get(Reservation, reservation_id)

    if reservation is None:
        raise HTTPException(status_code=404, detail="Reservation not found.")

    item = session.execute(
        select(UnmatchedImportItem).where(
            UnmatchedImportItem.resolved_reservation_id == reservation_id,
            UnmatchedImportItem.status == ImportItemStatus.RESOLVED,
        )
    ).scalar_one_or_none()

    if item is None:
        item = UnmatchedImportItem(
            channel=reservation.channel,
            external_reservation_id=f"reopened-{reservation.id}",
            check_in=reservation.check_in,
            check_out=reservation.check_out,
            guest_name=reservation.guest.full_name if reservation.guest else None,
            price=reservation.price,
            commission=reservation.commission,
            currency=reservation.currency,
            reason=(
                "Reopened for review from an existing reservation "
                f"(original external id: {reservation.external_reservation_id or '—'})."
            ),
        )
        session.add(item)

    cancel_reservation(session, reservation, reason="Reopened for review.")
    item.status = ImportItemStatus.PENDING
    item.resolved_apartment_id = None
    item.resolved_reservation_id = None

    record_audit_event(
        session,
        action=AuditAction.KAMM_ITEM_REOPENED,
        entity_type="UnmatchedImportItem",
        entity_id=item.id,
        summary=(
            f"Reopened {item.channel.value} reservation {item.external_reservation_id} for review - "
            f"cancelled its {reservation.apartment.code} reservation and returned it to the queue."
        ),
        before_state="status=RESOLVED",
        after_state="status=PENDING",
        actor=current_user.display_name,
    )
    session.commit()

    return reservation_to_out(reservation)
