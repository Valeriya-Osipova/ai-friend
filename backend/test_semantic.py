"""Обмен с SDK через MockTransport. Все базы и примеры синтетические."""
import json
import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient

from main import create_app
from test_chat import payload
from test_integration import analysis, analyzing, offline, response_json

BASE = "/api/characters/sofia"
URL = BASE+"/messages"


def fact(key,value,quote,basis="direct",correction=False):
    return dict(subject="user",category="personal",memory_key=key,value=value,
                evidence=quote,basis=basis,importance=75,correction=correction)


def emotion(quote,target="character",kind="insult"):
    return dict(type=kind,target=target,evidence=quote,intensity="medium")


def deliver(client,offline,text,result,reply="Ясно"):
    offline.side_effect=[response_json(result),response_json(dict(messages=[reply],news_id=None))]
    r=client.post(URL,json=payload(text))
    assert r.status_code==200,r.text
    return json.loads(offline.call_args.args[0].content),r.json()[1]["id"]


def test_contextual_facts(tmp_path,offline):
    with TestClient(create_app(tmp_path/"qa")) as api:
        deliver(api,offline,"Я Ника, работаю в Омске",analysis(facts=[
            fact("name","Ника","Я Ника"),fact("work_city","Омске","работаю в Омске")]))
        deliver(api,offline,"Рисую за деньги",analysis(facts=[
            fact("job","рисую на заказ","Рисую за деньги")]),"Давно рисуешь?")
        deliver(api,offline,"Примерно 9 лет",analysis(facts=[
            fact("experience","рисование около 9 лет","Примерно 9 лет","answer")]),"За кого болеешь?")
        req=json.loads(offline.call_args_list[-2].args[0].content)
        assert req["input"][-2]==dict(role="assistant",content="Давно рисуешь?")
        deliver(api,offline,"За Урал и Рубин",analysis(facts=[
            fact("team",v,v,"answer") for v in ("Урал","Рубин")]))
        deliver(api,offline,"Я не в Перми, а в Туле",analysis(facts=[
            fact("location","Перми","Перми"),fact("location","Тула","в Туле"),
            fact("city","Тула","в Туле")]))
        assert [(r["memory_key"],r["value"]) for r in api.get(BASE+"/memories").json()
                if r["memory_key"] in ("location","city")]==[("location","Тула")]
        deliver(api,offline,"Теперь в Орле",analysis(facts=[
            fact("location","Орле","в Орле",correction=True)]))
        deliver(api,offline,"Подруга сказала: я Ира",analysis(facts=[
            fact("name","Ира","я Ира",correction=True)]))
        rows=api.get(BASE+"/memories").json()
        assert {r["value"] for r in rows}=={"Ника","Омске","рисую на заказ","рисование около 9 лет","Урал","Рубин","Орле"}
        assert not api.get("/api/characters/mark/memories").json()
        req,mid=deliver(api,offline,"Какой у меня стаж?",analysis(intent="memory",recall=["experience"]))
        assert "рисование около 9 лет" in str(req["input"])
        assert "рисование около 9 лет" in str(api.get(f"{URL}/{mid}/explanation").json())


@pytest.mark.parametrize("text,parameter,action,expected",[
    ("распиши побогаче","length","increase","0.85"),
    ("столько букв не осилю","length","decrease","0.45"),
    ("опять допрос устроила","questions","decrease","0.45"),
    ("многовато букв","length","decrease","0.45"),
    ("обойдёмся без рожиц","emoji","decrease","0.25"),
    ("давай пореже расспрашивать","questions","decrease","0.45"),
    ("на этот раз в двух словах","length","once_down","0.45")])
def test_preferences(tmp_path,offline,text,parameter,action,expected):
    from adaptation import LABELS
    path=tmp_path/"qa"
    with TestClient(create_app(path)) as api:
        req,mid=deliver(api,offline,text,analysis(preferences=[
            dict(parameter=parameter,action=action,evidence=text)]))
        assert LABELS[parameter]+" "+expected in req["instructions"]
        req,_=deliver(api,offline,"Дальше",analysis())
        assert LABELS[parameter]+" "+("0.65" if action=="once_down" else expected) in req["instructions"]
        with sqlite3.connect(path) as db:
            assert db.execute("select count(*) from adaptation_history").fetchone()[0]==int(action!="once_down")


