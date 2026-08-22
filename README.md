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
29 real reservations synced in as of 2026-08-15.

**Gmail is now connected** (read-only, scoped to two fixed queries — see `gmail_client.py`), feeding
two pipelines: KAMM's bare Booking notification emails, and Airbnb's rich confirmation emails, which
are used to *enrich* whatever reservation already exists for those exact dates (Booking is the
primary source of occupancy) rather than book anything independently. Verified live against 12 real
Airbnb confirmation emails on 2026-08-15. **Real per-account auth** is also in (Manager/Admin, each
with their own bcrypt-hashed password, audit log now records who actually did what). Visual design
has had a full pass (sidebar layout, dark mode, icons, real brand assets, a mascot on the loading
screen/empty states/login/Gmail-sync banners).

**An in-process automation scheduler is now running** (`scheduler.py`, APScheduler,
`SYNC_INTERVAL_MINUTES = 15`, wired into the FastAPI lifespan): every active channel listing, every
active shared group, and both Gmail queries sync on their own, on the same functions the manual
"sync now" buttons already call — not a parallel code path. Every individual attempt (one apartment,
one group, one Gmail query) writes its own `SyncRun` row, so one broken feed shows up on its own
instead of being buried in a batch result; see it on the new **Sync Runs** page. Verified live against
the real portfolio on 2026-08-16 — 17/17 succeeded on first run, then the interval kept ticking on its
own (68 total runs after ~1 hour, unattended).

**Login also triggers a sync** (`run_all_syncs_if_stale`, backgrounded so it never slows down the
login response itself) if the most recent `SyncRun` is more than 5 minutes old. This is deliberately a
bootstrapping measure for hosting before an always-on server is in place: a host that sleeps when idle
(the free tiers) stops the interval scheduler along with the rest of the process, so without this,
data would only refresh when someone clicks "sync now." Every login becomes a catch-up point instead.
Safe to leave wired in permanently even after moving to an always-on host - the staleness check makes
it a no-op once the interval scheduler is reliably ticking on its own. **Important test-suite finding
from building this**: `TestClient(app)` runs the same lifespan as the real app, so an early version of
the interval scheduler (with an eager immediate first run) was starting a real background thread that
called this machine's actual working Gmail credential on every test file that constructs a client -
fixed by refusing to start the scheduler at all when `pytest` is loaded, and dropping the eager first
run in favor of the login trigger, which is fully mocked in every test.

**Local SQLite data migrated to the real Neon database** (2026-08-16): a one-off script (run once,
not part of the app) copied the real operational data that had accumulated in local dev over to
production - 14 channel listings, 35 reservations, 4 guests, 31 KAMM-review items, 5 audit entries.
Excluded by ID (confirmed with the user first): one obviously-test guest and three DIRECT reservations
from early manual API testing, none of them real bookings. `Organizations`/`Apartments`/`Users` were
left alone (already correct on the target from its own seed - matched by code/name/username to remap
foreign keys, never touched directly). `SyncRun` history was deliberately not migrated - pure
operational noise, no business value in it. The target database wasn't actually empty by the time
this ran - earlier login-triggered syncs (see above) had already pulled 26 real KAMM/Airbnb items
independently from the same live inbox, so the script diffed by `(channel, external_reservation_id)`
first: skipped anything already present, inserted what was missing, and updated three items from
PENDING to RESOLVED in place (the target's own sync had no way to know those had already been
resolved locally - resolution is a manual action, not something a re-sync reproduces). Verified
against a disposable local Postgres replica of the target's actual state before running for real.

**Postgres-ready** (2026-08-16): the app defaults to a local SQLite file if `GS_PMS_DATABASE_URL` is
unset (dev convenience), but runs on Postgres via the same code, no branching - `db.py` only special-
cases SQLite's `check_same_thread` connect arg. Uses `psycopg` (v3, not `psycopg2`) - a Postgres URL
needs the `postgresql+psycopg://` driver prefix. Verified for real: every migration applied cleanly
against a from-scratch Postgres 16 instance (Docker, local), then a full smoke pass through the actual
app (login, list apartments, create/list/cancel a reservation with a decimal price, audit log entry) -
not just schema DDL. This matters because most hosting free tiers have an ephemeral filesystem, so
SQLite's on-disk file wouldn't survive a redeploy/restart.

