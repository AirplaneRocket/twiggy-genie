from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.commerce import router as commerce_router
from app.auth.routes import router as auth_router
from app.core.errors import DomainError

app = FastAPI(title="Twiggy API")
app.include_router(auth_router)
app.include_router(commerce_router)


@app.exception_handler(DomainError)
async def domain_error_handler(_: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse(status_code=404 if exc.code == "NOT_FOUND" else 409, content=exc.to_dict())


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}
