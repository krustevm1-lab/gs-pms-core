import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

from gs_pms.api.deps import (  # noqa: E402
    init_and_seed_if_empty,
    require_active_session,
    require_owner_session,
    require_role,
)
from gs_pms.api.routers import (  # noqa: E402
    apartments,
    audit,
    auth,
    beds24_mappings,
    beds24_webhook,
    booking,
    booking_requests,
    calendar_export,
    channel_listings,
    dashboard,
    gmail_sync,
    guests,
    housekeeping,
    housekeeping_cleaner,
    kamm_review,
    login_events,
    oversight,
    owner_accounts,
    owner_auth,
    owner_ledger,
    owner_portal,
    reservations,
    shared_groups,
    shared_queue,
    sync_runs,
    users,
)
from gs_pms.domain.enums import UserRole  # noqa: E402
from gs_pms.scheduler import shutdown_scheduler, start_scheduler  # noqa: E402


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_and_seed_if_empty()
    start_scheduler()
    yield
    shutdown_scheduler()


app = FastAPI(title="GS Apartments PMS", lifespan=lifespan)

# The deployed frontend's origin(s) aren't known at code-change time (Vercel
# assigns the domain on first deploy) - GS_PMS_ALLOWED_ORIGINS lets that be
# set as a Render env var instead of a code change/redeploy each time it's
# needed. Comma-separated to allow both a stable production domain and a
# preview-deploy domain at once.
_extra_origins = [
    origin.strip()
    for origin in os.environ.get("GS_PMS_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", *_extra_origins],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)

app.include_router(auth.router)
# Public by design - the owner portal's own login (username+password, but a
# completely separate account system from staff Users - see
# owner_auth.py's module docstring).
app.include_router(owner_auth.router)
# Public by design - no auth dependency. Booking.com/Airbnb fetch this
# directly from their own servers and can't carry a session cookie; the
# per-listing HMAC token in the URL itself is what gates access instead
# (see calendar_export.py's module docstring).
app.include_router(calendar_export.router)
# Public by design - the guest-facing /book flow. No account, no session;
# every submission lands PENDING for an operator to approve separately
# (booking_requests.router below), never straight onto the real calendar.
app.include_router(booking.router)
# Public by design - cleaning staff have no accounts, just a bookmarked
# link with an HMAC token baked in (housekeeping.cleaner_token). See
# housekeeping_cleaner.py's module docstring.
app.include_router(housekeeping_cleaner.router)
# Public by design - Beds24's server posts here directly and can't carry a
# staff session cookie; a static shared-secret header gates it instead (see
# beds24_webhook.py's module docstring).
app.include_router(beds24_webhook.router)

_protected = [Depends(require_active_session)]
# Admin-only: the technical/system-config surface (feed URLs, sync history,
# the append-only audit trail) - Manager gets the day-to-day operational
# pages. Layered on top of require_active_session rather than replacing it
# (see require_role's docstring).
_admin_only = [Depends(require_active_session), Depends(require_role(UserRole.ADMIN))]

app.include_router(apartments.router, dependencies=_protected)
app.include_router(reservations.router, dependencies=_protected)
app.include_router(kamm_review.router, dependencies=_protected)
app.include_router(dashboard.router, dependencies=_protected)
app.include_router(guests.router, dependencies=_protected)
app.include_router(housekeeping.router, dependencies=_protected)
app.include_router(audit.router, dependencies=_admin_only)
app.include_router(shared_queue.router, dependencies=_protected)
app.include_router(channel_listings.router, dependencies=_admin_only)
app.include_router(beds24_mappings.router, dependencies=_admin_only)
app.include_router(shared_groups.router, dependencies=_admin_only)
app.include_router(gmail_sync.router, dependencies=_protected)
app.include_router(oversight.router, dependencies=_admin_only)
app.include_router(sync_runs.router, dependencies=_admin_only)
app.include_router(users.router, dependencies=_admin_only)
app.include_router(login_events.router, dependencies=_admin_only)
app.include_router(booking_requests.router, dependencies=_protected)
app.include_router(owner_ledger.router, dependencies=_protected)
app.include_router(owner_accounts.router, dependencies=_admin_only)

# Owner portal - gated by require_owner_session, never the staff
# _protected/_admin_only groups above (see owner_auth.py's module
# docstring for why these are kept structurally separate).
app.include_router(owner_portal.router, dependencies=[Depends(require_owner_session)])


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
