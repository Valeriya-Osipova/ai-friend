from threading import Lock
from adaptation import settings as read_style

from context import build_context
from config import MemorySettings
from emotions import public
from news import select_news, checked, EMPTY, attach
from life import Life
from memory import rank
from database import Database
from errors import Conflict, Failure
from providers import ChatProvider
from schemas import ChatResult, Send, clean_punctuation


class MessageService:
    def __init__(self, db: Database, provider: ChatProvider, person, scenarios, budget):
        self.person = person
        self.scenarios = scenarios
        self.budget = budget
        self.db = db
        self.provider = provider
        self.life = Life(db, person)
        self.sending = Lock()
        self.settings = MemorySettings.read()

    def send(self, body: Send, emotions=False):
        if not self.sending.acquire(blocking=False):
            raise Conflict("Уже готовится ответ. Повторите чуть позже.")
        try:
            rows = self.db.start(self.person.profile.id, str(body.client_message_id), body.text, body.news_id)
            fresh = len(rows) == 1
            if fresh:
                rows = self._generate(rows[0])
            rows = attach(self.db,self.person.profile.id,rows)
            if emotions:
                if not fresh:
                    self.life.sync()
                key = self.person.profile.id
                return dict(messages=rows, emotions=public(self.db,key))
            return rows
        finally:
            self.sending.release()

    def _generate(self, user):
        life = self.life.sync()
        previous = self.db.history(user.character_id, before=user.id, limit=11, sent_only=True)
        store = self.db.memory
        with self.db.engine.connect() as conn:
            floor = store.floor(conn,user.character_id)
            _, style = read_style(conn,user.character_id)
            active = conn.execute(store.query(user.character_id)).mappings().all()
            previous = [m for m in previous if m.id > floor]
            events = self.db.events
            recent = conn.scalars(events.select().with_only_columns(events.c.event_type).where(
                events.c.character_id == user.character_id,
                events.c.source_message_id.in_([m.id for m in previous if m.author == "user"])
            ).order_by(events.c.id.desc())).all()
        insults = recent[:recent.index("reconciliation")] if "reconciliation" in recent else recent
        ranked = rank(active,user.text,previous,self.settings)
        context = build_context(self.person, self.scenarios, self.db.state(user.character_id),
                                previous, user.text, self.budget, ranked, self.settings, life,
                                news=select_news(self.db,user,previous), style=style,
                                repeated_insults=insults.count("insult") >= 2)
        news_id = None
        candidates = []
        preferences = []
        parts = error = None
        try:
            if context.news == []:
                result = ChatResult(messages=[EMPTY])
            else:
                result = ChatResult.model_validate(self.provider.generate(context))
            messages, news_id = checked(result,context) if context.news else (result.messages,None)
            if context.news is None or news_id:
                candidates = result.memory_candidates[:self.settings.candidates]
                preferences = result.adaptation_signals
            parts = [clean_punctuation(part) for part in messages]
        except Failure as exc:
            error = str(exc)
        except Exception:
            error = "Не удалось получить ответ."
        rows = self.db.finish(user, parts, error, context.attempt, candidates, context.memories, self.person,
                              result.emotional_signal if not error else None,news_id,preferences,life=self.life,
                              snapshot=context.snapshot if context.news != [] else None)
        if error:
            raise Failure(error)
        return rows
