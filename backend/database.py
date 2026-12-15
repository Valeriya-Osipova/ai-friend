from datetime import datetime, timezone

from alembic import command
from alembic.config import Config
from sqlalchemy import MetaData, Table, create_engine, func, select, event

from config import ROOT
from errors import Conflict
from emotions import apply_event
from explanations import save
from social import relationship
from adaptation import signals
from memory import MemoryStore


def now():
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, path, people):
        path.parent.mkdir(exist_ok=True, parents=True)
        self.engine = create_engine(f"sqlite:///{path}", hide_parameters=True)
        @event.listens_for(self.engine, "connect")
        def foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        cfg = Config()
        cfg.set_main_option("script_location", str(ROOT / "migrations"))
        with self.engine.begin() as conn:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
            metadata = MetaData()
            characters = Table("characters", metadata, autoload_with=conn)
            self.states = Table("character_state", metadata, autoload_with=conn)
            for key, person in people.items():
                conn.execute(characters.insert().prefix_with("OR IGNORE").values(id=key))
                conn.execute(self.states.insert().prefix_with("OR IGNORE").values(
                    character_id=key, **person.initial_state.model_dump()))
                relationship(conn,key)
            self.messages = m = Table("messages", metadata, autoload_with=conn)
            self.memory = MemoryStore(conn, metadata, m, characters)
            self.events = Table("emotion_events", metadata, autoload_with=conn)
            self.requests = Table("ai_requests", metadata, autoload_with=conn)
            conn.execute(m.update().where(m.c.status == "pending").values(
                status="failed", error="Сервер перезапущен во время отправки."))

    def state(self, key):
        with self.engine.connect() as conn:
            return dict(conn.execute(select(self.states).where(
                self.states.c.character_id == key)).mappings().one())

    def history(self, key, before=None, limit=50, *, sent_only=False):
        m = self.messages
        query = select(m).where(m.c.character_id == key).order_by(m.c.id.desc()).limit(limit)
        if before is not None:
            query = query.where(m.c.id < before)
        if sent_only:
            query = query.where(m.c.status == "sent")
        with self.engine.connect() as conn:
            return conn.execute(query).mappings().all()[::-1]

    def _pair(self, conn, key, uid):
        m = self.messages
        query = select(m).where(m.c.character_id == key, m.c.client_message_id == uid).order_by(m.c.id)
        return conn.execute(query).mappings().all()

    def start(self, key, uid, text, news_id=None):
        m = self.messages
        with self.engine.begin() as conn:
            rows = self._pair(conn, key, uid)
            if rows and (rows[0].text != text or rows[0].news_id != news_id):
                raise Conflict("Этот UUID уже использован для другого текста.")
            if len(rows) == 2:
                return rows
            if rows:
                conn.execute(m.update().where(m.c.id == rows[0].id).values(status="pending", error=None))
            else:
                if news_id and not conn.scalar(select(m.c.id).where(
                        m.c.character_id==key, m.c.author=="assistant", m.c.news_id==news_id)):
                    raise Conflict("Публикация недоступна в этом чате.")
                conn.execute(m.insert().values(news_id=news_id, character_id=key, client_message_id=uid, author="user", text=text,
                                               created_at=now(), status="pending"))
            return self._pair(conn, key, uid)

    def finish(self, user, parts, error, attempt, candidates, selected, person, signal, news_id=None, preferences=(), life=None, snapshot=None, plan=None, analysis_attempt=None):
        m = self.messages
        with self.engine.begin() as conn:
            conn.execute(m.update().where(m.c.id == user.id).values(
                status="failed" if error else "sent", error=error))
            if not error:
                conn.execute(m.insert().values(character_id=user.character_id, client_message_id=user.client_message_id,
                    author="assistant", news_id=news_id, text="\n".join(parts), parts=parts, created_at=now(), status="sent"))
                answer = self._pair(conn, user.character_id, user.client_message_id)[1]
                # За время ожидания модели мог наступить срок сюжетного события.
                at = None
                if life:
                    at = datetime.fromisoformat(life.sync_in(conn)["local"]).astimezone(timezone.utc)
                if plan:
                    plan.persist(self,conn,person,answer,selected,at)
                else:
                    self.memory.commit(conn, user, answer, candidates, selected, person)
                    apply_event(self, conn, person, "conversation", user.client_message_id,
                                user=user, signal=signal, at=at)
                    relationship(conn,user.character_id,user)
                    signals(conn,user,preferences)
                save(conn,answer.id,snapshot,user,memories=selected)
            if analysis_attempt:
                conn.execute(self.requests.insert().values(message_id=user.id, **analysis_attempt))
            if attempt:
                conn.execute(self.requests.insert().values(message_id=user.id, **attempt))
            return self._pair(conn, user.character_id, user.client_message_id)

    def usage(self, key=None):
        c = self.requests.c
        group = (c.provider, c.model, c.status)
        query = select(
            *group, func.count().label("requests"),
            func.count(c.total_tokens).label("requests_with_total"),
            func.sum(c.input_tokens).label("input_tokens"),
            func.sum(c.output_tokens).label("output_tokens"),
            func.sum(c.total_tokens).label("total_tokens"),
            func.avg(c.duration_ms).label("avg_duration_ms"),
            func.max(c.created_at).label("last_request_at"),
        ).group_by(*group).order_by(*group)
        if key is not None:
            query = query.join(self.messages, c.message_id == self.messages.c.id).where(
                self.messages.c.character_id == key)
        with self.engine.connect() as conn:
            return conn.execute(query).mappings().all()
