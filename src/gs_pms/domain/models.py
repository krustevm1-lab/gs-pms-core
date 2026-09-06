from __future__ import annotations

import datetime
import decimal
import uuid

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Table,
    UniqueConstraint,
    Column,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
)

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


class Base(DeclarativeBase):
    pass


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


shared_inventory_apartments = Table(
    "shared_inventory_apartments",
    Base.metadata,
    Column("shared_inventory_group_id", ForeignKey("shared_inventory_groups.id"), primary_key=True),
    Column("apartment_id", ForeignKey("apartments.id"), primary_key=True),
)


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String, unique=True)
    ownership_model: Mapped[OwnershipModel] = mapped_column(Enum(OwnershipModel))

    apartments: Mapped[list["Apartment"]] = relationship(back_populates="organization")


class Owner(Base):
    """An external owner an AMM/KAMM apartment's net revenue is split with
    (60% owner / 40% manager - see owners.py). Nullable on Apartment rather
    than required: not every apartment necessarily has one assigned yet, and
    the owner ledger should still work (grouped as "Unassigned") in the
    meantime rather than hiding those apartments' bookings. G2/G6 share one
    Owner row, same as they already share one SharedInventoryGroup - so one
    login covers both.

    username/password_hash/active are for the owner's own read-only portal
    (owner_auth.py) - a real login, deliberately isolated from the staff
    User/UserRole system (its own session cookie, its own auth module) so
    an owner session can never be mistaken for staff access or vice versa.
    Both nullable: most Owner rows won't have a login set up (Admin creates
    one manually per owner, there's no self-registration)."""

    __tablename__ = "owners"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String, unique=True)

    username: Mapped[str | None] = mapped_column(String, unique=True, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    active: Mapped[bool] = mapped_column(default=True)

    apartments: Mapped[list["Apartment"]] = relationship(back_populates="owner")


class Apartment(Base):
    __tablename__ = "apartments"
    __table_args__ = (UniqueConstraint("code", name="uq_apartment_code"),)

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    code: Mapped[str] = mapped_column(String, index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    owner_id: Mapped[str | None] = mapped_column(ForeignKey("owners.id"), nullable=True)

    # Guest-facing content for the public /book page - all optional since
    # they didn't exist before that page did, and an apartment with none of
    # this filled in should just show up plainer, not be excluded from
    # search results. Photos are deliberately NOT a column here - they're
    # bundled as static frontend assets keyed by apartment code (see
    # web/src/apartmentPhotos.ts), the same pattern already used for
    # avatars/logo/mascot, since Render's ephemeral disk already broke two
    # other features this session that tried to persist a file on it.
    description: Mapped[str | None] = mapped_column(String, nullable=True)
    nightly_price: Mapped[decimal.Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    currency: Mapped[str | None] = mapped_column(String, nullable=True)

    organization: Mapped[Organization] = relationship(back_populates="apartments")
    owner: Mapped[Owner | None] = relationship(back_populates="apartments")
    channel_listings: Mapped[list["ChannelListing"]] = relationship(back_populates="apartment")
    reservations: Mapped[list["Reservation"]] = relationship(back_populates="apartment")

    def __repr__(self) -> str:  # pragma: no cover
        return f"Apartment(code={self.code!r})"


class ChannelListing(Base):
    __tablename__ = "channel_listings"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    apartment_id: Mapped[str] = mapped_column(ForeignKey("apartments.id"))
    channel: Mapped[Channel] = mapped_column(Enum(Channel))
    external_listing_id: Mapped[str | None] = mapped_column(String, nullable=True)
    active: Mapped[bool] = mapped_column(default=True)
    feed_url: Mapped[str | None] = mapped_column(String, nullable=True)

    apartment: Mapped[Apartment] = relationship(back_populates="channel_listings")


class Beds24RoomMapping(Base):
    """Which Beds24 property/room/unit fulfills a given physical apartment.

    beds24_unit_id is only set for a shared multi-unit room type (Beds24's
    "qty > 1" rooms, e.g. G2/G6 sharing one room type as unit 1 vs unit 2) -
    null for a plain 1:1 room, matching how Beds24's own booking payload
    reports unitId.
    """

    __tablename__ = "beds24_room_mappings"
    __table_args__ = (
        UniqueConstraint("apartment_id", name="uq_beds24_mapping_apartment"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    apartment_id: Mapped[str] = mapped_column(ForeignKey("apartments.id"))
    beds24_property_id: Mapped[int] = mapped_column(Integer)
    beds24_room_id: Mapped[int] = mapped_column(Integer)
    beds24_unit_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active: Mapped[bool] = mapped_column(default=True)

    apartment: Mapped[Apartment] = relationship()


class Guest(Base):
    __tablename__ = "guests"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    full_name: Mapped[str | None] = mapped_column(String, nullable=True)
    phone: Mapped[str | None] = mapped_column(String, nullable=True)
    email: Mapped[str | None] = mapped_column(String, nullable=True)


class Reservation(Base):
    __tablename__ = "reservations"
    __table_args__ = (
        UniqueConstraint(
            "channel", "external_reservation_id", name="uq_reservation_external_id"
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)

    apartment_id: Mapped[str] = mapped_column(ForeignKey("apartments.id"))
    channel: Mapped[Channel] = mapped_column(Enum(Channel))
    external_reservation_id: Mapped[str | None] = mapped_column(String, nullable=True)

    guest_id: Mapped[str | None] = mapped_column(ForeignKey("guests.id"), nullable=True)

    check_in: Mapped[datetime.date] = mapped_column()
    check_out: Mapped[datetime.date] = mapped_column()

    # Manually entered once someone actually tells you (a guest calling to
    # say they'll leave at 11, say) - not from a booking platform, which
    # only ever gives a date. Used by housekeeping.py to tell the cleaner
    # when it's actually safe to go in, not just which day.
    check_in_time: Mapped[datetime.time | None] = mapped_column(nullable=True)
    check_out_time: Mapped[datetime.time | None] = mapped_column(nullable=True)

    status: Mapped[ReservationStatus] = mapped_column(
        Enum(ReservationStatus), default=ReservationStatus.ACTIVE
    )

    negotiated_by: Mapped[str | None] = mapped_column(String, nullable=True)
    notes: Mapped[str | None] = mapped_column(String, nullable=True)

    price: Mapped[decimal.Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    commission: Mapped[decimal.Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    currency: Mapped[str | None] = mapped_column(String, nullable=True)

    # Deliberately just a flag + an amount, not a payments ledger table - a
    # single manual paid/unpaid marker covers the actual need right now.
    # amount_paid is independent of `paid` (doesn't have to equal `price`),
    # so a partial deposit can be recorded without implying "fully paid."
    paid: Mapped[bool] = mapped_column(default=False)
    amount_paid: Mapped[decimal.Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)

    # Manually entered, like paid/amount_paid - never comes from an OTA feed
    # or email, only ever known once someone actually charges it. Used by
    # the owner ledger (owners.py): neto = price - commission - breakfast,
    # tracked on its own column per the existing register format (a
    # distinct line, not folded into price).
    breakfast: Mapped[decimal.Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)

    shared_inventory_group_id: Mapped[str | None] = mapped_column(
        ForeignKey("shared_inventory_groups.id"), nullable=True
    )

    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
    cancelled_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    apartment: Mapped[Apartment] = relationship(back_populates="reservations")
    guest: Mapped[Guest | None] = relationship()

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"Reservation(apartment={self.apartment_id!r}, "
            f"{self.check_in}->{self.check_out}, status={self.status})"
        )


class SharedInventoryGroup(Base):
    __tablename__ = "shared_inventory_groups"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    code: Mapped[str] = mapped_column(String, unique=True)
    channel: Mapped[Channel] = mapped_column(Enum(Channel))
    feed_url: Mapped[str | None] = mapped_column(String, nullable=True)
    active: Mapped[bool] = mapped_column(default=True)

    apartments: Mapped[list[Apartment]] = relationship(secondary=shared_inventory_apartments)


class SharedQueueItem(Base):
    __tablename__ = "shared_queue_items"
    __table_args__ = (
        UniqueConstraint(
            "shared_inventory_group_id",
            "external_event_id",
            name="uq_shared_queue_external_event",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    shared_inventory_group_id: Mapped[str] = mapped_column(
        ForeignKey("shared_inventory_groups.id")
    )
    external_event_id: Mapped[str] = mapped_column(String)

    check_in: Mapped[datetime.date] = mapped_column()
    check_out: Mapped[datetime.date] = mapped_column()
    raw_summary: Mapped[str | None] = mapped_column(String, nullable=True)

    decision: Mapped[SharedDecision | None] = mapped_column(Enum(SharedDecision), nullable=True)
    assigned_apartment_id: Mapped[str | None] = mapped_column(
        ForeignKey("apartments.id"), nullable=True
    )
    resolved_reservation_id: Mapped[str | None] = mapped_column(
        ForeignKey("reservations.id"), nullable=True
    )

    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class UnmatchedImportItem(Base):
    """A reservation signal that isn't complete/safe enough to book automatically.

    Used by importers that either can't identify an apartment (e.g. a KAMM
    room-type label shared by several units) or don't have full reservation
    details at all (e.g. Booking's "new reservation" notification email,
    which carries only a reservation number and hotel id - no guest name, no
    check-out date, no room). check_in/check_out are nullable for that reason:
    NULL means "not yet known from the source", not "unbounded". Never
    guessed at; an operator resolves it explicitly, supplying whatever the
    source couldn't (see availability.upsert_reservation_from_external via
    kamm_import.resolve_unmatched_import_item).
    """

    __tablename__ = "unmatched_import_items"
    __table_args__ = (
        UniqueConstraint(
            "channel", "external_reservation_id", name="uq_unmatched_import_external_id"
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)

    channel: Mapped[Channel] = mapped_column(Enum(Channel))
    external_reservation_id: Mapped[str] = mapped_column(String)

    check_in: Mapped[datetime.date | None] = mapped_column(nullable=True)
    check_out: Mapped[datetime.date | None] = mapped_column(nullable=True)

    guest_name: Mapped[str | None] = mapped_column(String, nullable=True)
    room_type_label: Mapped[str | None] = mapped_column(String, nullable=True)
    extranet_url: Mapped[str | None] = mapped_column(String, nullable=True)
    raw_source_text: Mapped[str | None] = mapped_column(String, nullable=True)

    price: Mapped[decimal.Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    commission: Mapped[decimal.Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    currency: Mapped[str | None] = mapped_column(String, nullable=True)

    reason: Mapped[str | None] = mapped_column(String, nullable=True)

    status: Mapped[ImportItemStatus] = mapped_column(
        Enum(ImportItemStatus), default=ImportItemStatus.PENDING
    )
    resolved_apartment_id: Mapped[str | None] = mapped_column(
        ForeignKey("apartments.id"), nullable=True
    )
    resolved_reservation_id: Mapped[str | None] = mapped_column(
        ForeignKey("reservations.id"), nullable=True
    )

    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class DirectBookingRequest(Base):
    """A guest's self-service request from the public /book page.

    Always PENDING until a human approves it - the public page collects no
    payment, so nothing here should land on the real calendar unattended
    (same "safe incomplete state over a wrong automated guess" rule the
    rest of this system already follows). Mirrors the resolve-into-a-
    Reservation shape already used twice (UnmatchedImportItem,
    SharedQueueItem) rather than inventing a new pattern.
    """

    __tablename__ = "direct_booking_requests"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    apartment_id: Mapped[str] = mapped_column(ForeignKey("apartments.id"))

    check_in: Mapped[datetime.date] = mapped_column()
    check_out: Mapped[datetime.date] = mapped_column()

    guest_name: Mapped[str] = mapped_column(String)
    guest_phone: Mapped[str | None] = mapped_column(String, nullable=True)
    guest_email: Mapped[str | None] = mapped_column(String, nullable=True)
    notes: Mapped[str | None] = mapped_column(String, nullable=True)

    status: Mapped[BookingRequestStatus] = mapped_column(
        Enum(BookingRequestStatus), default=BookingRequestStatus.PENDING
    )
    resolved_reservation_id: Mapped[str | None] = mapped_column(
        ForeignKey("reservations.id"), nullable=True
    )

    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    apartment: Mapped[Apartment] = relationship()


class AuditLogEntry(Base):
    """An immutable record of a manual override or state-changing decision.

    Never updated or deleted after creation. `actor` stores the acting
    User's display_name at the time of the action (a plain string snapshot,
    not a foreign key) - so the log still reads correctly even if a user is
    later renamed or removed; the audit trail is a historical record, not a
    live join.
    """

    __tablename__ = "audit_log_entries"

    # Autoincrementing int, not the usual UUID: gives free, clock-independent
    # insertion-order sorting for an append-only log (wall-clock timestamps
    # alone aren't reliably distinct - some platforms' clock resolution is
    # coarser than how fast two audit events can legitimately occur).
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    action: Mapped[AuditAction] = mapped_column(Enum(AuditAction))
    entity_type: Mapped[str] = mapped_column(String)
    entity_id: Mapped[str] = mapped_column(String)

    summary: Mapped[str] = mapped_column(String)
    before_state: Mapped[str | None] = mapped_column(String, nullable=True)
    after_state: Mapped[str | None] = mapped_column(String, nullable=True)

    actor: Mapped[str | None] = mapped_column(String, nullable=True)

    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class SyncRun(Base):
    """One record per individual sync attempt (one channel listing, one
    shared group, or one Gmail query) - not one row per scheduler tick.
    A single tick that syncs 10 listings produces 10 rows, so a broken feed
    on one apartment is traceable on its own instead of being buried inside
    an aggregate "batch" result. Written by both the scheduler and the
    manual "sync now" buttons, so history is consistent regardless of who
    triggered it.
    """

    __tablename__ = "sync_runs"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)

    job_type: Mapped[SyncJobType] = mapped_column(Enum(SyncJobType))
    target_label: Mapped[str | None] = mapped_column(String, nullable=True)

    status: Mapped[SyncRunStatus] = mapped_column(Enum(SyncRunStatus))
    summary: Mapped[str] = mapped_column(String)
    error_message: Mapped[str | None] = mapped_column(String, nullable=True)

    started_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))


class CleaningTask(Base):
    """Deliberately lazy: no row exists until a task is actually marked
    clean. The housekeeping list itself is computed on the fly from active
    reservations in a date window (see housekeeping.py), treating "no row"
    as PENDING - so this doesn't need retroactively backfilling one row per
    already-existing reservation the way a "create a task for every
    reservation" design would have.

    One reservation can now produce up to three separate tasks - arrival
    prep (check-in day), the post-checkout clean (check-out day), and one
    mid-stay clean for a long-enough stay (see housekeeping.py's interim-day
    formula) - each independently markable done, hence task_type joining
    reservation_id in the unique constraint instead of reservation_id alone.
    task_date is stored (not just re-derived from the reservation) so a
    completed task keeps its original due date even if the reservation's
    dates are edited afterward, and so the "recent activity" feed can query
    this table directly without recomputing the three rules.
    """

    __tablename__ = "cleaning_tasks"
    __table_args__ = (
        UniqueConstraint("reservation_id", "task_type", name="uq_cleaning_task_reservation_type"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    reservation_id: Mapped[str] = mapped_column(ForeignKey("reservations.id"))
    task_type: Mapped[CleaningTaskType] = mapped_column(Enum(CleaningTaskType))
    task_date: Mapped[datetime.date] = mapped_column()

    status: Mapped[CleaningStatus] = mapped_column(Enum(CleaningStatus), default=CleaningStatus.PENDING)
    notes: Mapped[str | None] = mapped_column(String, nullable=True)
    completed_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class User(Base):
    """A named account (currently Manager and Admin - see seed_users).

    password_hash is bcrypt, never the plaintext. There's deliberately no
    avatar column: avatar images are static frontend assets keyed by
    username (same pattern as the app's own logo), not an upload feature -
    nothing here needed a file-storage layer to ship the first version.
    """

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    username: Mapped[str] = mapped_column(String, unique=True)
    display_name: Mapped[str] = mapped_column(String)
    password_hash: Mapped[str] = mapped_column(String)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole))
    # The kill switch: checked on every request (see require_active_session
    # in api/deps.py), not just at login - a signed session cookie can't be
    # revoked once issued, so cutting access off immediately (not just
    # blocking the next login) means checking this on every single request.
    active: Mapped[bool] = mapped_column(default=True)

    # A second, separate password (never the login password) a user sets for
    # themselves and must re-enter to confirm deactivating/reactivating any
    # account - a step-up confirmation against an unattended unlocked
    # session, not an auth mechanism of its own. Nullable: nobody has one
    # until they explicitly set it (see users.py's set_action_password),
    # and a user without one is refused deactivation with a clear "set it
    # first" error rather than silently allowed through.
    action_password_hash: Mapped[str | None] = mapped_column(String, nullable=True)

    # An alternate password an admin can set on someone else's account (e.g.
    # Manager) to sign in as them without it counting as that account's own
    # use - see auth.py's login(): a login via this password still succeeds
    # normally, but is deliberately excluded from LoginEvent, so admin
    # spot-checks don't inflate the real usage numbers Login Activity is
    # for. Set via users.py's set_secondary_password, admin-only; the
    # account it belongs to is never shown this value.
    secondary_password_hash: Mapped[str | None] = mapped_column(String, nullable=True)

    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    @property
    def has_action_password(self) -> bool:
        return self.action_password_hash is not None

    @property
    def has_secondary_password(self) -> bool:
        return self.secondary_password_hash is not None


class LoginEvent(Base):
    """One row per successful login - lets an admin see how often an
    account (typically the shared Manager login) is actually being used,
    separate from AuditLogEntry (see audit.py's module docstring: that log
    is scoped to manual business decisions, and a login happening every day
    would just be machine-noise volume diluting it, the exact thing it's
    designed to avoid). Append-only, never updated - a login either
    happened or it didn't."""

    __tablename__ = "login_events"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    user: Mapped[User] = relationship()
