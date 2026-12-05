from fastapi import FastAPI

from api.routes import auth, datasets

app = FastAPI(title="Conduit API", version="0.1.0")
app.include_router(auth.router)
app.include_router(datasets.router)


@app.get("/health")
async def health():
    return {"status": "ok"}