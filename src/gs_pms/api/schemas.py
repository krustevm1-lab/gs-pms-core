import datetime
import decimal

from pydantic import BaseModel, ConfigDict

from gs_pms.domain.enums import (
    AuditAction,
    BookingRequestStatus,
    Channel,
    CleaningStatus,
    CleaningTaskType,
    ImportItemStatus,
    OwnershipModel,
    ReservationStatus,
    SharedDecision,
    SyncJobType,
    SyncRunStatus,
    UserRole,
)


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    ownership_model: OwnershipModel


class OwnerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str


class OwnerAccountOut(BaseModel):
    id: str
    name: str
    username: str | None
    has_account: bool
    active: bool
    apartment_count: int


class SetOwnerCredentialsIn(BaseModel):
    username: str
    password: str


class OwnerAccountUpdateIn(BaseModel):
    active: bool


class ApartmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    code: str
    organization: OrganizationOut
    owner: OwnerOut | None
    description: str | None
    nightly_price: decimal.Decimal | None
    currency: str | None


class ApartmentUpdateIn(BaseModel):
    description: str | None = None
    nightly_price: decimal.Decimal | None = None
    currency: str | None = None
    # Free text, matching guest_name's pattern - resolved to an Owner row by
    # exact-match-or-create (see owners.get_or_create_owner), not a
    # dropdown of existing owner ids, since typing a name is how this
    # already works for guests and there's no reason owners should differ.
    owner_name: str | None = None


class GuestOut(BaseModel):
    id: str
    full_name: str | None
    phone: str | None
    email: str | None
    reservation_count: int


class GuestUpdateIn(BaseModel):
    phone: str | None = None
    email: str | None = None


class UserAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    username: str
    display_name: str
    role: UserRole
    active: bool
    has_action_password: bool
    has_secondary_password: bool


class UserAccountUpdateIn(BaseModel):
    active: bool
    # Required (and verified against the *acting* user's own
    # action_password_hash, not the target account's) whenever this request
    # actually flips `active` - see users.py's update_user.
    action_password: str | None = None


class SetActionPasswordIn(BaseModel):
    new_password: str


class VerifyActionPasswordIn(BaseModel):
    password: str


class SetSecondaryPasswordIn(BaseModel):
    new_password: str


class LoginEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    username: str
    display_name: str
    role: UserRole
    created_at: datetime.datetime


class ReservationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    apartment_id: str
    apartment_code: str
    channel: Channel
    external_reservation_id: str | None
    check_in: datetime.date
    check_out: datetime.date
    check_in_time: datetime.time | None
    check_out_time: datetime.time | None
    status: ReservationStatus
    negotiated_by: str | None
    guest_name: str | None
    notes: str | None
    price: decimal.Decimal | None
    commission: decimal.Decimal | None
    currency: str | None
    paid: bool
    amount_paid: decimal.Decimal | None
    breakfast: decimal.Decimal | None
    created_at: datetime.datetime
    updated_at: datetime.datetime
    cancelled_at: datetime.datetime | None


class ReservationCreateIn(BaseModel):
    apartment_id: str
    channel: Channel
    check_in: datetime.date
    check_out: datetime.date
    external_reservation_id: str | None = None
    negotiated_by: str | None = None
    guest_name: str | None = None
    notes: str | None = None
    price: decimal.Decimal | None = None
    commission: decimal.Decimal | None = None
    currency: str | None = None


class ReservationUpdateIn(BaseModel):
    guest_name: str | None = None
    paid: bool | None = None
    amount_paid: decimal.Decimal | None = None
    breakfast: decimal.Decimal | None = None
    # Booking.com's commission varies per booking (rate plan, promotions,
    # Genius Program) and its channel-manager API doesn't report the real
    # figure - confirmed 2026-08-26 by comparing two real reservations
    # against Booking's own extranet (18.8% and 16.0% of price, not a
    # fixed rate). Same manual-entry pattern as breakfast for that reason.
    commission: decimal.Decimal | None = None
    # Manually entered once someone actually tells you the time (see
    # Reservation.check_in_time's docstring) - not from a booking platform.
    check_in_time: datetime.time | None = None
    check_out_time: datetime.time | None = None


class ReservationConflictOut(BaseModel):
    detail: str
    conflicting_reservation_ids: list[str]


class UnmatchedImportItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    channel: Channel
    external_reservation_id: str
    check_in: datetime.date | None
    check_out: datetime.date | None
    guest_name: str | None
    room_type_label: str | None
    extranet_url: str | None
    price: decimal.Decimal | None
    commission: decimal.Decimal | None
    currency: str | None
    reason: str | None
    status: ImportItemStatus
    resolved_reservation_id: str | None
    created_at: datetime.datetime


class ResolveUnmatchedImportIn(BaseModel):
    apartment_id: str
    check_in: datetime.date | None = None
    check_out: datetime.date | None = None
    guest_name: str | None = None


class GmailSyncOut(BaseModel):
    messages_seen: int
    queued_for_review: int
    enriched: int = 0
    skipped: int
    reasons: list[str]


class AuditLogEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: AuditAction
    entity_type: str
    entity_id: str
    summary: str
    before_state: str | None
    after_state: str | None
    actor: str | None
    created_at: datetime.datetime


class SyncRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    job_type: SyncJobType
    target_label: str | None
    status: SyncRunStatus
    summary: str
    error_message: str | None
    started_at: datetime.datetime
    finished_at: datetime.datetime


class CleaningTaskItemOut(BaseModel):
    reservation_id: str
    task_type: CleaningTaskType
    apartment_id: str
    apartment_code: str
    task_date: datetime.date
    guest_name: str | None
    hour: datetime.time | None
    status: CleaningStatus
    notes: str | None
    completed_at: datetime.datetime | None


class MarkCleanIn(BaseModel):
    notes: str | None = None


class HousekeepingCleanerLinkOut(BaseModel):
    token: str


class SharedApartmentOptionOut(BaseModel):
    apartment_id: str
    apartment_code: str
    available: bool


class SharedQueueItemOut(BaseModel):
    id: str
    group_code: str
    external_event_id: str
    check_in: datetime.date
    check_out: datetime.date
    decision: SharedDecision
    apartment_options: list[SharedApartmentOptionOut]
    automatic_apartment_code: str | None
    raw_summary: str | None
    created_at: datetime.datetime


class ResolveSharedQueueIn(BaseModel):
    apartment_id: str | None = None
    note: str | None = None


class SharedResolveOut(BaseModel):
    reservation_id: str
    apartment_code: str
    decision: SharedDecision


class ChannelListingOut(BaseModel):
    id: str
    apartment_id: str
    apartment_code: str
    channel: Channel
    external_listing_id: str | None
    feed_url: str | None
    active: bool
    # Used by the frontend to build the full /channel-listings/{id}/calendar.ics?token=...
    # export URL - not a secret in the schema sense (Admin-only route anyway),
    # just the piece the client can't compute itself.
    export_token: str


class ChannelListingCreateIn(BaseModel):
    apartment_id: str
    channel: Channel
    external_listing_id: str | None = None
    feed_url: str | None = None
    active: bool = True


class ChannelListingUpdateIn(BaseModel):
    external_listing_id: str | None = None
    feed_url: str | None = None
    active: bool | None = None


class Beds24RoomMappingOut(BaseModel):
    id: str
    apartment_id: str
    apartment_code: str
    beds24_property_id: int
    beds24_room_id: int
    beds24_unit_id: int | None
    active: bool


class Beds24RoomMappingCreateIn(BaseModel):
    apartment_id: str
    beds24_property_id: int
    beds24_room_id: int
    beds24_unit_id: int | None = None
    active: bool = True


class Beds24RoomMappingUpdateIn(BaseModel):
    beds24_property_id: int | None = None
    beds24_room_id: int | None = None
    beds24_unit_id: int | None = None
    active: bool | None = None


class Beds24BackfillOut(BaseModel):
    bookings_seen: int
    applied: int
    queued_for_review: int
    conflicts: int
    rejected: int


class Beds24HealthCheckOut(BaseModel):
    apartment_code: str
    bookings_checked: int
    missing: list[str]


class SharedInventoryGroupOut(BaseModel):
    id: str
    code: str
    channel: Channel
    feed_url: str | None
    active: bool
    apartment_codes: list[str]


class SharedInventoryGroupUpdateIn(BaseModel):
    feed_url: str | None = None
    active: bool | None = None


class FeedSyncOut(BaseModel):
    events_seen: int
    created: int
    updated: int
    cancelled: int
    unchanged: int
    removed_from_queue: int = 0
    skipped: list[str]
    warnings: list[str]


class DashboardSummaryOut(BaseModel):
    today: datetime.date
    arrivals_today: list[ReservationOut]
    departures_today: list[ReservationOut]
    in_house: list[ReservationOut]
    upcoming_arrivals: list[ReservationOut]
    active_reservation_count: int
    pending_kamm_review_count: int
    channel_mix: dict[Channel, int]


class SyncHealthOut(BaseModel):
    job_type: SyncJobType
    last_status: SyncRunStatus | None
    last_finished_at: datetime.datetime | None
    last_summary: str | None
    failures_last_24h: int


class OversightSummaryOut(BaseModel):
    recent_activity: list[AuditLogEntryOut]
    sync_health: list[SyncHealthOut]
    pending_kamm_review_count: int
    pending_shared_queue_count: int
    pending_housekeeping_count: int
    unpaid_reservation_count: int
    active_reservation_count: int
    total_apartments: int
    total_guests: int


class BookingRequestSubmitIn(BaseModel):
    apartment_id: str
    check_in: datetime.date
    check_out: datetime.date
    guest_name: str
    guest_phone: str | None = None
    guest_email: str | None = None
    notes: str | None = None


class BookingRequestOut(BaseModel):
    id: str
    apartment_id: str
    apartment_code: str
    check_in: datetime.date
    check_out: datetime.date
    guest_name: str
    guest_phone: str | None
    guest_email: str | None
    notes: str | None
    status: BookingRequestStatus
    resolved_reservation_id: str | None
    created_at: datetime.datetime


class BookingRequestRejectIn(BaseModel):
    reason: str | None = None


class OwnerLedgerRowOut(BaseModel):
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


class OwnerLedgerGroupOut(BaseModel):
    apartment_id: str
    apartment_code: str
    owner_name: str
    rows: list[OwnerLedgerRowOut]
