import logging
import re
from datetime import datetime, timezone
from time import perf_counter
from typing import Protocol

from pydantic import ValidationError

from config import Settings
from context import ChatContext, normalize
from errors import Failure
from emotions import demo
from life import reply as life_reply
from memory import demo_memory
from schemas import ChatResult, AdaptationSignal, clean_punctuation
from adaptation import demo as demo_style, topics
from semantic import Analysis, Reply, trace


def without_echo(result: ChatResult, context: ChatContext) -> ChatResult:
    """Сравниваем только ответы персонажа. Короткие реакции можно повторять."""
    if context.news or not context.history:
        return result
    request = context.history[-1]["content"]
    if not context.initiative and re.search(
            r"\b(?:повтори\w*|напомни\w*|процитируй|ещ[её] раз|дословно)\b", request, re.I):
        return result

    def key(text):
        return " ".join(normalize(clean_punctuation(text)).split())

    replies = [row["content"] for row in context.history if row["role"] == "assistant"][-2:]
    seen = {key(piece) for reply in replies for piece in [reply, *reply.splitlines()]}
    parts = []
    for part in result.messages:
        value = key(part)
        if len(value) >= 16 and len(value.split()) >= 3 and value in seen:
            continue
        parts.append(part)
        seen.add(value)
    if len(parts) == len(result.messages):
        return result
    # При полном дубле не придумываем ответ или обещание за персонажа.
    # Факты о собеседнике сохраняются, о вырезанном ответе нет.
    facts = [fact for fact in result.memory_candidates if fact.subject in ("user","third_party")]
    return result.model_copy(update={"messages": parts or ["…"], "memory_candidates": facts})


class ChatProvider(Protocol):
    mode: str
    state: str
    detail: str

    def generate(self, context: ChatContext) -> ChatResult: ...


class DemoProvider:
    mode = "demo"
    state = "demo"
    detail = "Демо без нейросети"

    def generate(self, context):
        reaction = (context.life or {}).get("reaction")
        greeting = {"happy":"Привет) ", "excited":"Слушай! ", "sad":"Привет. ",
                    "angry":"Скажу коротко. ", "embarrassed":"Слушай… ",
                    "anxious":"Я немного волнуюсь. "}.get(reaction)
        if context.news:
            article = context.news[0]
            prefix = "Это архивная публикация. " if article["archive"] else "Из кэша. " if article["stale"] else ""
            if context.outgoing:
                text = "Вот что нашла про Барселону. В демо заголовок на испанском."
            else:
                text = "вот что опубликовали в Петербурге. Подробности в источнике."
            if context.outgoing and article["archive"] and "Comte d'Urgell" in article["title"]:
                text = "В Барселоне писали об открытии полос на улице Комте д’Уржель и изменениях автобусных маршрутов."
            elif len(context.news)==1 and not context.initiative and article["summary"]:
                text = "В ленте есть такое уточнение. " + article["summary"][:280]
            if context.initiative and greeting:
                prefix = greeting + prefix
            return ChatResult(messages=[prefix+text],news_id=article["id"])
        if context.initiative:
            prefix = "Привет! " if context.outgoing else "привет. "
            if context.life["level"] >= 2:
                prefix = "Слушай, " if context.outgoing else "слушай. "
            if context.state["mood"] < 35:
                prefix = "привет. " if not context.outgoing else "Привет. "
            elif context.state["mood"] >= 65 and context.outgoing:
                prefix = "Привет) " if context.life["level"] < 2 else "Слушай) "
            return ChatResult(messages=[(greeting or prefix) + context.initiative])
        adapted = demo_style(context)
        if adapted:
            return adapted
        text = context.history[-1]["content"]
        implicit = []
        if topics(text) and len(text)<=180 and text.lower().startswith(("я ", "мне ", "сегодня я ", "люблю ")):
            implicit = [AdaptationSignal(parameter="topic",action="interest",evidence=text)]
        news = life_reply(context, normalize(text))
        if news:
            return ChatResult(messages=[news])
        emotional = demo(context)
        if emotional:
            messages, signal = emotional
            return ChatResult(messages=messages, emotional_signal=signal)
        recalled = demo_memory(context)
        if recalled:
            messages, candidates = recalled
            return ChatResult(messages=messages, memory_candidates=candidates, adaptation_signals=implicit)
        examples = context.examples
        for question, reply in examples.items():
            if normalize(question) == normalize(context.history[-1]["content"]):
                return ChatResult(messages=reply, adaptation_signals=implicit)
        if implicit:
            return ChatResult(messages=["А что тебе особенно нравится?"], adaptation_signals=implicit)
        return ChatResult(messages=[f"В демо я отвечаю только на готовые реплики. Попробуй «{next(iter(examples))}»"])


