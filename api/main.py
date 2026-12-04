from fastapi import FastAPI

from api.routes import auth

app = FastAPI(title="Conduit API", version="0.1.0")
app.include_router(auth.router)


@app.get("/health")
async def health():
    return {"status": "ok"}