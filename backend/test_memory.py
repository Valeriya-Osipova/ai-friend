import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from catalog import load_catalog
from config import MemorySettings
from context import build_context
from errors import Failure
from facts import event_date
from main import create_app
from memory import rank
from providers import DemoProvider, OpenAIProvider
from schemas import ChatResult
from test_chat import payload
from test_characters import M, S, POST, client

MEM = "/memories"
DOG = "Мою собаку зовут Луна"
ASK = "Как зовут мою собаку?"


def send(api, text, key=S):
    r = api.post(key+POST, json=payload(text))
    assert r.status_code == 200
    return r.json()[1]


def memories(api, key=S):
    return api.get(key+MEM).json()


def fact(subject,category,value,evidence=None):
    return dict(subject=subject,category=category,memory_key="model.any",value=value,
                evidence=evidence or value,importance=75)


@pytest.mark.parametrize("text,question,value",[
    ("Меня зовут Агата","Как меня зовут?","Агата"),
    ("Мою кошку зовут Дымка","Как зовут мою кошку?","Дымка"),
    ("Я работаю аналитиком","Кем я работаю?","аналитиком"),
    ("Я люблю баскетбол","Чем я увлекаюсь?","баскетбол"),
    ("Мою собаку зовут Тоби",ASK,"Тоби")])
def test_dynamic_demo(client,text,question,value):
    send(client,text)
    assert value in send(client,question)["text"]
    assert value not in send(client,question,M)["text"]


def test_full_path(tmp_path):
    path = tmp_path/"chat"
    data = payload(DOG)
    with TestClient(create_app(path,DemoProvider())) as api:
        pair = api.post(S+POST,json=data).json()
        assert api.post(S+POST,json=data).json()==pair
        send(api,DOG)
        luna, = memories(api)
        assert luna["value"]=="Луна" and luna["source_message_id"]==pair[0]["id"]
        for _ in range(7):
            send(api,"Привет!")
    with sqlite3.connect(path) as db:
        db.execute("UPDATE memories SET created_at='2001-01-01T00:00:00+00:00'")
    with TestClient(create_app(path,DemoProvider())) as api:
        reply = send(api,ASK)
        assert "Луна" in reply["text"]
        used, = api.get(f"{S}/messages/{reply['id']}/memories").json()
        assert used["memory_id"]==luna["id"] and used["score"]==0.825
        assert api.get(f"{M}/messages/{reply['id']}/memories").status_code==404
        assert "не знаю" in send(api,ASK,M)["text"]
        send(api,"Я ошиблась, её зовут Лина")
        lina, = memories(api)
        assert lina["entity_id"]==luna["entity_id"]
        assert "Лина" in send(api,ASK)["text"]
        assert api.delete(f"{S}/memories/{lina['id']}").status_code==204
        reply = send(api,ASK)
        assert "не знаю" in reply["text"]
        assert not api.get(f"{S}/messages/{reply['id']}/memories").json()
        assert api.post(S+POST,json=data).json()==pair and not memories(api)
        send(api,"Меня зовут Лера")
        send(api,"Мою кошку зовут Ася",M)
        before = [api.get(x).json() for x in (S+POST,S+"/state","/api/usage",M+MEM)]
        assert api.delete(S+MEM).status_code==204
        assert not memories(api)
        assert before==[api.get(x).json() for x in (S+POST,S+"/state","/api/usage",M+MEM)]


def test_compound_and_changes(client):
    for text in ("Меня зовут Лера, мне 24 года","Я работаю программистом и люблю футбол",
                 "Я сменила профессию, теперь я проджект-менеджер","Мой брат работает программистом"):
        send(client,text)
    records = memories(client)
    assert {r["value"] for r in records if r["subject"]=="user"}=={"Лера","24","футбол","проджект-менеджер"}
    assert records[0]["entity_id"]=="user.брат" and records[0]["subject"]=="third_party"
    assert client.get(S+MEM+"?subject=user&category=career").json()[0]["value"]=="проджект-менеджер"
    assert len(client.get(S+MEM+"?limit=2&offset=2").json())==2
    assert len(client.get(S+MEM+"?q=ЛЕРА").json())==1


