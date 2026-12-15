from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace as Obj
from unittest.mock import Mock
from uuid import uuid4

import httpx
import openai
import pytest
from fastapi.testclient import TestClient

from main import create_app
from providers import DemoProvider, OpenAIProvider, ChatResult

URL = "/api/messages"


def payload(text="Как прошла съемка?"):
    return dict(text=text, client_message_id=str(uuid4()))


def test_restart(tmp_path):
    path = tmp_path / "test.db"
    data = payload()
    with TestClient(create_app(path, DemoProvider())) as client:
        for text in [" ", "", "я"*4001]:
            assert client.post(URL, json=payload(text)).status_code == 422
        pair = client.post(URL, json=data).json()
        assert "конфетти" in pair[1]["text"]
    with TestClient(create_app(path, DemoProvider())) as client:
        assert client.get(URL).json() == pair == client.post(URL, json=data).json()
        assert client.get(URL + "?before=2&limit=1").json() == pair[:1]
        assert client.post(URL, json=data | {"text": "новый"}).status_code == 409


def test_parallel(tmp_path):
    started, release = Event(), Event()
    def generate(ctx):
        started.set()
        release.wait(5)
        return ChatResult(messages=["Да"])
    data = payload()
    with TestClient(create_app(tmp_path/"x", Obj(generate=generate))) as client, ThreadPoolExecutor() as pool:
        future = pool.submit(client.post, URL, json=data)
        assert started.wait(5)
        assert client.get(URL).json()[0]["status"] == "pending"
        assert client.get("/api/characters/sofia/life").status_code == 200
        assert client.post("/api/characters/sofia/advance",
                           json=dict(hours=1,request_id=str(uuid4()))).status_code == 409
        assert client.post(URL, json=data).status_code == 409
        release.set()
        assert future.result().status_code == 200


@pytest.mark.parametrize("error,reason", [(401,"ключ"),(429,"лимит"),(503,"недоступен"),
    ("timeout","истекло"),("refusal","отказалась"),("schema","формат")])
def test_adapter(tmp_path, monkeypatch, error, reason):
    from test_integration import analysis
    monkeypatch.setenv("CHAT_MODE", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "dummy")
    provider = OpenAIProvider()
    request = httpx.Request("POST", "https://example.invalid")
    parse = Mock()
    provider.client = Obj(responses=Obj(parse=parse))
    if isinstance(error, int):
        parse.side_effect = openai.APIStatusError("hidden", response=httpx.Response(error, request=request), body=None)
    elif error == "timeout":
        parse.side_effect = openai.APITimeoutError(request=request)
    else:
        parse.return_value = Obj(output=[Obj(type="message", content=[Obj(type=error)])], output_parsed={"messages": [""]})
    with TestClient(create_app(tmp_path/"x", provider)) as client:
        data = payload()
        response = client.post(URL, json=data)
        assert response.status_code == 502 and reason in response.json()["detail"]
        assert client.get(URL).json()[0]["status"] == "failed"
        parse.side_effect = None
        parse.side_effect = lambda **kw: Obj(output=[],output_parsed=analysis()
            if kw["text_format"].__name__=="Analysis" else dict(messages=["Да"],news_id=None))
        assert len(client.post(URL, json=data).json()) == len(client.get(URL).json()) == 2
        for i in range(7):
            client.post(URL, json=payload(str(i)))
        args = parse.call_args.kwargs
        assert args["store"] is False
        assert [x["content"] for x in args["input"]] == ["Да","1","Да","2","Да","3","Да","4","Да","5","Да","6"]
