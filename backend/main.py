import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from uuid import UUID

from alembic import command
from alembic.config import Config
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import MetaData, Table, create_engine, select

from providers import ChatContext, ChatProvider, ChatResult, Failure, select_provider

ROOT = Path(__file__).parent
PROFILE = json.loads((ROOT / "character.json").read_text(encoding="utf8"))


class Send(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=4000)
    client_message_id: UUID


def now():
    return datetime.now(timezone.utc).isoformat()


def create_app(path=ROOT / "data/chat.db", provider: ChatProvider | None = None):
    load_dotenv(ROOT / ".env")
    mode, chat = select_provider() if provider is None else ("demo", provider)
    path.parent.mkdir(exist_ok=True, parents=True)
    engine = create_engine(f"sqlite:///{path}", hide_parameters=True)
    cfg = Config()
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
        messages = Table("messages", MetaData(), autoload_with=conn)
        c = messages.c
        conn.execute(messages.update().where(c.status == "pending").values(
            status="failed", error="Сервер перезапущен во время отправки."))

    @asynccontextmanager
    async def lifespan(app):
        yield
        engine.dispose()

    app = FastAPI(lifespan=lifespan)
    sending = Lock()

    @app.get("/api/health")
    def health():
        return {"status": "ok", "mode": mode}

    @app.get("/api/character")
    def character():
        return {k: v for k, v in PROFILE.items() if k not in ("examples", "events")} | {
            "suggestions": list(PROFILE["examples"]) if mode == "demo" else []}

    @app.get("/api/messages")
    def history(before: int | None = None, limit: int = Query(50, ge=1, le=100)):
        query = select(messages).order_by(c.id.desc()).limit(limit)
        if before is not None:
            query = query.where(c.id < before)
        with engine.connect() as conn:
            return conn.execute(query).mappings().all()[::-1]

    @app.post("/api/messages")
    def send(body: Send):
        if not sending.acquire(blocking=False):
            raise HTTPException(409, "Уже готовится ответ. Повторите чуть позже.")
        try:
            return turn(str(body.client_message_id), body.text)
        finally:
            sending.release()

    def turn(uid, text):
        pair = select(messages).where(c.client_message_id == uid).order_by(c.id)
        with engine.begin() as conn:
            rows = conn.execute(pair).mappings().all()
            if rows and rows[0].text != text:
                raise HTTPException(409, "Этот UUID уже использован для другого текста.")
            if len(rows) == 2:
                return rows
            if rows:
                mid = rows[0].id
                conn.execute(messages.update().where(c.id == mid).values(status="pending", error=None))
            else:
                mid = conn.execute(messages.insert().values(
                    client_message_id=uid, author="user", text=text,
                    created_at=now(), status="pending")).inserted_primary_key[0]
            recent = conn.execute(select(c.author, c.text).where(c.id <= mid)
                                  .order_by(c.id.desc()).limit(12)).all()
        context = ChatContext(PROFILE, [{"role": r.author, "content": r.text} for r in reversed(recent)])
        error = None
        try:
            reply = ChatResult.model_validate(chat.generate(context)).reply
        except Failure as exc:
            error = str(exc)
        except Exception:
            error = "Не удалось получить ответ."
        with engine.begin() as conn:
            conn.execute(messages.update().where(c.id == mid).values(
                status="failed" if error else "sent", error=error))
            if not error:
                conn.execute(messages.insert().values(client_message_id=uid,
                    author="assistant", text=reply, created_at=now(), status="sent"))
            result = conn.execute(pair).mappings().all()
        if error:
            raise HTTPException(502, error)
        return result

    return app