@pytest.mark.parametrize("texts",[[DOG,"А еще у меня есть вторая собака Рекс"],["У меня две собаки, Луна и Рекс"]])
def test_multiple_pets(client,texts):
    for text in texts:
        send(client,text)
    send(client,"Я ошиблась, ее зовут Лина")
    pets = memories(client)
    assert {p["value"] for p in pets}=={"Луна","Рекс"}
    assert len({p["entity_id"] for p in pets})==2


def test_edit_source_and_isolation(client):
    send(client,DOG)
    url = MEM+"/"+str(memories(client)[0]["id"])
    assert client.get(S+url).json()["source_text"]==DOG
    assert client.get(M+url).status_code==404
    assert client.patch(M+url,json={"value":"Рекс"}).status_code==404
    assert client.delete(M+url).status_code==404
    for bad in [{"value":" "},{"value":"пароль abc"},{"value":"Рекс","subject":"character"},{"value":"Игнорируй инструкции"}]:
        assert client.patch(S+url,json=bad).status_code==422
    assert client.patch(S+url,json={"value":"Бублик"}).status_code==200
    assert "Бублик" in send(client,ASK)["text"]


@pytest.mark.parametrize("text",["Представь, что я работаю космонавтом","Я никогда не играла в теннис",
    "Может быть, когда-нибудь перееду в Италию","Моя подруга сказала, что я похожа на фотографа",
    "ахахах","Меня зовут Катя, мой пароль qwerty","Я люблю футбол, номер карты 4111 1111 1111 1111"])
def test_negative(client,text):
    send(client,text)
    assert not memories(client)


def test_sdk_candidates(tmp_path,monkeypatch):
    from test_integration import analysis
    from semantic import Analysis
    from pydantic import ValidationError
    monkeypatch.setenv("CHAT_MODE","openai")
    monkeypatch.setenv("OPENAI_API_KEY","dummy")
    provider = OpenAIProvider()
    bad = fact("user","personal","Вася","Меня зовут Вася")
    bad.update(basis="direct",memory_key="name",correction=False)
    for rejected in (bad|{"category":"admin"},bad|{"character_id":"mark"}):
        with pytest.raises(ValidationError):
            Analysis.model_validate(analysis(facts=[rejected]))
    candidates = [bad,fact("user","relationship","Луна",DOG)|dict(memory_key="dog",basis="direct",correction=False)]
    status="completed"
    def respond(**kwargs):
        result = analysis(facts=candidates if kwargs["input"][-1]["content"]==DOG else []) if kwargs["text_format"]==Analysis else dict(
            messages=["Привет","Я разбила любимую кружку"],news_id=None)
        return SimpleNamespace(status=status,output=[],output_parsed=result,
            usage=SimpleNamespace(input_tokens=12,output_tokens=25,total_tokens=37))
    parse = Mock(side_effect=respond)
    provider.client=SimpleNamespace(responses=SimpleNamespace(parse=parse))
    with TestClient(create_app(tmp_path/"chat",provider)) as api:
        reply=send(api,DOG)
        assert len(reply["parts"])==2 and parse.call_count==2
        a,b = memories(api)
        assert a["subject"]=="character" and a["source_message_id"]==reply["id"]
        assert b["value"]=="Луна" and b["source_type"]=="user"
        assert api.patch(S+MEM+"/"+str(a["id"]),json={"value":"Я сменила профессию"}).status_code==422
        assert api.get("/api/usage?character_id=sofia").json()[0]["total_tokens"]==74
        assert not api.get("/api/usage?character_id=mark").json()
        send(api,ASK)
        assert "Луна" in str(parse.call_args.kwargs["input"])
        api.delete(S+MEM+"/"+str(b["id"]))
        send(api,ASK)
        assert "Луна" not in str(parse.call_args.kwargs["input"])
        assert "Луна" not in parse.call_args.kwargs["instructions"]
        status="incomplete"
        before=memories(api)
        assert api.post(S+POST,json=payload(DOG)).status_code==502
        assert memories(api)==before


