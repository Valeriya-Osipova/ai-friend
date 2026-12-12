import logging
from datetime import datetime, timezone
from time import perf_counter
from typing import Protocol

from pydantic import ValidationError

from config import Settings
from context import ChatContext
from errors import Failure
from schemas import ChatResult


class ChatProvider(Protocol):
    mode: str
    state: str
    detail: str
    attempt: dict | None

    def generate(self, context: ChatContext) -> ChatResult: ...


class DemoProvider:
    mode = "demo"
    state = "demo"
    detail = "Демо без нейросети"
    attempt = None

    def generate(self, context):
        examples = context.profile["examples"]
        def normalize(s):
            return s.strip().lower().replace("ё", "е").rstrip("!?.")
        for question, reply in examples.items():
            if normalize(question) == normalize(context.history[-1]["content"]):
                return ChatResult(reply=reply)
        return ChatResult(reply=f"В демо я отвечаю только на готовые реплики. Попробуй «{next(iter(examples))}»")


class OpenAIProvider:
    mode = "openai"

    def __init__(self, settings=None):
        import openai
        self.sdk = openai
        self.client = None
        self.state = "configuration_error"
        self.detail = "Проверьте CHAT_MODE, модель, таймаут и лимит токенов в backend/.env."
        self.attempt = None
        try:
            self.settings = settings or Settings.read()
            key = self.settings.key.get_secret_value()
            if not key:
                self.detail = "Укажите OPENAI_API_KEY в backend/.env."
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

    def _fail(self, status, message, state="connection_error"):
        self.attempt["status"] = status
        self.state, self.detail = state, message
        raise Failure(message) from None

    def _status_error(self, exc):
        code = exc.status_code
        if code == 401:
            self._fail("auth", "Сервис отклонил ключ API.", "configuration_error")
        if code == 429:
            if "insufficient_quota" in (exc.code, exc.type):
                self._fail("quota", "Квота OpenAI исчерпана. Проверьте баланс и бюджет проекта.")
            self._fail("rate_limit", "Достигнут лимит запросов. Попробуйте позже.")
        if code in (403, 404) or exc.code == "model_not_found":
            self._fail("unavailable", "Нет доступа к модели или проекту. Проверьте OPENAI_MODEL и права.", "configuration_error")
        if code == 400:
            self._fail("parameters", "Проверьте модель и поддержку параметров запроса.", "configuration_error")
        self._fail("api_error", "Сервис модели недоступен.")

    def generate(self, context):
        self.attempt = None
        if self.client is None:
            raise Failure(self.detail)
        self.attempt = dict(provider=self.mode, model=self.settings.model,
                            created_at=datetime.now(timezone.utc).isoformat(), status="error")
        start = perf_counter()
        try:
            response = self.client.responses.parse(
                model=self.settings.model, instructions=context.instructions,
                input=context.history, text_format=ChatResult,
                max_output_tokens=self.settings.max_tokens, store=False,
            )
            usage = getattr(response, "usage", None)
            for field in ("input_tokens", "output_tokens", "total_tokens"):
                value = getattr(usage, field, None)
                if type(value) is int and value >= 0:
                    self.attempt[field] = value
            if getattr(response, "status", "completed") != "completed":
                self._fail("incomplete", "Ответ не завершён. Проверьте лимит выходных токенов.")
            if any(part.type == "refusal" for item in response.output
                   if item.type == "message" for part in item.content):
                self._fail("refusal", "Модель отказалась отвечать.", "connected")
            result = ChatResult.model_validate(response.output_parsed)
            self.attempt["status"] = "success"
            self.state, self.detail = "connected", "OpenAI успешно ответил."
            return result
        except Failure:
            raise
        except self.sdk.APITimeoutError:
            self._fail("timeout", "Время ожидания ответа истекло.")
        except self.sdk.APIStatusError as exc:
            self._status_error(exc)
        except (ValidationError, ValueError, self.sdk.APIResponseValidationError):
            self._fail("schema", "Неверный формат ответа модели.")
        except Exception:
            self._fail("network", "Нет связи с моделью.")
        finally:
            self.attempt["duration_ms"] = (perf_counter() - start) * 1000


def select_provider():
    try:
        settings = Settings.read()
    except ValidationError:
        return OpenAIProvider()
    return DemoProvider() if settings.mode == "demo" else OpenAIProvider(settings)
