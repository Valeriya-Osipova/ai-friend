from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Send(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=4000)
    client_message_id: UUID


class ChatResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reply: str

    @field_validator("reply")
    @classmethod
    def validate_reply(cls, value):
        if not 1 <= len(value.strip()) <= 4000:
            raise ValueError("Некорректный ответ")
        return value.strip()