**Deployed for real** (2026-08-16): backend on Render (Frankfurt, free tier), database on Neon
(Frankfurt), frontend on Vercel - all connected and verified end-to-end (real login, real seeded
portfolio, real cross-origin request from the actual Vercel domain to the actual Render domain).
Hitting this milestone surfaced a real bug worth documenting: the session cookie was `SameSite=Lax`,
which works fine locally (`localhost:5173` and `localhost:8000` count as the same *site* despite being
different ports/origins) but silently breaks once frontend and backend are on genuinely different
domains - `SameSite=Lax` cookies are excluded from cross-site fetch/XHR by browsers (they're meant for
top-level navigation, not API calls), so login would return a real success body while the cookie never
actually got stored. Fixed with `GS_PMS_SECURE_COOKIES=1` (set only on the real deployment) switching
to `SameSite=None; Secure` - gated behind an env var rather than always-on because `Secure` cookies
also don't survive Starlette's `TestClient`, which talks over plain `http://testserver`, not real TLS
(broke 39 tests before this was made conditional). See `test_login_cookie_is_cross_site_when_secure_cookies_enabled`
in `test_auth.py`.

**Migrations**: schema changes go through Alembic now (`migrations/`), not `create_all`. Run
`alembic revision --autogenerate -m "..."` after changing a model, then `alembic upgrade head` (or
just restart the app — `run_migrations()` in `api/deps.py` runs it automatically on startup). Hit a
real `OperationalError: no such column` from schema drift before this was wired in (adding columns
to `SharedInventoryGroup`) — exactly the failure mode this exists to prevent.

**Calendar export - two-way sync without a paid channel manager** (2026-08-18): `ical_export.py`
builds the reverse of what `importers/ical.py` consumes - a real `.ics` feed per `ChannelListing`
(`GET /channel-listings/{id}/calendar.ics`) that Booking.com/Airbnb can subscribe to via their own
native "import calendar" feature, so a DIRECT reservation (or a booking from the *other* channel)
blocks those dates externally too - closing the one-way gap that existed before, for free. Excludes a
listing's own channel from its own feed (no point telling Booking.com about a booking it already
knows about). Deliberately unauthenticated - Booking/Airbnb's servers fetch this directly and can't
carry a session cookie - gated instead by an HMAC token (same signing technique `api/auth.py` already
uses for session cookies) derived from the listing's id and `SESSION_SECRET`, so there's no new
column or secret to store/backfill/rotate separately. Copy the link from the Calendar Feeds page.

**Public direct-booking page** (2026-08-18): a guest-facing `/book` route - no login, no account -
where a visitor picks dates, sees which apartments are actually free (reuses the same conflict-check
`create_reservation` already uses), and submits a request with their contact details. Deliberately
**never books instantly**: the page collects no payment, so a submission creates a `DirectBookingRequest`
row that always starts `PENDING` - the same "prefer a safe incomplete state over a wrong automated
guess" rule the rest of this system already follows, and it means a stranger can never write directly
onto the real calendar. An operator approves or declines it from the new **Booking Requests** page
(Manager or Admin - the same operational-page split as KAMM Review); approving runs the exact same
`create_reservation` path a manual DIRECT booking already uses, so it inherits every existing
conflict/audit guarantee, and re-checks availability at approval time in case someone else's booking
landed on those dates in the meantime. `Apartment` gained optional `description`/`nightly_price`/
`currency` fields (editable from the Apartments page) to show real content on the listing cards.
Photos are deliberately **not** an upload feature - same lesson as `gmail_token.json` this session:
Render's disk is ephemeral, so an uploaded file wouldn't survive a redeploy. Instead they're bundled
static assets keyed by apartment code (`web/src/apartmentPhotos.ts`, same pattern as the avatar
images) - empty for now, showing a placeholder, until real photos are provided.

