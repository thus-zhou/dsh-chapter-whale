"""Retired free-model API endpoints (410 Gone for active actions)."""
from fastapi import HTTPException

_RETIRED_MESSAGE = "免费渠道功能已移出发行包，请改用自有 API 或 DSH 宿主模型"


def install(app, load, transaction, listing):
    @app.get("/api/free-model/status")
    def status():
        return {
            "available": False,
            "running": False,
            "enabled": False,
            "removed": True,
            "pool_configured": False,
            "pool_members": [],
            "reason": "free_channel_removed",
            "message": _RETIRED_MESSAGE,
        }

    @app.post("/api/free-model/start")
    def start(payload: dict):
        raise HTTPException(status_code=410, detail=_RETIRED_MESSAGE)

    @app.get("/api/free-model/summary")
    def summary():
        raise HTTPException(status_code=410, detail=_RETIRED_MESSAGE)

    @app.post("/api/free-model/refresh")
    def refresh(payload: dict):
        raise HTTPException(status_code=410, detail=_RETIRED_MESSAGE)

    @app.post("/api/free-model/rpc")
    def rpc(payload: dict):
        raise HTTPException(status_code=410, detail=_RETIRED_MESSAGE)

    @app.put("/api/free-model/pool")
    def pool(payload: dict):
        raise HTTPException(status_code=410, detail=_RETIRED_MESSAGE)
