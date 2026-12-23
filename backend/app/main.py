from fastapi import FastAPI

app = FastAPI(title="Twiggy API")


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}
