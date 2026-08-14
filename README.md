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
- `tests/` — pytest suite proving the rules above, including the full G2/G6 four-case matrix.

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

- Sync/import layer: iCal + Booking Gmail importers writing through `upsert_reservation_from_external`.
- KAMM apartment matching (shared Booking property `13885890`, no per-unit iCal — needs Gmail-based
  matching, conservative fallback to `UNMATCHED/REVIEW`).
- API layer (FastAPI routers) over the domain services.
- Audit log for manual overrides and assignment decisions.
- Frontend, once the core is trustworthy against real historical data.
