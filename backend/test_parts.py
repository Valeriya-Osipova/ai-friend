import re

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from catalog import load_catalog
from context import build_context
from main import create_app
from providers import DemoProvider
from schemas import ChatResult, clean_punctuation
from test_chat import payload
from test_characters import M, S, POST


@pytest.mark.parametrize("bad", [[], [" "], ["ok", ""], ["a", "b", "c", "d"],
                                 [None], ["x"*4001], [1], "abc"])
def test_invalid_parts(bad):
    with pytest.raises(ValidationError):
        ChatResult(messages=bad)


@pytest.mark.parametrize("dash", ["—", "–", "--", "---"])
def test_protected_punctuation(dash):
    raw = f'Ого {dash} как-то так. «Ого {dash} да» "да {dash} ну" -12 https://example.org/a--b?q=что-нибудь'
    assert clean_punctuation(raw) == raw.replace(f"Ого {dash} как", "Ого, как")
    for value in ("по-моему, что-нибудь", "5–10", "−20", "Кино — Группа крови", "> да — нет", "да — -12"):
        assert clean_punctuation(value) == value


def test_demo_examples():
    people, scenarios = load_catalog()
    for person in people.values():
        for answer in person.dialogues.values():
            assert not re.search(r"[—–]|--|\(а\)", " ".join(answer))
        ctx = build_context(person, scenarios, person.initial_state.model_dump(), [],
                            "Тяжёлый день на работе. Сил нет", 12000)
        assert person.dialogues["tired"][0] in ctx.instructions
        assert person.dialogues["job"][0] not in ctx.instructions
    assert people["sofia"].dialogues["play"] != people["sofia"].dialogues["fan"]


def test_parts_restart_retry_pagination(tmp_path):
    path = tmp_path / "chat.db"
    item = payload("Как думаешь, у меня получится найти новую работу?")
    with TestClient(create_app(path, DemoProvider())) as client:
        pair = client.post(M+POST, json=item).json()
        parts = pair[1]["parts"]
        assert len(parts) == 3 and "\n".join(parts) == pair[1]["text"]
        assert client.post(S+POST, json=item).json()[1]["parts"] != parts
    with TestClient(create_app(path, DemoProvider())) as client:
        assert client.post(M+POST, json=item).json() == pair
        assert client.get(M+POST+"?limit=1").json() == pair[1:]
        assert client.get(M+POST+"?before=2").json() == pair[:1]
        assert client.get(M+POST).json() == pair
        assert client.get("/api/usage").json() == []