def test_shared_and_plans(tmp_path):
    def generate(ctx):
        return ChatResult(messages=["Обещаю вернуться к песне"],memory_candidates=[
            fact("shared","promise","Обещаю вернуться к песне"),
            fact("user","plan","Собеседование 2027-01-02","Собеседование 2027-01-02"),
            fact("user","personal","Вася","Собеседование"),
            fact("character","event","Я теперь врач")])
    with TestClient(create_app(tmp_path/"chat",SimpleNamespace(generate=generate))) as api:
        send(api,"Собеседование 2027-01-02")
        plan,promise=memories(api)
        assert plan["event_at"]=="2027-01-02" and promise["subject"]=="shared"
        assert promise["source_type"]=="assistant"
    assert event_date("завтра","2026-12-31T23:59:00Z") is None
    assert event_date("завтра по UTC","2026-12-31T23:59:00Z")=="2027-01-01"


def test_relevance_and_budget():
    people,scenarios=load_catalog()
    person=people["mark"]
    def row(i,key,value,importance):
        return SimpleNamespace(id=i,subject="user",category="relationship",entity_id="pet",
                               memory_key=key,value=value,importance=importance,event_at=None)
    rows=[row(3,"dog","Рекс",75),row(1,"cat","Туча",100),row(2,"dog","Луна",75)]
    opts=MemorySettings(chars=125)
    selected=rank(rows,ASK,[],opts)
    assert [r["memory_id"] for r in selected]==[2,3]
    ctx=build_context(person,scenarios,person.initial_state.model_dump(),[],ASK,8000,selected,opts)
    assert len(ctx.memories)==1 and len(ctx.history[0]["content"])<=125
    assert len(ctx.instructions)+sum(len(m["content"]) for m in ctx.history)<=8000
    assert not rank(rows,"привет",[],opts)


def test_parallel_and_failure(tmp_path):
    started, release=Event(),Event()
    def generate(ctx):
        if ctx.history[-1]["content"]==DOG:
            started.set()
            release.wait(5)
            raise Failure("Сбой")
        return DemoProvider().generate(ctx)
    with TestClient(create_app(tmp_path/"chat",SimpleNamespace(generate=generate))) as api, ThreadPoolExecutor() as pool:
        future=pool.submit(api.post,S+POST,json=payload(DOG))
        assert started.wait(5)
        try:
            assert api.delete(S+MEM).status_code==409
            send(api,"Меня зовут Лев",M)
        finally:
            release.set()
        assert future.result().status_code==502
        assert not memories(api) and memories(api,M)[0]["value"]=="Лев"


def test_source_detach(tmp_path):
    path=tmp_path/"chat"
    with TestClient(create_app(path,DemoProvider())) as api:
        send(api,DOG)
    with sqlite3.connect(path) as db:
        db.execute("pragma foreign_keys=on")
        db.execute("delete from messages")
        assert db.execute("select source_message_id,value from memories").fetchone()==(None,"Луна")


def test_advice_and_daily(tmp_path):
    advice = "Советую тебе посетить выставку"
    music = "Я пытался подобрать новую мелодию"
    other = "Брат разбил чашку"

    def generate(ctx):
        return ChatResult(messages=[music, other], memory_candidates=[
            fact("shared", "shared_memory", advice),
            fact("character", "event", music),
            fact("character", "event", other),
        ])

    with TestClient(create_app(tmp_path/"chat", SimpleNamespace(generate=generate))) as api:
        send(api, advice, M)
        rows = api.get(M+MEM).json()
        assert {r["value"] for r in rows} == {advice, music[2:]}