**Owners page - the digitized version of the old spreadsheet register** (2026-08-18): a new `Owner`
entity (an apartment can have one; G2/G6 each have their own section rather than sharing one, even
though they share one Airbnb owner name and one shared-inventory group), and a `GET /owner-ledger`
that computes - live, from existing `Reservation` data, nothing stored in a separate table - one row
per active booking: nights, price, commission, a manually-entered `breakfast` charge (same pattern as
the existing `paid`/`amount_paid` flag, never comes from an OTA feed), neto (`price - commission - breakfast`),
and the fixed 60/40 owner/manager split of neto. The **Owners** page (Manager or Admin) is grouped by
apartment, not owner - matching the spreadsheet habit of one section per apartment - with every apartment
in the portfolio getting a collapsible section (a summary line showing owner name, booking count, and
the summed 60% owner-share total; expand for the full reservation table with an editable breakfast cell),
even ones with zero bookings in range, so an apartment is never missing from the register. Owner-less
apartments show "Unassigned" rather than being hidden. Owner assignment happens from the Apartments page
(free-text name, resolved to an `Owner` row by exact-match-or-create, same pattern as guest names).

**Reservations page redesigned as the full spreadsheet-style register** (2026-08-19): the `/reservations`
table now mirrors the old register's column order - firma (organization), guest, platform (channel badge,
or the `negotiated_by` name for DIRECT bookings), a static "Accommodation (100%)" service label (there's
only ever one service type right now), apartment, nights, a computed price-per-night (whole price /
nights), the whole price, commission, an editable breakfast cell, the apartment's owner, the fixed 60%
owner rate, and the computed owner-sum/firma-sum (same `price - commission - breakfast` split as the
Owners ledger, computed client-side per row from data the page already has - not a new endpoint).
Check-in/check-out columns were dropped from the register (nights already conveys length of stay; exact
dates live on the Calendar page). Guest name, payment, and breakfast stay inline-editable in place,
matching the existing cell-edit pattern. This also surfaced the breakfast-inclusive split formula change
above: previously the owner ledger's neto ignored breakfast entirely, which was a real gap now fixed
everywhere.

**Booking/Airbnb reservations now start paid automatically** (2026-08-19): those platforms collect
payment themselves, so a confirmed reservation on either channel means the money already moved - only
DIRECT (cash/bank transfer arranged by staff) still needs the manual paid/amount_paid flow, since there's
no platform in the middle guaranteeing it. `create_reservation()` in `availability.py` now sets
`paid = channel != DIRECT` at creation time; the `paid` flag stays manually editable afterward for the
rare exception. Existing production data was backfilled once (28 already-active Booking/Airbnb
reservations that predated this change, updated via the live API so each got a normal audit log entry)
to match the new default - not a migration, a one-time correction.

**Reservations register polish - sticky header, bolded payouts, cancelled tint, compact rows**
(2026-08-19): the register is a 20-column, 40+ row table, so `.register-scroll` gives it its own
bounded scroll box (`max-height: 70vh`) with a sticky header row - `border-collapse: separate` is
required here since sticky positioning on table cells doesn't work reliably under `collapse`. (Sticky
left columns for Firma/Guest were tried too and shipped briefly, but made the table unusable in
practice per direct feedback - removed same-day.) Owner sum/Firma sum get bold text and a light tint
(`.register-money-cell`) since they're the actual payout the register exists to compute. Cancelled/muted
rows now get a background tint, not just dimmed text - a small change to the global `tr.muted td` rule
already shared by SyncRuns, Users, Oversight, and Housekeeping, so all five tables benefit consistently.
`.register-compact` tightens padding for this table only.

