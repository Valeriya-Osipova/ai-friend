from contextlib import contextmanager

from fastapi import HTTPException, Query
from sqlalchemy import select

from errors import Conflict
from facts import norm
from schemas import Category, MemoryEdit, Subject


def mount_memory(app, db, services, lookup):
    base = "/api/characters/{character_id}"
    root = base + "/memories"
    store = db.memory
    m = store.table

    @contextmanager
    def change(key):
        lookup(key)
        lock = services[key].sending
        if not lock.acquire(blocking=False):
            raise HTTPException(409, "Дождитесь ответа персонажа и повторите изменение.")
        try:
            with db.engine.begin() as conn:
                yield conn
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from None
        finally:
            lock.release()

    def missing():
        raise HTTPException(404, "Воспоминание не найдено.")

    @app.get(root)
    def memories(character_id: str, category: Category | None = None,
                 subject: Subject | None = None, q: str = Query("",max_length=100),
                 limit: int = Query(20,ge=1,le=100), offset: int = Query(0,ge=0)):
        lookup(character_id)
        query = store.query(character_id).order_by(m.c.id.desc())
        if category:
            query = query.where(m.c.category==category)
        if subject:
            query = query.where(m.c.subject==subject)
        with db.engine.connect() as conn:
            if q.strip():
                return [r for r in conn.execute(query).mappings()
                        if norm(q) in norm(r.value)][offset:offset+limit]
            return conn.execute(query.offset(offset).limit(limit)).mappings().all()

    @app.get(root+"/{memory_id}")
    def memory(character_id: str, memory_id: int):
        lookup(character_id)
        with db.engine.connect() as conn:
            row = store.get(conn,character_id,memory_id)
            if not row:
                missing()
            messages = db.messages
            source = conn.scalar(select(messages.c.text).where(
                messages.c.id==row.source_message_id, messages.c.character_id==character_id))
            return dict(row,source_text=source)

    @app.patch(root+"/{memory_id}")
    def edit(character_id: str, memory_id: int, body: MemoryEdit):
        with change(character_id) as conn:
            row = store.get(conn,character_id,memory_id)
            if not row:
                missing()
            try:
                return store.edit(conn,character_id,row,body.value)
            except ValueError:
                raise HTTPException(422, "Проверьте значение. Нужен факт без секретов и команд.") from None

    @app.delete(root+"/{memory_id}", status_code=204)
    def remove(character_id: str, memory_id: int):
        with change(character_id) as conn:
            if not store.remove(conn,character_id,memory_id):
                missing()

    @app.delete(root,status_code=204)
    def clear(character_id: str):
        with change(character_id) as conn:
            store.remove(conn,character_id)

    @app.get(base+"/messages/{answer_id}/memories")
    def included(character_id: str, answer_id: int):
        lookup(character_id)
        links, msgs = store.links, db.messages
        with db.engine.connect() as conn:
            if not conn.scalar(select(msgs.c.id).where(msgs.c.id==answer_id,
                    msgs.c.character_id==character_id, msgs.c.author=="assistant")):
                raise HTTPException(404,"Ответ не найден.")
            return conn.execute(select(links).join(m,links.c.memory_id==m.c.id).where(
                links.c.answer_id==answer_id,m.c.character_id==character_id)
                .order_by(links.c.score.desc(),links.c.memory_id)).mappings().all()
