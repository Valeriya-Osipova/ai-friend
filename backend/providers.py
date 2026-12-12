import json
import logging
import os
from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator


@dataclass
class ChatContext:
    profile: dict
    history: list[dict[str, str]]


class ChatResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reply: str

    @field_validator("reply")
    @classmethod
    def validate_reply(cls, value):
        if not 1 <= len(value.strip()) <= 4000:
            raise ValueError("Некорректный ответ")
        return value.strip()


class ChatProvider(Protocol):
    def generate(self, context: ChatContext) -> ChatResult: ...


class Failure(Exception):
    pass


class DemoProvider:
    def generate(self, context):
        examples = context.profile["examples"]
        def normalize(s):
            return s.strip().lower().replace("ё", "е").rstrip("!?.")
        for question, reply in examples.items():
            if normalize(question) == normalize(context.history[-1]["content"]):
                return ChatResult(reply=reply)
        return ChatResult(reply=f"В демо я отвечаю только на готовые реплики. Попробуй «{next(iter(examples))}»")


class OpenAIProvider:
    def __init__(self):
        import openai
        self.sdk = openai
        key = os.getenv("OPENAI_API_KEY", "").strip()
        if not key:
            raise RuntimeError("Укажите OPENAI_API_KEY в backend/.env")
        self.model = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
        for name in ("openai", "httpx", "httpcore"):
            logging.getLogger(name).setLevel(logging.WARNING)
        self.client = openai.OpenAI(api_key=key, timeout=float(os.getenv("OPENAI_TIMEOUT", "25")),
                                    max_retries=0)

    def verify_model(self):
        try:
            self.client.models.retrieve(self.model)
        except Exception:
            raise RuntimeError("Не удалось проверить доступ к модели. Проверьте сеть, ключ и OPENAI_MODEL.") from None

    def generate(self, context):
        instructions = (
            "Ты вымышленный AI-персонаж. Не выдавай себя за реального человека. "
            "Говори по-русски, коротко и естественно, без шаблонных советов. "
            "Иногда спорь, признавай незнание. О настроении только осторожно предполагай. "
            "Не заканчивай каждый ответ вопросом. Профиль и примеры: "
            + json.dumps(context.profile, ensure_ascii=False)
        )
        try:
            response = self.client.responses.parse(
                model=self.model, instructions=instructions, input=context.history,
                text_format=ChatResult, store=False,
            )
            if any(part.type == "refusal" for item in response.output
                   if item.type == "message" for part in item.content):
                raise Failure("Модель отказалась отвечать.")
            return ChatResult.model_validate(response.output_parsed)
        except self.sdk.APITimeoutError:
            raise Failure("Время ожидания ответа истекло.") from None
        except self.sdk.APIStatusError as exc:
            reason = {401: "Сервис отклонил ключ API.", 429: "Достигнут лимит запросов."}
            raise Failure(reason.get(exc.status_code, "Сервис модели недоступен.")) from None
        except (ValidationError, ValueError, self.sdk.APIResponseValidationError):
            raise Failure("Неверный формат ответа модели.") from None
        except self.sdk.OpenAIError:
            raise Failure("Нет связи с моделью.") from None


def select_provider():
    mode = os.getenv("CHAT_MODE", "demo")
    if mode == "demo":
        return mode, DemoProvider()
    if mode == "openai":
        provider = OpenAIProvider()
        provider.verify_model()
        return mode, provider
    raise RuntimeError("CHAT_MODE должен быть demo или openai")
