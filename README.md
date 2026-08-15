# GS Apartments PMS — Core

The reservation core for a new GS Apartments PMS platform, built from scratch as a real backend
(Python + FastAPI + SQLAlchemy) instead of Google Apps Script + Sheets. This repo is fully
independent of the current production platform ([gs-pms-frontend](https://gs-pms-frontend.vercel.app),
Vercel + Apps Script + Sheets) until it is validated and ready to cut over — nothing here touches
production data.

## Status

Domain model, database, deterministic reservation engine, iCal + KAMM + shared-inventory (G2/G6)
importers, feed configuration/manual-sync, Alembic migrations, a dashboard service, an audit log,
an authenticated FastAPI layer, and a React UI (login, Dashboard, Calendar, Reservations,
Apartments, KAMM Review, Shared Queue, Calendar Feeds, Audit Log) are built and tested end-to-end —
verified live in a browser, not just unit tests. **Real Booking/Airbnb feeds are connected** for
most AMM apartments (7065, C22, C26, G14, A2, A5, A61, A87) and the AIRBNB-G2-G6 shared listing —
29 real reservations synced in as of 2026-08-15. Still missing: Gmail connectivity, an automation
scheduler to trigger syncs on its own instead of a manual button, real user accounts (currently one
shared password), and real visual design.

**Migrations**: schema changes go through Alembic now (`migrations/`), not `create_all`. Run
`alembic revision --autogenerate -m "..."` after changing a model, then `alembic upgrade head` (or
just restart the app — `run_migrations()` in `api/deps.py` runs it automatically on startup). Hit a
real `OperationalError: no such column` from schema drift before this was wired in (adding columns
to `SharedInventoryGroup`) — exactly the failure mode this exists to prevent.

## What's here

- `src/gs_pms/domain/` — SQLAlchemy models: `Organization`, `Apartment`, `ChannelListing`, `Guest`,
  `Reservation`, `SharedInventoryGroup`, `SharedQueueItem`.
- `src/gs_pms/availability.py` — the deterministic availability/conflict engine. Reservation
  intervals are half-open `[check_in, check_out)`: the check-out date is never an occupied night.
  Also handles idempotent external sync (`upsert_reservation_from_external`) so repeat iCal/Gmail
  imports never create duplicate reservations, and cancellation as an explicit state transition
  (never a delete).
- `src/gs_pms/shared_inventory.py` — the shared-inventory (e.g. Airbnb `AIRBNB-G2-G6`) assignment
  engine: exactly one physical apartment free → auto-assign; zero free → `CONFLICT`, no reservation
  created; two or more free → `REVIEW`, operator must choose explicitly. A shared event can never
  produce more than one physical reservation. `resolve_shared_queue_item` always re-validates
  availability live at commit time and never silently auto-books even an unambiguous `AUTO_ASSIGN` -
  it still requires an explicit, logged operator action, same as the reference `gs-pms-frontend` UI.
- `src/gs_pms/importers/shared_ical.py` — turns a shared feed's events into `SharedQueueItem` rows
  with a fresh decision snapshot (an event alone never identifies a physical apartment - that's what
  the assignment engine is for). Reuses `ical.py`'s VEVENT parsing. Never touches an item once it's
  resolved, even if the feed later shows different dates for the same event. Reconciles removals the
  same way as the single-apartment importer: an unresolved item that vanishes is just dropped from
  the queue (it never became a reservation); a resolved item that vanishes cancels its reservation,
  capped by the same safety threshold so a bad fetch can't mass-cancel.
- `src/gs_pms/seed.py` — seeds the confirmed 17-apartment portfolio (11 AMM + 6 KAMM, A54 active).
- `src/gs_pms/importers/ical.py` — iCal importer for single-apartment Booking/Airbnb feeds. Parses
  VEVENTs, syncs each one through `upsert_reservation_from_external`, and reconciles cancellations
  when Booking/Airbnb just drop an event from the feed instead of marking it `STATUS:CANCELLED`.
  Removal-based cancellation is capped by a safety threshold (`max_unexplained_cancellations`,
  default 5) — if more reservations than that vanish from one sync, it's treated as a likely bad/
  partial feed fetch and reported as a warning instead of mass-cancelling real reservations.
- `src/gs_pms/importers/booking_notification.py` — parses Booking.com's actual "new reservation"
  email, confirmed against a real sample: it carries **only** a reservation number and a hotel id
  (embedded in the extranet link) — no guest name, no check-out date, no room. There is no richer
  follow-up email. `hotel_id=13885890` in the link independently confirms it's a KAMM property
  notification.
- `src/gs_pms/importers/kamm_import.py` — since email alone can never carry enough to book
  automatically, this just records that a reservation exists (`UnmatchedImportItem`, with
  `check_in`/`check_out` nullable — NULL means genuinely unknown from the source, not unbounded)
  and surfaces the extranet link. An operator opens it, reads the real details, and completes the
  reservation via `resolve_unmatched_import_item`, which requires the missing dates explicitly.
- `src/gs_pms/importers/kamm_matching.py` — conservative apartment matcher for the 6 KAMM units,
  for whatever text an operator *does* have (e.g. pasted from the extranet) when resolving a queued
  item. There is no confirmed mapping from a room-type category (One-bedroom/Love/Presidential) to
  a specific apartment number — several units share a category — so this only matches when an
  apartment code appears unambiguously in the text. Not wired into the automated email pipeline,
  since the notification email itself never contains a room-type label to match against.
- `src/gs_pms/dashboard.py` — arrivals/departures/in-house/upcoming-arrivals/pending-KAMM-review,
  computed from the same `[check_in, check_out)` rule as everything else (a checkout-day reservation
  is not "in house").
- `src/gs_pms/audit.py` — append-only audit trail for manual/operator-initiated decisions
  (`AuditLogEntry`, deliberately scoped to human actions taken through the API — creating/cancelling
  a reservation, resolving a KAMM or shared-inventory queue item — not routine automated sync, which
  would flood the log with machine noise). `actor` is a placeholder until real user accounts exist.
  Ordered by an autoincrementing id, not `created_at` — two entries created within the same
  low-resolution clock tick (a real issue hit during testing on Windows) would otherwise sort
  arbitrarily.
- `src/gs_pms/api/auth.py` — single shared-password session auth (HMAC-signed cookie), mirroring
  `gs-pms-frontend`'s existing scheme for consistency across both projects. Not a real user/role
  system yet, but every route except `/health` and `/auth/*` requires a valid session.
- `src/gs_pms/api/routers/channel_listings.py`, `shared_groups.py` — CRUD for feed configuration
  (`ChannelListing.feed_url`/`active` per apartment, and the same on `SharedInventoryGroup`) plus a
  `/sync` action per listing/group that fetches the feed right now and runs it through the existing
  importer. This is the actual prerequisite for any of the above having real data to work with —
  previously the only way to set a feed URL or trigger a sync was a throwaway Python script.
- `src/gs_pms/api/` — FastAPI layer over the domain services: `/apartments`, `/reservations`
  (list/create/cancel, 409 on conflict, `from_date`/`to_date` range filtering for the calendar view),
  `/kamm/unmatched` (list/resolve), `/shared-queue` (list with a live-recomputed decision/apartment
  options, resolve), `/channel-listings`, `/shared-groups` (both with `/sync`), `/dashboard/summary`,
  `/audit`, `/auth/login`, `/auth/logout`, `/auth/session`. Seeds the portfolio on first run if the
  database is empty. CORS is scoped to the local Vite dev server with credentials enabled.
- `web/` — a React + Vite + TypeScript UI, gated behind a login screen: **Dashboard** (today's
  arrivals/departures/in-house, upcoming arrivals, KAMM review count), **Calendar** (month grid,
  apartments as columns/dates as rows like a real property calendar, click a block for reservation
  details), **Reservations** (create/list/cancel, with the conflict error surfaced from the API),
  **Apartments** (grouped by organization), **KAMM Review** and **Shared Queue** (the operator
  workflows for `UnmatchedImportItem`s and `SharedQueueItem`s — pick an apartment, explicitly assign),
  **Calendar Feeds** (add/edit feed URLs, activate/deactivate, "Sync now" with the result shown
  inline — including real fetch failures, verified live against an unreachable URL), and **Audit
  Log** (every recorded manual action, newest first). Functional, not yet fully polished visually —
  see [gs-pms-frontend](https://gs-pms-frontend.vercel.app) for the level of design this should
  eventually reach across every page.
- `tests/` — pytest suite proving the rules above, including the full G2/G6 four-case matrix, the
  iCal importer's idempotency/cancellation/safety-threshold behavior, the shared-feed importer's
  never-touch-a-resolved-item and removal-reconciliation behavior, the KAMM pipeline against the
  real notification email format, the API layer end-to-end (`test_api.py`, `test_shared_queue_api.py`,
  `test_feeds_api.py` — feed fetch mocked so tests stay offline), the auth gate (`test_auth.py` —
  wrong password rejected, protected routes 401 without a session, logout actually revokes access),
  and the audit log (`test_audit.py`, `test_audit_api.py` — entries created on create/cancel/resolve,
  ordering, append-only).

## Why these rules

See the project's non-negotiable rules: source of truth is this backend (not the legacy "Сезон 26'"
sheet), critical reservation logic must be deterministic (no AI guessing on availability/conflicts/
assignment), and the system should always prefer a safe incomplete state (`REVIEW`) over a wrong
automated guess.

## Running it

Backend needs a `.env` file (copy `.env.example`, fill in `APP_PASSWORD` and a random
`SESSION_SECRET`):
```
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\python.exe -m pytest -v
.venv\Scripts\python.exe -m uvicorn gs_pms.app:app --reload --reload-dir src --port 8000
```

Frontend (needs the backend running on :8000):
```
cd web
npm install
npm run dev
```

## Next steps

- Actual Gmail connectivity (OAuth + fetching messages) to feed real emails into
  `process_kamm_booking_notification` — needs you to grant Gmail API access; the parsing/queueing/
  API/UI for resolving what it finds is already built and tested independently of that.
- Two things the first real sync surfaced, waiting on you: a real G2/G6 shared event sitting in
  `REVIEW` (needs a manual pick), and 5 Airbnb events across C22/G14/A87 skipped as conflicting with
  an existing Booking reservation on the same apartment (likely the same real stay showing on both
  channels — needs a human look, not a guess).
- A54's feed URLs weren't provided yet, if it should have one.
- An automation scheduler to trigger `/sync` periodically instead of the manual button — everything
  it would call is already built and tested.
- Real user accounts/roles — currently one shared password for everyone, so the audit log's `actor`
  field is always empty. Real accounts would let it actually say who did what.
- Real visual design on the pages that haven't had a full pass yet (Login, Audit Log, Shared Queue,
  Calendar Feeds).
