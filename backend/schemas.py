import logging
import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class Send(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=4000)
    client_message_id: UUID
    news_id: int | None = Field(default=None, gt=0)


Subject = Literal["user", "character", "shared", "third_party"]
Category = Literal["personal", "career", "interest", "preference", "relationship",
                   "event", "plan", "emotional_event", "shared_memory", "promise"]


class MemoryCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    subject: Subject
    category: Category
    memory_key: str = Field(min_length=1, max_length=80)
    value: str = Field(min_length=1, max_length=300)
    importance: int = Field(ge=0, le=100)
    evidence: str = Field(min_length=1, max_length=400)


class MemoryEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    value: str = Field(min_length=1, max_length=300)


Kind = Literal["neutral", "compliment", "support", "friendly_joke", "interest", "gratitude", "constructive_criticism", "insult", "conflict", "reconciliation", "good_news", "user_distress", "encouragement"]


class Signal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    type: Kind
    intensity: Literal["low", "medium", "high"]
    evidence: str = Field(max_length=160)


class AdaptationSignal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    parameter: Literal["length","initiative","questions","emoji","humor","topic"]
    action: Literal["increase","decrease","interest","once"]
    evidence: str = Field(min_length=1, max_length=180)


class ChatResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messages: list[str] = Field(min_length=1, max_length=3)

    emotional_signal: Signal = Field(default_factory=lambda: Signal(type="neutral", intensity="low", evidence=""))

    @field_validator("emotional_signal", mode="before")
    @classmethod
    def validate_signal(cls, value):
        try:
            return Signal.model_validate(value)
        except ValidationError:
            return Signal(type="neutral", intensity="low", evidence="")

    news_id: int | None = Field(default_factory=lambda: None, strict=True)

    memory_candidates: list[MemoryCandidate] = Field(default_factory=list, max_length=5)
    adaptation_signals: list[AdaptationSignal] = Field(default_factory=list, max_length=6)

    @field_validator("adaptation_signals", mode="before")
    @classmethod
    def valid_signals(cls, values):
        accepted = []
        if isinstance(values, list):
            for value in values[:6]:
                try:
                    accepted.append(AdaptationSignal.model_validate(value))
                except ValidationError:
                    continue
        return accepted

    @field_validator("memory_candidates", mode="before")
    @classmethod
    def validate_candidates(cls, values):
        if not isinstance(values, list):
            return []
        valid = []
        for raw in values[:5]:
            try:
                valid.append(MemoryCandidate.model_validate(raw))
            except ValidationError:
                continue
        return valid

    @field_validator("messages")
    @classmethod
    def validate_messages(cls, values):
        parts = [value.strip() for value in values]
        if not all(parts) or len("\n".join(parts)) > 4000:
            raise ValueError("Некорректный ответ")
        return parts


# Leave quoted material, links, numeric ranges and ambiguous syntax intact.
_PROTECTED = re.compile(
    r"""(?:\b[\w+.-]+://|www\.)\S+|\b[\w.-]+\.[a-zA-Z]{2,}/\S*|«[^»]*»|„[^“]*“|“[^”]*”|"[^"]*"|'[^']*'"""
    r"|(?m:^[ \t]*>[^\n]*)"
)
_DASH = re.compile(r"[—–]|-{2,}")
_REACTION = re.compile(
    r"(?im)^(ахах|ого|ооо|блин|да|нет|ой|эх|ну|слушай|кстати|привет)[ \t]+(?:[—–]|-{2,})[ \t]+(?=[а-яё])"
)


def _prose(text: str) -> str:
    text = _REACTION.sub(r"\1, ", text)
    # Только границы русских фраз. Не трогаем диапазоны, названия и дефисы.
    text = re.sub(r"\b(я|ты|он|она|мы|вы|они) +[—–] +(?=[а-яё])", r"\1 ", text, flags=re.I)
    return re.sub(r"(?<=[а-яё]) *[—–] *(?=[а-яё])", ", ", text)


def clean_punctuation(text: str) -> str:
    if not _DASH.search(text):
        return text
    result = []
    start = 0
    for match in _PROTECTED.finditer(text):
        result.append(_prose(text[start:match.start()]))
        result.append(match.group())
        start = match.end()
    result.append(_prose(text[start:]))
    cleaned = "".join(result)
    if _DASH.search(_PROTECTED.sub("", cleaned)):
        # A blind substitution can reverse meaning. Never log the message.
        logging.getLogger(__name__).debug("Сохранена неоднозначная пунктуация ответа")
    return cleaned
