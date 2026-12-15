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
from news import attach
from life import Step
from social import info, initiate, RULES
from pydantic import BaseModel
import time
from schemas import Send
from service import MessageService
from memory_api import mount_memory
from explanations import read as read_explanation
from adaptation import mount_adaptation


class Preferences(BaseModel):
    enabled: bool
    paid: bool = False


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
                           "social": info(db,key,mode), "last": last[0] if last else None})
        return result

    @app.put("/api/characters/{character_id}/initiative")
    def preferences(character_id: str, prefs: Preferences):
        lookup(character_id)
        if prefs.enabled and mode=="openai" and not prefs.paid:
            raise HTTPException(422,"Подтвердите расход API")
        field = "openai" if mode=="openai" else "demo"
        with db.engine.begin() as conn:
            conn.exec_driver_sql(f"UPDATE social SET {field}=? WHERE character_id=?",
                                 (int(prefs.enabled),character_id))
        return info(db,character_id,mode)

    @app.put("/api/characters/{character_id}/typing")
    def typing(character_id: str):
        lookup(character_id)
        with db.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE social SET typing_until=? WHERE character_id=?",
                                 (time.time()+RULES["typing"],character_id))

    @app.put("/api/characters/{character_id}/read/{last_id}")
    def read(character_id: str,last_id:int):
        lookup(character_id)
        with db.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE initiatives SET unread=0 WHERE character_id=? AND message_id<=?",
                                 (character_id,last_id))

    @app.post("/api/characters/{character_id}/initiative")
    def check(character_id: str):
        lookup(character_id)
        service = services[character_id]
        if not service.sending.acquire(blocking=False):
            return None
        try:
            return initiate(service,mode)
        except Failure as exc:
            raise HTTPException(502,str(exc)) from None
        finally:
            service.sending.release()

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
        # Синхронизация защищена транзакцией SQLite. Опрос не должен
        # конкурировать с отправкой за блокировку генерации.
        if step is None:
            return service.life.sync() | {"emotions": public(db, character_id)}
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
        sync_life(character_id,None)
        return db.state(character_id)

    @app.get("/api/characters/{character_id}/emotions")
    def emotions(character_id: str):
        return sync_life(character_id,None)["emotions"]

    @app.get("/api/characters/{character_id}/emotion-events")
    def events(character_id: str, before: int | None = None, limit: int = Query(20, ge=1, le=100)):
        lookup(character_id)
        e = db.events.c
        query = select(db.events).where(e.character_id == character_id)
        if before is not None:
            query = query.where(e.id < before)
        with db.engine.connect() as conn:
            return conn.execute(query.order_by(e.id.desc()).limit(limit)).mappings().all()

    @app.get("/api/characters/{character_id}/messages/{mid}/explanation")
    def explanation(character_id: str, mid: int):
        lookup(character_id)
        return read_explanation(db,character_id,mid)

    @app.get("/api/messages")
    @app.get("/api/characters/{character_id}/messages")
    def history(character_id: str = "sofia", before: int | None = None,
                limit: int = Query(50, ge=1, le=100)):
        lookup(character_id)
        return attach(db,character_id,db.history(character_id, before, limit))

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
    mount_adaptation(app, db, services, lookup)
    return app
