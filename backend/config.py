import os
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values
from pydantic import BaseModel, Field, SecretStr

ROOT = Path(__file__).parent


def environment():
    return {**dotenv_values(ROOT / ".env", interpolate=False),
            **dotenv_values(ROOT.parent / ".env", interpolate=False), **os.environ}


class Settings(BaseModel):
    mode: Literal["demo", "openai"] = "demo"
    key: SecretStr = SecretStr("")
    model: str = Field(default="gpt-4.1-mini", pattern=r"^[a-zA-Z0-9._:-]{1,160}$")
    timeout: float = Field(default=25, gt=0, allow_inf_nan=False)
    max_tokens: int = Field(default=300, ge=16)
    analysis_tokens: int = Field(default=900, ge=128)
    diagnostics: bool = False

    @classmethod
    def read(cls):
        env = environment()
        key = (env.get("OPENAI_API_KEY") or "").strip()
        mode = env.get("CHAT_MODE", "demo")
        if mode == "demo":
            return cls()
        return cls(mode=mode, key=key,
                   analysis_tokens=env.get("OPENAI_ANALYSIS_TOKENS", "900"),
                   diagnostics=env.get("SIGNAL_DIAGNOSTICS", "false"),
                   model=env.get("OPENAI_MODEL", "gpt-4.1-mini"),
                   timeout=env.get("OPENAI_TIMEOUT", "25"),
                   max_tokens=env.get("OPENAI_MAX_OUTPUT_TOKENS", "300"))


def context_budget():
    env = environment()
    return max(8000, int(env.get("CONTEXT_MAX_CHARS", "12000")))


class MemorySettings(BaseModel):
    candidates: int = Field(default=5, ge=1, le=5)
    limit: int = Field(default=6, ge=1, le=20)
    chars: int = Field(default=1200, ge=100, le=5000)
    threshold: float = Field(default=0.25, gt=0, le=1)

    @classmethod
    def read(cls):
        env = environment()
        return cls(**{k: env["MEMORY_" + k.upper()] for k in cls.model_fields
                      if "MEMORY_" + k.upper() in env})
