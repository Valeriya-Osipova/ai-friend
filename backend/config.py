import os
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values
from pydantic import BaseModel, Field, SecretStr

ROOT = Path(__file__).parent


class Settings(BaseModel):
    mode: Literal["demo", "openai"] = "demo"
    key: SecretStr = SecretStr("")
    model: str = Field(default="gpt-4.1-mini", pattern=r"^[a-zA-Z0-9._:-]{1,160}$")
    timeout: float = Field(default=25, gt=0, allow_inf_nan=False)
    max_tokens: int = Field(default=300, ge=16)

    @classmethod
    def read(cls):
        env = {**dotenv_values(ROOT / ".env", interpolate=False), **os.environ}
        if env.get("CHAT_MODE", "demo") == "demo":
            return cls()
        return cls(mode=env.get("CHAT_MODE", "demo"),
                   key=(env.get("OPENAI_API_KEY") or "").strip(),
                   model=env.get("OPENAI_MODEL", "gpt-4.1-mini"),
                   timeout=env.get("OPENAI_TIMEOUT", "25"),
                   max_tokens=env.get("OPENAI_MAX_OUTPUT_TOKENS", "300"))


def context_budget():
    env = {**dotenv_values(ROOT / ".env", interpolate=False), **os.environ}
    return max(8000, int(env.get("CONTEXT_MAX_CHARS", "12000")))
