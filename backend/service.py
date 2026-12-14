from threading import Lock

from context import build_context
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
        context = build_context(self.person, self.scenarios, self.db.state(user.character_id),
                                previous, user.text, self.budget)
        parts = error = None
        try:
            result = ChatResult.model_validate(self.provider.generate(context))
            parts = [clean_punctuation(part) for part in result.messages]
        except Failure as exc:
            error = str(exc)
        except Exception:
            error = "Не удалось получить ответ."
        rows = self.db.finish(user, parts, error, context.attempt)
        if error:
            raise Failure(error)
        return rows
