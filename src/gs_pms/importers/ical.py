"""iCal importer for single-apartment Booking/Airbnb feeds.

Scope: a ChannelListing's feed_url covers exactly one physical apartment
(unlike the shared G2/G6 pool, which goes through a separate shared-queue
path - see shared_inventory.py). Because the apartment is unambiguous here,
an opaque "Not available" block is still safe to record as a reservation.

iCal is a limited source (see project notes): it gives us occupied
intervals and an external UID, rarely guest details. Booking/Airbnb also
typically signal a cancellation by simply dropping the event from the feed
rather than emitting STATUS:CANCELLED, so this importer reconciles removals
- but only up to a safety threshold, so a bad/partial feed fetch can never
silently mass-cancel real reservations (prefer a visible, safe incomplete
state over a wrong automated cancellation).

Cross-channel conflicts are handled asymmetrically, on purpose: several
apartments have their Booking and Airbnb calendars synced together, so the
same physical stay shows up as a block on both. Booking is the primary
source of occupancy (see airbnb_email_import.py for the full rationale), so
when an AIRBNB event collides with an already-active reservation from a
DIFFERENT channel on the same apartment, that's expected - the stay is
already recorded, just confirmed a second time - and is reported as
informational, not a warning needing manual review. The reverse (a Booking
event colliding with something else) still gets flagged: Booking being
primary means we don't want to silently swallow a genuine double-booking on
its own feed.
"""

from __future__ import annotations

import dataclasses
import datetime
import urllib.error
import urllib.request

from icalendar import Calendar
from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.availability import (
    ReservationConflictError,
    cancel_reservation,
    upsert_reservation_from_external,
)
from gs_pms.domain.enums import Channel, ReservationStatus, SyncAction
from gs_pms.domain.models import ChannelListing, Reservation

DEFAULT_MAX_UNEXPLAINED_CANCELLATIONS = 5


class IcalFetchError(Exception):
    pass


@dataclasses.dataclass
class IcalEvent:
    uid: str | None
    check_in: datetime.date
    check_out: datetime.date
    summary: str | None
    cancelled: bool


@dataclasses.dataclass
class IcalSyncResult:
    events_seen: int = 0
    created: int = 0
    updated: int = 0
    cancelled: int = 0
    unchanged: int = 0
    skipped: list[str] = dataclasses.field(default_factory=list)
    confirmed_cross_channel: list[str] = dataclasses.field(default_factory=list)
    warnings: list[str] = dataclasses.field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.warnings


def fetch_ical_feed(url: str, *, timeout_seconds: float = 15.0) -> str:
    try:
        with urllib.request.urlopen(url, timeout=timeout_seconds) as response:
            return response.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, TimeoutError) as exc:
        raise IcalFetchError(f"Could not fetch iCal feed from {url}: {exc}") from exc


def parse_ical_feed(ics_text: str) -> list[IcalEvent]:
    calendar = Calendar.from_ical(ics_text)

    events: list[IcalEvent] = []

    for component in calendar.walk():
        if component.name != "VEVENT":
            continue

        dtstart = component.get("dtstart")
        dtend = component.get("dtend")

        if dtstart is None or dtend is None:
            continue

        uid_raw = component.get("uid")
        uid = str(uid_raw) if uid_raw is not None else None

        summary_raw = component.get("summary")
        summary = str(summary_raw) if summary_raw is not None else None

        status = str(component.get("status") or "").upper()

        events.append(
            IcalEvent(
                uid=uid,
                check_in=_to_date(dtstart.dt),
                check_out=_to_date(dtend.dt),
                summary=summary,
                cancelled=status == "CANCELLED",
            )
        )

    return events


def _to_date(value: datetime.date | datetime.datetime) -> datetime.date:
    if isinstance(value, datetime.datetime):
        return value.date()

    return value