class OpenAIProvider:
    mode = "openai"

    def __init__(self, settings=None):
        import openai
        self.sdk = openai
        self.client = None
        self.state = "configuration_error"
        self.detail = "Проверьте CHAT_MODE, модель, таймаут и лимит токенов в .env."
        try:
            self.settings = settings or Settings.read()
            key = self.settings.key.get_secret_value()
            if not key:
                self.detail = "Для OpenAI укажите OPENAI_API_KEY в .env и перезапустите сервер."
                return
            if not key.isascii() or not key.isprintable() or " " in key:
                self.detail = "Проверьте формат OPENAI_API_KEY."
                return
            for name in ("openai", "httpx", "httpcore"):
                logging.getLogger(name).setLevel(logging.WARNING)
            self.client = openai.OpenAI(api_key=key, timeout=self.settings.timeout,
                                        base_url="https://api.openai.com/v1", max_retries=0)
        except Exception:
            return
        self.state = "unchecked"
        self.detail = "Соединение с OpenAI ещё не проверено."

    def _fail(self, attempt, status, message, state="connection_error"):
        attempt["status"] = status
        self.state, self.detail = state, message
        raise Failure(message) from None

    def _status_error(self, attempt, exc):
        code = exc.status_code
        if code == 401:
            self._fail(attempt, "auth", "Сервис отклонил ключ API.", "configuration_error")
        if code == 429:
            if "insufficient_quota" in (exc.code, exc.type):
                self._fail(attempt, "quota", "Квота OpenAI исчерпана. Проверьте баланс и бюджет проекта.")
            self._fail(attempt, "rate_limit", "Достигнут лимит запросов. Попробуйте позже.")
        if code in (403, 404) or exc.code == "model_not_found":
            self._fail(attempt, "unavailable", "Нет доступа к модели или проекту. Проверьте OPENAI_MODEL и права.", "configuration_error")
        if code == 400:
            self._fail(attempt, "parameters", "Проверьте модель и поддержку параметров запроса.", "configuration_error")
        self._fail(attempt, "api_error", "Сервис модели недоступен.")

    def analyze(self, context):
        return self._request(context, Analysis)

    def generate(self, context):
        reply = self._request(context, Reply)
        return without_echo(ChatResult(**reply.model_dump()), context)

    def _request(self, context, schema):
        if self.client is None:
            raise Failure(self.detail)
        context.attempt = attempt = dict(provider=self.mode, model=self.settings.model,
                            created_at=datetime.now(timezone.utc).isoformat(), status="error")
        start = perf_counter()
        try:
            response = self.client.responses.parse(
                model=self.settings.model, instructions=context.instructions,
                input=context.history, text_format=schema,
                max_output_tokens=(self.settings.analysis_tokens if schema is Analysis
                                   else self.settings.max_tokens), store=False,
            )
            usage = getattr(response, "usage", None)
            for field in ("input_tokens", "output_tokens", "total_tokens"):
                value = getattr(usage, field, None)
                if type(value) is int and value >= 0:
                    attempt[field] = value
            if getattr(response, "status", "completed") != "completed":
                self._fail(attempt, "incomplete", "Ответ не завершён. Проверьте лимит выходных токенов.")
            if any(part.type == "refusal" for item in response.output
                   if item.type == "message" for part in item.content):
                self._fail(attempt, "refusal", "Модель отказалась отвечать.", "connected")
            result = schema.model_validate(response.output_parsed)
            attempt["status"] = "success"
            self.state, self.detail = "connected", "OpenAI успешно ответил."
            return result
        except Failure:
            raise
        except self.sdk.APITimeoutError:
            self._fail(attempt, "timeout", "Время ожидания ответа истекло.")
        except self.sdk.APIStatusError as exc:
            self._status_error(attempt, exc)
        except ValidationError as exc:
            for err in exc.errors(include_input=False,include_context=False):
                group = next((k for k in ("emotions","facts","preferences") if k in err["loc"]), "object")
                trace(self.settings.diagnostics,stage=schema.__name__,group=group,
                      structure="missing" if len(err["loc"])==1 and err["type"] in ("missing","too_short") else "invalid")
            self._fail(attempt, "schema", "Неверный формат ответа модели.")
        except (ValueError, self.sdk.APIResponseValidationError):
            trace(self.settings.diagnostics,stage=schema.__name__,structure="invalid")
            self._fail(attempt, "schema", "Неверный формат ответа модели.")
        except Exception:
            self._fail(attempt, "network", "Нет связи с моделью.")
        finally:
            attempt["duration_ms"] = (perf_counter() - start) * 1000


def select_provider():
    try:
        settings = Settings.read()
    except ValidationError:
        return OpenAIProvider()
    return DemoProvider() if settings.mode == "demo" else OpenAIProvider(settings)