@pytest.mark.parametrize("stage",["analysis","generation"])
def test_retry_atomic(tmp_path,offline,stage,monkeypatch,caplog):
    path=tmp_path/"qa"
    monkeypatch.setenv("SIGNAL_DIAGNOSTICS","true")
    body=payload("Я Мира. Ну и халтура, поменьше букв")
    result=analysis(emotions=[emotion("Ну и халтура")],facts=[fact("name","Мира","Я Мира")],
                    preferences=[dict(parameter="length",action="decrease",evidence="поменьше букв")])
    fail=True
    def respond(request):
        with sqlite3.connect(path,timeout=0) as db:
            db.execute("BEGIN IMMEDIATE")
            assert not db.execute("SELECT id FROM emotion_events").fetchall()
            assert not db.execute("SELECT id FROM memories").fetchall()
            assert not db.execute("SELECT id FROM adaptation_history").fetchall()
            assert db.execute("select turns from social where character_id='sofia'").fetchone()==(0,)
        if fail and analyzing(request)==(stage=="analysis"):
            raise httpx.ConnectError("offline")
        if analyzing(request):
            return response_json(result)
        req=json.loads(request.content)
        assert "angry" in req["instructions"] and "Длина ответов 0.45" in req["instructions"]
        assert "Мира" in req["input"][0]["content"] and "Основное" in req["input"][0]["content"]
        return response_json(dict(messages=["Обидно"],news_id=None))
    offline.side_effect=respond
    with TestClient(create_app(path)) as api:
        assert api.post(URL,json=body).status_code==502
        fail=False
        for _ in range(2):
            reply=api.post(URL,json=body)
            assert reply.status_code==200,reply.text
        mid=reply.json()[1]["id"]
        info=api.get(f"{URL}/{mid}/explanation").json()
        assert "Злость" in str(info["sections"]) and "Подготовка ответа" in info["sections"]
        assert info["sections"]["Подготовка ответа"][-2:]==["Анализ · 12 токенов","Генерация · 12 токенов"]
        with sqlite3.connect(path) as db:
            for table in ("emotion_events","memories","adaptation_history"):
                assert db.execute("select count(*) from "+table).fetchone()==(1,)
            assert db.execute("select turns from social where character_id='sofia'").fetchone()==(1,)
            assert db.execute("select count(*) from ai_requests").fetchone()==(3+int(stage=="generation"),)
    assert '"committed": true' in caplog.text
    assert all(v not in caplog.text for v in ("Мира","халтура","Обидно","fake-only"))


def test_rejections(tmp_path,offline,monkeypatch,caplog):
    monkeypatch.setenv("SIGNAL_DIAGNOSTICS","true")
    path=tmp_path/"qa"
    with TestClient(create_app(path)) as api:
        for invalid in [[],[{}]]:
            offline.side_effect=[response_json(analysis(emotions=invalid))]
            assert api.post(URL,json=payload("Проверка")).status_code==502
        for text,signal in [("не умеет",emotion("не умеет","other")),
                            ("не ненавижу",emotion("ненавижу")),
                            ("хорошо",emotion("чужая цитата"))]:
            deliver(api,offline,text,analysis(emotions=[signal]))
        deliver(api,offline,"Как дела?",analysis())
        with sqlite3.connect(path) as db:
            assert db.execute("select event_type from emotion_events").fetchall()==[("neutral",)]
        assert all(k in caplog.text for k in ("missing","invalid","target","unlinked","missing_negation","neutral"))


def test_mixed_and_personal_news(tmp_path,offline):
    path=tmp_path/"qa"
    with TestClient(create_app(path)) as api:
        req,_=deliver(api,offline,"Классный свет, но композиция слабая",analysis(emotions=[
            emotion("композиция слабая",kind="constructive_criticism"),
            emotion("Классный свет",kind="compliment")]))
        with sqlite3.connect(path) as db:
            assert db.execute("select event_type from emotion_events").fetchall()==[("constructive_criticism",)]
        req,_=deliver(api,offline,"Что за новость про друга?",analysis(intent="personal"))
        assert "Выбери одну публикацию" not in req["instructions"]
        req,_=deliver(api,offline,"Ты из Самары?",analysis(facts=[fact("location","Самары","Ты из Самары")]))
        assert not api.get(BASE+"/memories").json()
