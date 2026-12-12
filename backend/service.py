from threading import Lock

from context import build_context
from database import Database
from errors import Conflict, Failure
from providers import ChatProvider
from schemas import ChatResult, Send


class MessageService:
    def __init__(self, db: Database, provider: ChatProvider):
        self.db = db
        self.provider = provider
        self.sending = Lock()

    def send(self, body: Send):
        if not self.sending.acquire(blocking=False):
            raise Conflict("Уже готовится ответ. Повторите чуть позже.")
        try:
            rows = self.db.start(str(body.client_message_id), body.text)
            if len(rows) == 2:
                return rows
            return self._generate(rows[0])
        finally:
            self.sending.release()

    def _generate(self, user):
        previous = self.db.history(before=user.id, limit=11)
        context = build_context(previous, user.text)
        reply = error = None
        try:
            reply = ChatResult.model_validate(self.provider.generate(context)).reply
        except Failure as exc:
            error = str(exc)
        except Exception:
            error = "Не удалось получить ответ."
        rows = self.db.finish(user, reply, error, getattr(self.provider, "attempt", None))
        if error:
            raise Failure(error)
        return rows
