from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query

from catalog import load_catalog
from config import ROOT, context_budget
from context import build_context
from database import Database
from errors import Conflict, Failure
from providers import ChatProvider, select_provider
from emotions import public
from sqlalchemy import select
from life import Step
from schemas import Send
from service import MessageService
from memory_api import mount_memory


def create_app(path=ROOT / "data/chat.db", provider: ChatProvider | None = None):
    chat = select_provider() if provider is None else provider
    mode = getattr(chat, "mode", "demo")
    people, scenarios = load_catalog()
    budget = context_budget()
    for person in people.values():
        core = build_context(person, scenarios, person.initial_state.model_dump(), [], "", 0)
        if len(core.instructions) + 4020 > budget:
            raise ValueError("Увеличьте CONTEXT_MAX_CHARS для обязательной части контекста")
    db = Database(path, people)
    services = {key: MessageService(db, chat, person, scenarios, budget)
                for key, person in people.items()}

    def lookup(key):
        if key not in people:
            raise HTTPException(404, "Персонаж не найден.")
        return people[key]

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
    def usage(character_id: str | None = None):
        if character_id is not None:
            lookup(character_id)
        return db.usage(character_id)

    @app.get("/api/characters")
    def characters():
        result = []
        for key in sorted(people, key=lambda k: k != "sofia"):
            last = db.history(key, limit=1)
            result.append({"id": key, "name": people[key].profile.name,
                           "last": last[0] if last else None})
        return result

    @app.get("/api/character")
    @app.get("/api/characters/{character_id}")
    def character(character_id: str = "sofia"):
        return lookup(character_id).public() | {
            "suggestions": [s.text for s in scenarios.values()] if mode == "demo" else []}

    @app.get("/api/characters/{character_id}/life")
    def life(character_id: str):
        return sync_life(character_id, None)

    @app.post("/api/characters/{character_id}/advance")
    def advance(character_id: str, step: Step):
        return sync_life(character_id, step)

    def sync_life(character_id, step):
        lookup(character_id)
        service = services[character_id]
        if not service.sending.acquire(blocking=False):
            raise HTTPException(409, "Дождитесь окончания ответа")
        try:
            return service.life.sync(step) | {"emotions": public(db, character_id)}
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        finally:
            service.sending.release()

    @app.get("/api/characters/{character_id}/state")
    def state(character_id: str):
        lookup(character_id)
        return db.state(character_id)

    @app.get("/api/characters/{character_id}/emotions")
    def emotions(character_id: str):
        lookup(character_id)
        return public(db, character_id)

    @app.get("/api/characters/{character_id}/emotion-events")
    def events(character_id: str, before: int | None = None, limit: int = Query(20, ge=1, le=100)):
        lookup(character_id)
        e = db.events.c
        query = select(db.events).where(e.character_id == character_id)
        if before is not None:
            query = query.where(e.id < before)
        with db.engine.connect() as conn:
            return conn.execute(query.order_by(e.id.desc()).limit(limit)).mappings().all()

    @app.get("/api/messages")
    @app.get("/api/characters/{character_id}/messages")
    def history(character_id: str = "sofia", before: int | None = None,
                limit: int = Query(50, ge=1, le=100)):
        lookup(character_id)
        return db.history(character_id, before, limit)

    @app.post("/api/messages")
    @app.post("/api/characters/{character_id}/messages")
    def send(body: Send, character_id: str = "sofia", emotions: bool = False):
        lookup(character_id)
        try:
            return services[character_id].send(body, emotions)
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        except Failure as exc:
            raise HTTPException(502, str(exc)) from None

    mount_memory(app, db, services, lookup)
    return app
