# GS Apartments PMS — Core

The reservation core for a new GS Apartments PMS platform, built from scratch as a real backend
(Python + FastAPI + SQLAlchemy) instead of Google Apps Script + Sheets. This repo is fully
independent of the current production platform ([gs-pms-frontend](https://gs-pms-frontend.vercel.app),
Vercel + Apps Script + Sheets) until it is validated and ready to cut over — nothing here touches
production data.

## Status

**Foundation stage.** Domain model, database, and the deterministic reservation engine are built
and tested. No UI, no API wiring beyond a health check, no importers yet.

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
  produce more than one physical reservation.
- `src/gs_pms/seed.py` — seeds the confirmed 17-apartment portfolio (11 AMM + 6 KAMM, A54 active).
- `src/gs_pms/importers/ical.py` — iCal importer for single-apartment Booking/Airbnb feeds. Parses
  VEVENTs, syncs each one through `upsert_reservation_from_external`, and reconciles cancellations
  when Booking/Airbnb just drop an event from the feed instead of marking it `STATUS:CANCELLED`.
  Removal-based cancellation is capped by a safety threshold (`max_unexplained_cancellations`,
  default 5) — if more reservations than that vanish from one sync, it's treated as a likely bad/
  partial feed fetch and reported as a warning instead of mass-cancelling real reservations.
- `src/gs_pms/importers/booking_email.py` — deterministic field extraction from Booking
  confirmation emails (reservation number, guest name, dates, room-type label). **Not yet
  validated against a real forwarded email** — patterns are a first draft to check against an
  actual sample. Missing fields are reported, never guessed.
- `src/gs_pms/importers/kamm_matching.py` — conservative apartment matcher for the 6 KAMM units.
  There is no confirmed mapping from a room-type category (One-bedroom/Love/Presidential) to a
  specific apartment number — several units share a category — so this only matches when an
  apartment code appears unambiguously in the text; everything else is left for an operator.
- `src/gs_pms/importers/kamm_import.py` — orchestrates the two above into the availability engine:
  matched emails become reservations directly, everything else becomes an `UnmatchedImportItem`
  an operator resolves explicitly via `resolve_unmatched_import_item`.
- `tests/` — pytest suite proving the rules above, including the full G2/G6 four-case matrix, the
  iCal importer's idempotency/cancellation/safety-threshold behavior, and the KAMM matcher's
  refusal to guess between apartments sharing a room-type label.

## Why these rules

See the project's non-negotiable rules: source of truth is this backend (not the legacy "Сезон 26'"
sheet), critical reservation logic must be deterministic (no AI guessing on availability/conflicts/
assignment), and the system should always prefer a safe incomplete state (`REVIEW`) over a wrong
automated guess.

## Running tests

```
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.venv\Scripts\python.exe -m pytest -v
```

## Next steps

- Validate `booking_email.py`'s parsing patterns against a real forwarded Booking confirmation
  email from this property — the current patterns are an educated first draft, not yet checked
  against actual formatting/wording.
- Actual Gmail connectivity (OAuth + fetching messages) to feed real emails into
  `process_kamm_booking_email` — needs you to grant Gmail API access; the parsing/matching logic
  itself is already built and tested independently of that.
- Shared iCal queue ingestion for `AIRBNB-G2-G6` (parse the shared feed into `SharedQueueItem` rows,
  then run `shared_inventory.evaluate_shared_assignment` — separate from the single-apartment path
  above since the apartment isn't known until assignment). Low urgency: no live Airbnb listing for
  G2/G6 exists yet.
- API layer (FastAPI routers) over the domain services.
- Audit log for manual overrides and assignment decisions.
- Frontend, once the core is trustworthy against real historical data.
