"""FastAPI entrypoint for the Genysis voice ticketing agent."""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .genesys import genesys
from .kb import kb
from .realtime_bridge import run_bridge

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Build / load the multilingual KB vector index at startup.
    kb.load()
    yield


app = FastAPI(title="Genysis Voice Ticketing Agent", lifespan=lifespan)


@app.middleware("http")
async def no_cache(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


@app.get("/healthz")
async def healthz() -> dict:
    return {
        "status": "ok",
        "realtime_deployment": config.REALTIME_DEPLOYMENT,
        "kb_articles": len(kb.articles),
    }


@app.get("/api/genesys/health")
async def genesys_health() -> dict:
    return {"genesys_reachable": await genesys.health(), "base_url": config.GENESYS_BASE_URL}


@app.websocket("/ws")
async def ws(client_ws: WebSocket) -> None:
    await run_bridge(client_ws)


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host=config.APP_HOST, port=config.APP_PORT, reload=False)
