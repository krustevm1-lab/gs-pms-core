from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from gs_pms.api.deps import init_and_seed_if_empty
from gs_pms.api.routers import apartments, dashboard, kamm_review, reservations


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_and_seed_if_empty()
    yield


app = FastAPI(title="GS Apartments PMS", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(apartments.router)
app.include_router(reservations.router)
app.include_router(kamm_review.router)
app.include_router(dashboard.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
