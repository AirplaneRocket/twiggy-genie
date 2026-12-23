from fastapi import FastAPI

from app.auth.routes import router as auth_router

app = FastAPI(title="Twiggy API")
app.include_router(auth_router)


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}
