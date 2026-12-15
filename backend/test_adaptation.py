from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from catalog import load_catalog
from main import create_app
from providers import DemoProvider
from schemas import ChatResult
from test_characters import M, S, POST, client
from test_chat import payload

A = "/adaptation"


def ask(api, text, key=S):
    response = api.post(key+POST, json=payload(text))
    assert response.status_code == 200
    return response.json()[1]


def preferences(api, key=S):
    return api.get(key+A).json()["values"]


@pytest.mark.parametrize("text,parameter,delta", [
    ("Отвечай покороче", "length", -.2),
    ("Поменьше эмодзи", "emoji", -.2),
    ("Можешь чаще писать первым?", "initiative", .15),
    ("Не задавай столько вопросов", "questions", -.2),
    ("Шути чаще", "humor", .2),
    ("Давай больше обсуждать футбол", "футбол", .2),
    ("Не хочу обсуждать политику", "политика", -.2),
    ("Я люблю футбол", "футбол", .03),
])
def test_request(client,text,parameter,delta):
    before = preferences(client)
    other = preferences(client,M)
    data = payload(text)
    for _ in range(2):
        client.post(S+POST,json=data).raise_for_status()
    assert preferences(client)[parameter] == pytest.approx(before[parameter]+delta)
    assert preferences(client,M)==other
    assert not client.get("/api/characters").json()[0]["social"]["enabled"]


def test_limits_and_once(client):
    initial = preferences(client,M)
    ask(client,"В этот раз отвечай покороче",M)
    assert preferences(client,M)==initial
    for _ in range(5):
        ask(client,"Отвечай покороче",M)
    assert preferences(client,M)["length"]==.15
    client.patch(M+A,json={"parameter":"emoji","value":1}).raise_for_status()
    assert preferences(client,M)["emoji"]==.4


def test_rating(client,monkeypatch):
    monkeypatch.setattr(DemoProvider,"generate",lambda *_:ChatResult(messages=["Футбол","Играешь?"]))
    answer = ask(client,"Привет")
    endpoint = S+A+"/"+str(answer["id"])
    initial = preferences(client)
    assert client.put(M+A+"/"+str(answer["id"]),json={"rating":1}).status_code==404
    assert len(answer["parts"])==2
    for _ in range(2):
        client.put(endpoint,json={"rating":1}).raise_for_status()
    assert preferences(client)["футбол"]==.6
    client.put(endpoint,json={"rating":-1,"reason":"long"}).raise_for_status()
    assert preferences(client)==initial | {"length":.55}
    client.put(endpoint,json={"rating":-1}).raise_for_status()
    assert preferences(client)==initial
    client.put(endpoint,json={"rating":-1,"reason":"topic"}).raise_for_status()
    assert preferences(client)["футбол"]==.4
    client.put(endpoint,json={"rating":0}).raise_for_status()
    assert preferences(client)==initial
    assert client.get(S+A).json()["votes"]=={}


def test_replay_at_limit(client):
    answer = ask(client,"Привет")
    url = S+A+"/"+str(answer["id"])
    client.patch(S+A,json={"parameter":"length","value":.32}).raise_for_status()
    client.put(url,json={"rating":-1,"reason":"long"}).raise_for_status()
    assert preferences(client)["length"]==.3
    client.patch(S+A,json={"parameter":"length","value":.8}).raise_for_status()
    client.put(url,json={"rating":0}).raise_for_status()
    assert preferences(client)["length"]==.8


def test_repeated_ratings_and_reasons(client):
    profile = client.get(S).json()
    initial = preferences(client,M)
    for _ in range(6):
        answer = ask(client,"Привет")
        url = S+A+"/"+str(answer["id"])
        client.put(url,json={"rating":-1,"reason":"long"}).raise_for_status()
    assert preferences(client)["length"] == .30
    settings = client.get(S+A).json()
    assert settings["history"][0]["reason"] == settings["reasons"]["long"]
    client.put(url,json={"rating":-1,"reason":"questions"}).raise_for_status()
    assert client.get(S).json()["traits"] == profile["traits"]
    assert preferences(client,M)==initial


def test_replace_reason(client):
    mid = ask(client,"Привет")["id"]
    url = S+A+"/"+str(mid)
    for reason in ("long","questions"):
        client.put(url,json={"rating":-1,"reason":reason}).raise_for_status()
    changes = client.get(S+A).json()["history"][:2]
    restored = next(item for item in changes if item["parameter"]=="length")
    assert restored["reason"]=="Предыдущая оценка заменена"
    assert restored["current"]==.65


def test_context_and_validation(client,monkeypatch):
    mock = Mock(return_value=ChatResult(messages=["Ладно"],adaptation_signals=[
        dict(parameter="length",action="decrease",evidence="Отвечай покороче"),
        dict(parameter="humor",action="increase",evidence="Шути чаще"),
        dict(parameter="initiative",action="increase",evidence="Отвечай покороче",value=1)]))
    monkeypatch.setattr(DemoProvider,"generate",mock)
    ask(client,"Отвечай покороче")
    ask(client,"Привет")
    assert mock.call_count==2
    assert "Длина ответов 0.45" in mock.call_args.args[0].instructions
    assert preferences(client)["humor"]==.55
    assert preferences(client)["initiative"]==.85


def test_restart_reset(tmp_path):
    path = tmp_path/"chat.db"
    original = load_catalog()[0]["sofia"].model_dump()
    question = "Расскажи о себе"
    with TestClient(create_app(path,DemoProvider())) as api:
        initial = preferences(api)
        ask(api,"Мою собаку зовут Луна")
        before = ask(api,question)
        ask(api,"Отвечай покороче")
        api.put(S+A+"/"+str(before["id"]),json={"rating":-1,"reason":"questions"}).raise_for_status()
        assert len(ask(api,question)["text"]) < len(before["text"])
    with TestClient(create_app(path,DemoProvider())) as api:
        assert preferences(api)["length"]==.45
        assert api.get(S+A).json()["votes"]
        def snapshot():
            return [api.get(S+p).json() for p in (POST,"/state","/memories","/emotion-events")] + [
                api.get(S+"/life").json()["events"],api.get("/api/characters").json()[0]["social"]]
        saved = snapshot()
        api.delete(S+A).raise_for_status()
        assert snapshot()==saved
    with TestClient(create_app(path,DemoProvider())) as api:
        assert preferences(api)==initial
        assert not api.get(S+A).json()["votes"]
        assert ask(api,question)["text"]==before["text"]
    assert load_catalog()[0]["sofia"].model_dump()==original
