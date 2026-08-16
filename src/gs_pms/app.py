from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

from gs_pms.api.auth import require_auth  # noqa: E402
from gs_pms.api.deps import init_and_seed_if_empty  # noqa: E402
from gs_pms.api.routers import (  # noqa: E402
    apartments,
    audit,
    auth,
    channel_listings,
    dashboard,
    gmail_sync,
    kamm_review,
    reservations,
    shared_groups,
    shared_queue,
    sync_runs,
)
from gs_pms.scheduler import shutdown_scheduler, start_scheduler  # noqa: E402


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_and_seed_if_empty()
    start_scheduler()
    yield
    shutdown_scheduler()


app = FastAPI(title="GS Apartments PMS", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)

app.include_router(auth.router)

_protected = [Depends(require_auth)]
app.include_router(apartments.router, dependencies=_protected)
app.include_router(reservations.router, dependencies=_protected)
app.include_router(kamm_review.router, dependencies=_protected)
app.include_router(dashboard.router, dependencies=_protected)
app.include_router(audit.router, dependencies=_protected)
app.include_router(shared_queue.router, dependencies=_protected)
app.include_router(channel_listings.router, dependencies=_protected)
app.include_router(shared_groups.router, dependencies=_protected)
app.include_router(gmail_sync.router, dependencies=_protected)
app.include_router(sync_runs.router, dependencies=_protected)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
