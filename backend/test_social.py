from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock
from uuid import uuid4

from fastapi.testclient import TestClient

from life import Life
from main import create_app
from providers import DemoProvider
from test_characters import M, S, POST, client
from test_chat import payload

URL = S+"/initiative"


def advance(api):
    api.post(S+"/advance",json=dict(hours=24,request_id=str(uuid4()))).raise_for_status()


def test_limits(tmp_path,monkeypatch):
    path = tmp_path/"demo.db"
    provider = DemoProvider()
    provider.generate = Mock(wraps=provider.generate)
    with TestClient(create_app(path,provider)) as api:
        advance(api)
        assert not api.post(URL).json()
        api.put(URL,json=dict(enabled=True))
        monkeypatch.setattr(Life,"activity",lambda *_:"сплю")
        assert not api.post(URL).json()
        provider.generate.assert_not_called()
        monkeypatch.setattr(Life,"activity",lambda *_:"гуляю")
        with ThreadPoolExecutor(2) as pool:
            result = list(pool.map(lambda _:api.post(URL).json(),range(2)))
        assert sum(bool(mid) for mid in result)==1 and provider.generate.call_count==1
        assert api.get("/api/characters").json()[0]["social"]["unread"]==1
        assert not api.get(M+POST).json()
        advance(api)
        assert not api.post(URL).json()
        for i in range(3):
            api.post(S+POST,json=payload("Как дела?"))
            assert bool(api.post(URL).json()) == (i<2)
            advance(api)
    with TestClient(create_app(path,DemoProvider())) as api:
        assert not api.post(URL).json()
        assert api.get("/api/characters").json()[0]["social"]["enabled"]


def test_relationship(client):
    def level():
        return client.get("/api/characters").json()[0]["social"]["level"]
    for word in ("раз","два","три","четыре","четыре"):
        data = payload("Тема "+word)
        for _ in range(2):
            client.post(S+POST,json=data).raise_for_status()
    assert level()=="strangers"
    client.post(S+POST,json=payload("Тема пять"))
    assert level()=="acquaintances"


def test_paid_priority(tmp_path,monkeypatch):
    provider = DemoProvider()
    provider.mode = "openai"
    monkeypatch.setattr(Life,"activity",lambda *_:"гуляю")
    with TestClient(create_app(tmp_path/"demo.db",provider)) as api:
        assert api.put(URL,json=dict(enabled=True)).status_code==422
        api.put(URL,json=dict(enabled=True,paid=True))
        advance(api)
        api.post(URL).raise_for_status()
        api.post(S+POST,json=payload("Спасибо"))
        advance(api)
        assert not api.post(URL).json()


def test_due_before_story(tmp_path,monkeypatch):
    from schemas import ChatResult, MemoryCandidate

    class Planned(DemoProvider):
        def generate(self,ctx):
            if ctx.initiative:
                return super().generate(ctx)
            return ChatResult(messages=["Удачи"],memory_candidates=[MemoryCandidate(
                subject="user", category="plan", memory_key="plan", importance=80,
                value="Собеседование 2020-01-02", evidence="Собеседование 2020-01-02")])

    monkeypatch.setattr(Life,"activity",lambda *_:"гуляю")
    with TestClient(create_app(tmp_path/"plan",Planned())) as api:
        api.post(S+POST,json=payload("Собеседование 2020-01-02")).raise_for_status()
        api.put(URL,json=dict(enabled=True))
        advance(api)
        assert api.post(URL).json()
        answer = api.get(S+POST).json()[-1]
        assert "Собеседование" in answer["text"]
        url = f"{S}{POST}/{answer['id']}/explanation"
        assert "Собеседование" in str(api.get(url).json()["sections"]["Доступные воспоминания"])
        api.delete(S+"/memories").raise_for_status()
        assert "Доступные воспоминания" not in api.get(url).json()["sections"]


def test_story_is_own_experience(client, monkeypatch):
    from schemas import ChatResult
    monkeypatch.setattr(Life, "activity", lambda *_: "гуляю")
    generate = Mock(return_value=ChatResult(messages=["Есть новости"]))
    monkeypatch.setattr(DemoProvider, "generate", generate)
    for path in (S, M):
        client.put(path+"/initiative", json={"enabled": True})
        event = client.post(path+"/advance", json=dict(hours=24, request_id=str(uuid4()))).json()["events"][-1]
        assert client.post(path+"/initiative").json()
        ctx = generate.call_args.args[0]
        assert event["description"] in ctx.instructions
        assert "от первого лица" in ctx.instructions
        assert "задай один живой вопрос" not in ctx.instructions
        assert [m["role"] for m in ctx.history] == ["developer"]
        assert "произошло с тобой" in ctx.history[0]["content"]