def sync_ical_feed(
    session: Session,
    channel_listing: ChannelListing,
    ics_text: str,
    *,
    max_unexplained_cancellations: int | None = DEFAULT_MAX_UNEXPLAINED_CANCELLATIONS,
) -> IcalSyncResult:
    events = parse_ical_feed(ics_text)
    result = IcalSyncResult(events_seen=len(events))

    seen_external_ids: set[str] = set()

    for event in events:
        if not event.uid:
            result.skipped.append(
                f"Event at {event.check_in} has no UID - skipped, cannot safely deduplicate."
            )
            continue

        if event.check_out <= event.check_in:
            result.skipped.append(
                f"Event {event.uid} has check_out <= check_in ({event.check_in} -> "
                f"{event.check_out}) - skipped as invalid."
            )
            continue

        seen_external_ids.add(event.uid)

        # Cross-apartment UID collision guard - confirmed 2026-08-27 that
        # Airbnb can export the exact same reservation UID onto more than one
        # of a host's own listings (apartments 7065 and A5), even when the
        # two apartments are genuinely unrelated (not a shared-inventory pair
        # like G2/G6). Left unchecked, upsert_reservation_from_external's own
        # apartment-reassignment (correct for its other callers, e.g. Beds24
        # carving a placeholder) would silently ping-pong this reservation
        # back and forth between apartments every sync cycle, whichever
        # listing's feed happens to sync last "winning" - exactly what
        # erased apartment 7065's real stay before this fix. Detected here
        # rather than in upsert_reservation_from_external itself, since that
        # function's other callers rely on it reassigning an apartment when
        # they do mean it.
        existing_elsewhere = session.execute(
            select(Reservation).where(
                Reservation.channel == channel_listing.channel,
                Reservation.external_reservation_id == event.uid,
                Reservation.apartment_id != channel_listing.apartment_id,
                Reservation.status == ReservationStatus.ACTIVE,
            )
        ).scalar_one_or_none()

        if existing_elsewhere is not None and not event.cancelled:
            result.warnings.append(
                f"Event {event.uid} ({event.check_in} -> {event.check_out}) is already an active "
                f"reservation on a different apartment ({existing_elsewhere.apartment_id}) - the "
                "source may be exporting the same booking onto more than one listing. Left as-is; "
                "confirm the correct apartment manually before touching either record."
            )
            continue

        try:
            _, action = upsert_reservation_from_external(
                session,
                channel=channel_listing.channel,
                external_reservation_id=event.uid,
                apartment_id=channel_listing.apartment_id,
                check_in=event.check_in,
                check_out=event.check_out,
                cancelled=event.cancelled,
                notes=event.summary,
            )
        except ReservationConflictError as exc:
            if channel_listing.channel == Channel.AIRBNB and all(
                conflict.channel != Channel.AIRBNB for conflict in exc.conflicts
            ):
                other_channel = exc.conflicts[0].channel.value
                result.confirmed_cross_channel.append(
                    f"Event {event.uid} ({event.check_in} -> {event.check_out}) matches an "
                    f"existing active {other_channel} reservation on this apartment - "
                    "confirmed by cross-channel sync, not booked separately."
                )
            else:
                result.skipped.append(
                    f"Event {event.uid} ({event.check_in} -> {event.check_out}) conflicts with an "
                    "existing active reservation on this apartment - needs manual review."
                )
            continue

        if action == SyncAction.CREATED:
            result.created += 1
        elif action == SyncAction.UPDATED:
            result.updated += 1
        elif action == SyncAction.CANCELLED:
            result.cancelled += 1
        else:
            result.unchanged += 1

    _reconcile_removed_events(
        session,
        channel_listing,
        seen_external_ids,
        result,
        max_unexplained_cancellations,
    )

    return result


def _reconcile_removed_events(
    session: Session,
    channel_listing: ChannelListing,
    seen_external_ids: set[str],
    result: IcalSyncResult,
    max_unexplained_cancellations: int | None,
) -> None:
    active_from_this_channel = session.execute(
        select(Reservation).where(
            Reservation.apartment_id == channel_listing.apartment_id,
            Reservation.channel == channel_listing.channel,
            Reservation.status == ReservationStatus.ACTIVE,
            Reservation.external_reservation_id.is_not(None),
        )
    ).scalars().all()

    removal_candidates = [
        reservation
        for reservation in active_from_this_channel
        if reservation.external_reservation_id not in seen_external_ids
    ]

    if not removal_candidates:
        return

    if (
        max_unexplained_cancellations is not None
        and len(removal_candidates) > max_unexplained_cancellations
    ):
        result.warnings.append(
            f"{len(removal_candidates)} previously active reservations are missing from this "
            f"feed sync, above the safety threshold of {max_unexplained_cancellations}. "
            "Skipped automatic cancellation - this usually means a bad or partial feed fetch. "
            "Review manually before re-syncing."
        )
        return

    for reservation in removal_candidates:
        cancel_reservation(
            session,
            reservation,
            reason="No longer present in the synced iCal feed.",
        )
        result.cancelled += 1
