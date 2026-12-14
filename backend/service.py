from threading import Lock

from context import build_context
from config import MemorySettings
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
        self.sending = Lock()
        self.settings = MemorySettings.read()

    def send(self, body: Send):
        if not self.sending.acquire(blocking=False):
            raise Conflict("Уже готовится ответ. Повторите чуть позже.")
        try:
            rows = self.db.start(self.person.profile.id, str(body.client_message_id), body.text)
            if len(rows) == 2:
                return rows
            return self._generate(rows[0])
        finally:
            self.sending.release()

    def _generate(self, user):
        previous = self.db.history(user.character_id, before=user.id, limit=11)
        store = self.db.memory
        with self.db.engine.connect() as conn:
            floor = store.floor(conn,user.character_id)
            active = conn.execute(store.query(user.character_id)).mappings().all()
        previous = [m for m in previous if m.id>floor and m.status=="sent"]
        ranked = rank(active,user.text,previous,self.settings)
        context = build_context(self.person, self.scenarios, self.db.state(user.character_id),
                                previous, user.text, self.budget, ranked, self.settings)
        candidates = []
        parts = error = None
        try:
            result = ChatResult.model_validate(self.provider.generate(context))
            candidates = result.memory_candidates[:self.settings.candidates]
            parts = [clean_punctuation(part) for part in result.messages]
        except Failure as exc:
            error = str(exc)
        except Exception:
            error = "Не удалось получить ответ."
        rows = self.db.finish(user, parts, error, context.attempt, candidates, context.memories, self.person)
        if error:
            raise Failure(error)
        return rows
