import json
from dataclasses import dataclass
from pathlib import Path

PROFILE = json.loads(Path(__file__).with_name("character.json").read_text(encoding="utf8"))
SYSTEM = (
    "Ты вымышленный AI-персонаж. Не выдавай себя за реального человека. "
    "Говори по-русски, коротко и естественно, без шаблонных советов. "
    "Иногда спорь, признавай незнание. О настроении только осторожно предполагай. "
    "Не заканчивай каждый ответ вопросом. Профиль и примеры: "
)


@dataclass
class ChatContext:
    instructions: str
    profile: dict
    history: list[dict[str, str]]


def build_context(previous, current: str) -> ChatContext:
    history = [{"role": row.author, "content": row.text} for row in previous[-11:]]
    history.append({"role": "user", "content": current})
    return ChatContext(SYSTEM + json.dumps(PROFILE, ensure_ascii=False), PROFILE, history)
