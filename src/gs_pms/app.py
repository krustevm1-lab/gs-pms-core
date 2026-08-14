from fastapi import FastAPI

app = FastAPI(title="GS Apartments PMS")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