**Dashboard polish - the two unused lists, categorical stat-card colors** (2026-08-19): the summary
endpoint already returned `departures_today` and `in_house`, but the Dashboard only showed their counts,
never who they were - `ReservationMiniList` now renders both (In house shows `check_out`, not `check_in`,
via a new `dateField` prop, since knowing when someone's leaving is the useful date once they're already
checked in). Arrivals/Departures/In-house stat cards get distinct accent colors
(`--stat-arrivals`/`--stat-departures`/`--stat-inhouse`) drawn from slots 4/6/7 of the same validated
8-hue categorical palette already used for channel identity (slots 1-3: Booking/Airbnb/Direct) - picked
specifically so they never collide with either the channel colors or the reserved status palette
(KAMM-pending's existing warning treatment is untouched). Active reservations stays neutral since it's
an aggregate, not an actionable category.

**Calendar polish - today marker, Today button, redesigned reservation modal** (2026-08-19): the monthly
grid had no way to spot "now" at a glance (only weekends were shaded) and no quick way back to the
current month once you'd navigated away - today's row now gets an accent border + tint (taking priority
over the weekend shade when both apply), and a "Today" button sits next to the prev/next arrows. The
reservation-detail modal (click any booking) was a flat label/value list; restructured with the apartment
code as an eyebrow, guest name as the heading, the channel badge pulled out next to it, check-in/check-out
collapsed into one "Stay" line with computed nights, and status shown as the same `pill`/`pill-active`
component used elsewhere instead of plain text.

**Public, token-gated Housekeeping view for cleaning staff, in Bulgarian** (2026-08-19): cleaners have no
accounts and, being older non-technical staff, shouldn't need a login screen - `/housekeeping-cleaner`
is a standalone phone-first page (big cards, big tap targets, no sidebar chrome) gated by a `token` query
param instead of a session, verified with the same HMAC-against-`SESSION_SECRET` technique as the
calendar export feed (`ical_export.py`) - one token for the whole list, not per-resource, since there's
only ever one cleaner view. The housekeeping business logic (list/mark-clean/mark-pending, previously
inline in the router) moved to `housekeeping.py` so both the authenticated Manager/Admin router and the
new public `housekeeping_cleaner.py` router share one implementation instead of two copies that could
drift. The internal Housekeeping page gained a "Copy link" button (`GET /housekeeping/cleaner-link`,
protected) that fetches the current token and builds the full URL for pasting into a message. Scoped to
just this one page - the Bulgarian translation is a good-faith pass (not a fluent speaker's), worth a
native check before it's the only thing cleaning staff ever see; the rest of the app (Manager/Admin)
stays English by design, not a step toward broader i18n.

**Housekeeping rebuilt around three per-day task types, with a day-navigable cleaner view** (2026-08-21):
the cleaner and Manager/Admin pages moved from "one row per checkout" to a real scheduling model - a
reservation can now produce up to three independent `CleaningTask` rows, each markable done on its own:
`ARRIVAL` (check-in day - prep/restock before the new guest), `DEPARTURE` (check-out day - the turnover
clean), and `INTERIM` (one mid-stay clean for a long-enough stay, computed by `housekeeping.interim_task_date`
as `check_in + nights // 2` - never for a stay of 3 nights or fewer; this formula was picked specifically
because it lands on day 3 for both a 4-night and a 5-night stay, matching the confirmed examples exactly).
`CleaningTask` gained `task_type` and `task_date` columns and its unique constraint moved from
`reservation_id` alone to `(reservation_id, task_type)`, so a same-day turnover (checkout + new arrival)
shows as two separate, independently-completable tasks instead of colliding on one row - existing rows
were backfilled as `DEPARTURE` tasks on migration (they all predated this feature). `Reservation` gained
optional `check_in_time`/`check_out_time` fields - not from any booking platform, only ever known once a
guest actually tells you (a real PATCH on `/reservations/{id}`, so it shows up wherever that reservation
does), shown on a task as "before" (arrival) or "after" (departure) so the cleaner knows when it's
actually safe to go in. The public cleaner page (`/housekeeping-cleaner`) now shows one day at a time
with prev/next-day navigation and a "Днес" (Today) jump-back, instead of a flat two-week list, all in
Bulgarian: **Настаняване + Зареждане** (arrival), **ЧО (Чек-аут)** (departure), **Междинно почистване**
(interim). The internal Housekeeping page shows the same tasks with an inline-editable hour, plus a
"Recent activity" section (`GET /housekeeping/activity`) reading completed tasks straight off the table,
most recent first - the "how and when and what" visibility into what the cleaner's actually done.

**Internal Housekeeping page rebuilt to match the cleaner page's day-agenda layout** (2026-08-21):
replaced the flat table with the same `.cleaner-card`/`.cleaner-day-nav` components the public page
already used (same CSS, reused as-is - Manager/Admin gets the sidebar/nav chrome around it, cleaners
don't) - prev/next-day navigation with a Today jump-back, one card per task instead of one row, with the
hour inline-editable right on the card. `getHousekeeping()` now takes an optional single date instead of
always pulling the full two-week window. Follow-up same day: the day-nav bar, stat tiles, and task cards
all shared the same flat surface color and didn't read as distinct components - the day-nav got a
brand-tinted background, stat numbers picked up the brand color, and each task card now gets a colored
left stripe by type, reusing the Dashboard's `--stat-arrivals`/`--stat-departures`/`--stat-inhouse`
tokens (INTERIM maps to the "in house" green, since a mid-stay clean means the guest is currently
staying - the same state that color already represents). Shared CSS, so both the internal and public
cleaner pages picked it up together.

**Owner portal - real logins for apartment owners, in Bulgarian, scoped to just their own data**
(2026-08-22): `Owner` gained `username`/`password_hash`/`active` fields (a real bcrypt-hashed login, not
a token link) and its own completely separate auth system - `owner_auth.py` deliberately re-implements
the session/cookie logic from scratch (own cookie name `gs_pms_owner_session`, own HMAC signing) rather
than sharing anything with the staff `User`/`UserRole`/`api/auth.py` system, so an owner session can
never be mistaken for staff access or vice versa, structurally, not just by convention. There's no
self-registration or email-invite flow (Gmail access stays read-only by design) - Admin creates/resets
an owner's login manually from a new "Owner portal logins" section on the Owners page, then tells them
the credentials directly.

`build_owner_ledger` (owners.py) gained an `owner_id` filter, so the new protected `GET /owner/ledger`
endpoint can reuse the exact same computation, just scoped to one owner's apartments - the same data an
Admin sees, minus every other owner's. The owner-facing pages (`/owner-login`, `/owner`) are standalone
(no sidebar, reusing the `.cleaner-page` shell) and entirely in Bulgarian, grouped by apartment then by
month to match the owner's own real spreadsheet format (guest, nights, price, commission, neto,
breakfast, 60/40 split, and a "Банка" column that's just the 60% figure again, matching their existing
habit) - no reconciliation/difference tracking and no expenses, both deliberately out of scope for now.

**Delete unused owner accounts** (2026-08-22): triggered by a real production data bug - a homoglyph
duplicate (Latin "A" vs Cyrillic "А" in an owner name) had split one real owner into two `Owner` rows,
and after merging the apartments back onto the correct row, the old one was left orphaned with zero
apartments. `OwnerAccountOut` gained `apartment_count`, and `DELETE /owner-accounts/{owner_id}` refuses
with 409 if that count is still above zero - deleting an in-use owner would silently orphan real ledger
data, so this is only ever for genuine leftover duplicates. The Owners page shows a Delete button next to
an account only when its apartment count is zero.

## What's here

- `src/gs_pms/domain/` — SQLAlchemy models: `Organization`, `Apartment`, `ChannelListing`, `Guest`,
  `Reservation`, `SharedInventoryGroup`, `SharedQueueItem`, `User`, `AuditLogEntry`, `SyncRun`.
- `src/gs_pms/scheduler.py` — the automation scheduler: `run_all_syncs()` loops over active channel
  listings/shared groups and both Gmail queries, isolating each attempt in its own try/except so a
  broken feed can't take the rest of the batch down or kill the scheduler thread silently, and logs
  one `SyncRun` per attempt via `api/routers/sync_runs.py`. `run_all_syncs_if_stale()` is the
  login-triggered fallback for hosting before an always-on server is in place (see Status). Refuses to
  start the real interval scheduler at all when `pytest` is loaded - see Status for why that guard
  exists.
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
  partial feed fetch and reported as a warning instead of mass-cancelling real reservations. An
  Airbnb event conflicting with an already-active reservation from a *different* channel on the same
  apartment (Booking, in practice) is reported as `confirmed_cross_channel`, not a warning — several
  apartments have Booking and Airbnb synced together, so the same stay showing on both is expected,
  not a real conflict. The reverse (Booking colliding with something else) still gets flagged, since
  Booking is the primary source and a genuine double-booking there shouldn't be swallowed silently.
- `src/gs_pms/gmail_client.py` — read-only Gmail access (`gmail.readonly` scope only — this
  integration can never send/delete/label/modify anything), gated to two fixed, named search
  queries (`KAMM_BOOKING_QUERY`, `AIRBNB_CONFIRMATION_QUERY`) confirmed against real emails — never
  an open-ended inbox search. `fetch_messages` returns each message's subject, plain-text body, and
  `internalDate` (Gmail's server-assigned receive time, not the spoofable `Date` header). First-run
  OAuth consent is a human-in-the-browser step (`scripts/gmail_authorize.py`), never something this
  code completes on its own.
- `src/gs_pms/importers/airbnb_email.py` — parses Airbnb's "Reservation confirmed" email (confirmed
  against real samples): confirmation code, guest name (read from the subject line, which reliably
  has the full name — the body only gives a first name), check-in/check-out, total price, and host
  commission. Dates are usually bare ("Sat, Aug 15") and need `received_at` for year inference (a
  confirmation email is always sent before the stay), but for stays far enough out Airbnb includes an
  explicit year ("Wed, Apr 28, 2027") — a real formatting variant caught by testing against 12 live
  emails, not assumed upfront.
- `src/gs_pms/guests.py` — `get_or_create_guest`, matching by exact name only. Deliberately no fuzzy
  matching: a duplicate `Guest` row for the same person is cheap; silently merging two different
  people because their names are similar is not.
- `src/gs_pms/importers/airbnb_email_import.py` — the "Booking primary, Airbnb enriches" design
  decision as code. Matches a parsed confirmation to an existing active reservation by **exact
  check-in/check-out dates only** (never listing-title text, which is fragile) across any apartment
  or channel. Exactly one match → enriches it (guest, price, commission, currency, a note with the
  confirmation code) without ever touching its `channel`/`external_reservation_id` — enrichment, not
  a channel switch. Zero or multiple matches → queued into the same `UnmatchedImportItem` review
  queue KAMM already uses, since it's channel-agnostic. `resolve_unmatched_import_item` carries the
  queued price/commission/currency/guest name through into the reservation it creates on resolve.
- `src/gs_pms/api/routers/gmail_sync.py` — manual "sync now" endpoints for both Gmail pipelines
  (`POST /gmail/sync-kamm-notifications`, `POST /gmail/sync-airbnb-confirmations`), mirroring the
  existing channel-listings/shared-groups sync-now pattern. Wired into the **KAMM Review** page,
  which now also shows and resolves Airbnb-sourced queue items (guest name, price, commission), not
  just KAMM's.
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
  would flood the log with machine noise). `actor` records the acting user's `display_name` at the
  time (a plain string snapshot, not a foreign key, so the log stays correct even if an account is
  later renamed). Ordered by an autoincrementing id, not `created_at` — two entries created within
  the same low-resolution clock tick (a real issue hit during testing on Windows) would otherwise
  sort arbitrarily.
- `src/gs_pms/api/auth.py` — per-account session auth (HMAC-signed cookie, bcrypt-hashed passwords).
  Two named accounts today, **Manager** and **Admin** (`seed_users`, from `MANAGER_PASSWORD`/
  `ADMIN_PASSWORD` in `.env` — real, independent passwords, not one shared login). The session
  cookie carries the user id; `require_auth` (used for router-level protection) stays DB-free,
  verifying only the signature/expiry, while `get_current_user` (used by the handful of endpoints
  that write audit entries) resolves the actual `User` row. Every route except `/health` and
  `/auth/*` requires a valid session. Avatars are static frontend assets keyed by username in
  `web/src/Avatar.tsx` (same pattern as the app logo, real photos for both accounts) with an
  initials fallback for any account without one — no upload feature, by design, until there's an
  actual reason for one.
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
  details), **Reservations** (create/list/cancel, with the conflict error surfaced from the API; a
  Paid/Unpaid pill per reservation, inline-editable to mark paid with an amount received — a plain
  flag, not a payments ledger, since that's the actual need right now),
  **Guests** (every guest on record, matched by exact name from reservations and Airbnb confirmation
  emails; phone/email aren't collected automatically, so they're inline-editable here once known — the
  same pattern as guest-name editing on Reservations, and a reservation count per guest),
  **Apartments** (grouped by organization), **Housekeeping** (checkouts from the last few days
  through the next two weeks, mark clean/undo — computed live against active reservations rather than
  a task pre-created per reservation, so the 38 reservations that already existed before this feature
  didn't need retroactively backfilling with tasks for stays already long since actually cleaned),
  **KAMM Review** and **Shared Queue** (the operator
  workflows for `UnmatchedImportItem`s and `SharedQueueItem`s — pick an apartment, explicitly assign),
  **Calendar Feeds** (channel listings grouped by apartment, click to expand; add/edit feed URLs,
  activate/deactivate, "Sync now" with the result shown inline — including real fetch failures,
  verified live against an unreachable URL), **Sync Runs** (one row per automated/manual sync attempt,
  newest first, failures with their error message inline), and **Audit Log** (every recorded manual
  action, newest first, with who did it). Has had a full visual design pass: sidebar layout, light/dark
  theme with its own validated palette per mode, Inter/Space Grotesk type, lucide icons throughout,
  toasts and skeleton loaders, real brand assets (logo, login backdrop), and a pixel-art mascot
  (floating loading screen, empty states, Gmail-sync banners, a welcome speech bubble on login).
- `tests/` — pytest suite proving the rules above, including the full G2/G6 four-case matrix, the
  iCal importer's idempotency/cancellation/safety-threshold/cross-channel-confirmation behavior, the
  shared-feed importer's never-touch-a-resolved-item and removal-reconciliation behavior, the KAMM
  pipeline against the real notification email format, the Airbnb email parser and matching/
  enrichment pipeline against a real confirmation email (`test_airbnb_email_parser.py`,
  `test_airbnb_email_import.py` — including the real explicit-year date format), the API layer
  end-to-end (`test_api.py`, `test_shared_queue_api.py`, `test_feeds_api.py`, `test_gmail_sync_api.py`
  — feed/Gmail calls mocked so tests stay offline and never touch real inboxes), the auth gate
  (`test_auth.py` — wrong password rejected, each account's password only works for its own account,
  protected routes 401 without a session, logout actually revokes access), and the audit log
  (`test_audit.py`, `test_audit_api.py` — entries created and correctly attributed to the logged-in
  account on
  create/cancel/resolve, ordering, append-only), and the scheduler (`test_scheduler.py` — one
  `SyncRun` logged per attempt with the right status/summary, a failing listing/group doesn't block
  the others in the same batch or the Gmail syncs that run after it, inactive/URL-less listings are
  skipped, Gmail-unauthorized is caught and logged rather than raised).

## Why these rules

See the project's non-negotiable rules: source of truth is this backend (not the legacy "Сезон 26'"
sheet), critical reservation logic must be deterministic (no AI guessing on availability/conflicts/
assignment), and the system should always prefer a safe incomplete state (`REVIEW`) over a wrong
automated guess.

## Running it

Backend needs a `.env` file (copy `.env.example`, fill in `MANAGER_PASSWORD`, `ADMIN_PASSWORD`, and a
random `SESSION_SECRET`). Leave `GS_PMS_DATABASE_URL` unset for local dev (SQLite), **or point it at a
Neon dev branch** (Neon console -> Branches -> Create branch, parent "production", full data copy,
auto-delete off) if you want to work against real-shaped data locally - never the actual production
connection string (see `.env.example` for why: this exact mistake took the live site down once).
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

- A real G2/G6 shared event sitting in `REVIEW` from the first sync, waiting on a manual pick.
- A54 has no Booking/Airbnb feed configured by design — it currently operates on direct reservations
  only, not a data gap to fix.
- The KAMM Review queue has real items waiting on operator resolution (28 as of 2026-08-16 — the
  scheduler's first run against the real inbox surfaced 19 KAMM Booking + 4 Airbnb items in a single
  pass, on top of what was already there).
- **Real roles/permissions now exist** (2026-08-16): `require_role()` in `api/deps.py`, layered on top
  of `require_auth` rather than replacing it. Admin keeps the technical/system-config surface (Feeds,
  Sync Runs, Audit Log); Manager gets the day-to-day operational pages (Dashboard, Calendar,
  Reservations, Apartments, KAMM Review, Shared Queue) — including the Gmail "sync now" buttons on
  KAMM Review, since triggering a sync is an operational action, not system config. Enforced on both
  ends: the backend 403s (`test_roles.py`), and the frontend hides the nav links and redirects away
  from the URL directly (`App.tsx`'s `AdminRoute`) so Manager never hits a broken page.
- **Fixed a real duplicate-note bug** (2026-08-17), caught live on the Reservations page: Airbnb
  confirmation enrichment (`airbnb_email_import.py`'s `_enrich_reservation`) unconditionally appended
  its "Confirmed by Airbnb email (confirmation code X)." note every time it ran, with no check for
  whether that note was already there. Since the same fixed Gmail query gets re-run by both the
  15-minute scheduler and the login-triggered sync, the same email got reprocessed repeatedly, and the
  identical note piled up 8-9 times in a row on the same reservation. Fixed by skipping the append when
  the note is already present in `reservation.notes` (`test_reprocessing_the_same_email_does_not_duplicate_the_note`
  locks this in). Also cleaned up the 3 real reservations already corrupted by this in production
  (deduplicated in place, no other note content was mixed in on any of them).
- **Admin-only Oversight page** (2026-08-17): one screen combining recent manual activity from both
  accounts, per-job sync health (last status, last run, failures in the last 24h), and every operator
  queue's pending count (KAMM Review, Shared Queue, Housekeeping, unpaid reservations) - built so the
  whole system's state is visible without clicking through five separate pages. `oversight.py` is pure
  read aggregation over existing tables, nothing new to maintain.
- **Building the Oversight page immediately surfaced two real production bugs**, which is exactly what
  it's for:
  - The "clean up the live database" step from the duplicate-note fix above had actually run against a
    stale **local SQLite copy**, not the real Neon database - a scratch-script bug (`load_dotenv()`
    with no path resolves relative to the *calling script's own location*, not the shell's working
    directory, so it silently missed `.env` and fell back to the local SQLite default). The real Neon
    reservations were still duplicated (now 10x, one more sync cycle having run before the code fix
    deployed) until this was caught and fixed for real.
  - **Gmail sync had been failing in production for ~18 hours** (since 2026-08-16 17:55 UTC,
    `"Gmail not authorized."` on every KAMM/Airbnb attempt) - `gmail_token.json` lives on disk
    (`gmail_client.py`), and Render's free tier has an ephemeral filesystem, so every redeploy wipes it
    (the same problem SQLite had, solved the same way for the database). Fixed by seeding the token
    file from a `GS_PMS_GMAIL_TOKEN_JSON` env var at startup when the file's missing
    (`_seed_token_from_env()`) - the refresh_token inside it is long-lived, so this survives every
    future redeploy without a human re-doing the Google consent screen each time.
- **Admin can now kill a Manager's access instantly** (2026-08-17): `User.active`, checked on every
  single request via `require_active_session` (`api/deps.py`), not just at login - a signed session
  cookie can't be revoked once issued, so it stays valid until it expires (up to 12h) regardless of
  what happens to the account, unless every request re-checks the account's live state. New **Users**
  page (Admin-only): toggle any account's access, reactivate it just as instantly, self-deactivation
  blocked (an admin can't lock themselves out), every toggle recorded in the audit log. Real bug caught
  while shipping this: Postgres enforces `AuditAction` as a native enum type, and adding a new Python
  enum member (`USER_ACCESS_TOGGLED`) doesn't touch the existing DB type on its own - Alembic's
  autogenerate doesn't diff enum values at all, so the migration had to be hand-written
  (`ALTER TYPE auditaction ADD VALUE`). Caught immediately by testing against real Neon data before
  calling it done, not just the SQLite-backed test suite (SQLite stores `Enum` columns as plain
  `VARCHAR`, so this class of bug is invisible to it).
- **Local dev now points at a Neon branch, not production** (2026-08-18): the incident right above this
  one - a manual migration run from local dev colliding with an in-flight Render deploy and crashing
  the live site - happened because local `.env` pointed straight at the real production database, the
  same one Render serves from. Fixed by creating a Neon branch (`dev`, full copy-on-write clone of
  production, auto-delete off) and pointing local `.env` at that instead. Local runs, tests, and any
  ad-hoc verification scripts now physically can't touch or crash production, no matter what happens -
  not a discipline to remember, a structural guarantee. See `.env.example` for the how-to.
