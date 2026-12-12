from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query

from config import ROOT
from context import PROFILE
from database import Database
from errors import Conflict, Failure
from providers import ChatProvider, select_provider
from schemas import Send
from service import MessageService


def create_app(path=ROOT / "data/chat.db", provider: ChatProvider | None = None):
    chat = select_provider() if provider is None else provider
    mode = getattr(chat, "mode", "demo")
    db = Database(path)
    service = MessageService(db, chat)

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            db.engine.dispose()

    app = FastAPI(lifespan=lifespan)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "mode": mode}

    @app.get("/api/provider")
    def diagnostics():
        return {"mode": mode, "state": chat.state, "detail": chat.detail}

    @app.get("/api/usage")
    def usage():
        return db.usage()

    @app.get("/api/character")
    def character():
        return {k: v for k, v in PROFILE.items() if k not in ("examples", "events")} | {
            "suggestions": list(PROFILE["examples"]) if mode == "demo" else []}

    @app.get("/api/messages")
    def history(before: int | None = None, limit: int = Query(50, ge=1, le=100)):
        return db.history(before, limit)

    @app.post("/api/messages")
    def send(body: Send):
        try:
            return service.send(body)
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        except Failure as exc:
            raise HTTPException(502, str(exc)) from None

    return app
