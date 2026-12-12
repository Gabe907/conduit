from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes import auth, datasets, runs

app = FastAPI(title="Conduit API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth.router)
app.include_router(datasets.router)
app.include_router(runs.router)


@app.get("/health")
async def health():
    return {"status": "ok"}