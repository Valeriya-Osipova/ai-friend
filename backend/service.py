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
from semantic import Plan, compact, trace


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
        analysis = plan = context = snapshot = None
        news_id = None
        candidates = []
        preferences = []
        parts = error = None
        try:
            state = self.db.state(user.character_id)
            intent = None
            if hasattr(self.provider,"analyze"):
                analysis = compact(self.person,previous,user.text,ranked)
                result = self.provider.analyze(analysis)
                intent = result.intent
                plan = Plan(result,previous,user,self.provider.settings.diagnostics,self.settings.candidates)
                life,state,style,ranked = plan.preview(self)
            context = build_context(self.person, self.scenarios, state,
                                    previous, user.text, self.budget, ranked, self.settings, life,
                                    news=select_news(self.db,user,previous,intent), style=style,
                                    repeated_insults=insults.count("insult") >= 2)
            if context.news == []:
                result = ChatResult(messages=[EMPTY])
            else:
                result = ChatResult.model_validate(self.provider.generate(context))
            messages, news_id = checked(result,context) if context.news else (result.messages,None)
            if context.news is None or news_id:
                candidates = result.memory_candidates[:self.settings.candidates]
                preferences = result.adaptation_signals
            parts = [clean_punctuation(part) for part in messages]
            snapshot = context.snapshot if context.news != [] or plan else None
            if plan:
                snapshot["sections"]["Подготовка ответа"] = [
                    "Анализ реплики и генерация с обновлённым состоянием" if context.attempt
                    else "Анализ реплики и локальное уведомление об отсутствии публикаций"]
                for label,attempt in (("Анализ",analysis.attempt),("Генерация",context.attempt)):
                    if attempt and attempt.get("total_tokens") is not None:
                        snapshot["sections"]["Подготовка ответа"].append(
                            f"{label} · {attempt['total_tokens']} токенов")
        except Failure as exc:
            error = ("Анализ сообщения. " if analysis and not context else "") + str(exc)
        except Exception:
            error = "Не удалось получить ответ."
        kwargs = dict(life=self.life,snapshot=snapshot,plan=plan,
                      analysis_attempt=analysis.attempt if analysis else None)
        try:
            rows = self.db.finish(user, parts, error, context.attempt if context else None,
                                  candidates, context.memories if context else [], self.person,
                                  result.emotional_signal if not error else None,news_id,preferences,**kwargs)
        except Exception:
            if not analysis or error:
                raise
            error = "Не удалось сохранить ответ."
            rows = self.db.finish(user,None,error,context.attempt,[],[],self.person,None,
                                  analysis_attempt=analysis.attempt)
        if plan:
            plan.emit(not error)
        if analysis and getattr(getattr(self.provider,"settings",None),"diagnostics",False):
            trace(True,turn=user.id,analysis=(analysis.attempt or {}).get("status","unavailable"),
                  generation=(context and context.attempt or {}).get("status","skipped"),committed=not error)
        if error:
            raise Failure(error)
        return rows
