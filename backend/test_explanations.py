import sqlite3
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

import news
from config import ROOT
from life import Life
from main import create_app
from providers import DemoProvider
from test_characters import M, S, POST
from test_memory import DOG, ASK, send, memories
from test_news import fixture


def why(api, answer, key=S):
    return api.get(f"{key}{POST}/{answer}/explanation").json()


def test_immutable_and_private(tmp_path):
    path = tmp_path/"fresh.db"
    with TestClient(create_app(path,DemoProvider())) as api:
        send(api,DOG)
        mid = send(api,ASK)["id"]
        saved = why(api,mid)
        assert "Луна" in str(saved)
        assert DOG not in str(saved)
        assert why(api,mid,M) is None
        change = send(api,"Отвечай покороче")
        assert "65% → 45%" in str(why(api,change["id"])["changes"])
        response = send(api,"Ты идиот")
        after = why(api,response["id"])
        assert "ниже обычного" in str(after) and "Злость" in str(after["changes"])
        assert "Злость" not in str(after["sections"])
        api.delete(S+"/adaptation").raise_for_status()
        api.post(S+"/advance",json=dict(hours=24,request_id=str(uuid4()))).raise_for_status()
        endpoint = S+"/memories/"+str(memories(api)[0]["id"])
        api.patch(endpoint,json={"value":"Лина"}).raise_for_status()
        assert why(api,mid)==saved
    with TestClient(create_app(path,DemoProvider())) as api:
        assert why(api,mid)==saved and why(api,response["id"])==after
        api.delete(endpoint).raise_for_status()
        assert "Луна" not in str(why(api,mid))
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT version_num FROM alembic_version").fetchone()==("012",)
        assert not db.execute("SELECT * FROM memory_usage WHERE answer_id=?",(mid,)).fetchall()
        assert not db.execute("SELECT * FROM reply_memory WHERE answer_id=?",(mid,)).fetchall()
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_011_upgrade(tmp_path):
    path = tmp_path/"upgrade.db"
    engine = create_engine(f"sqlite:///{path}")
    cfg = Config()
    cfg.set_main_option("script_location",str(ROOT/"migrations"))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg,"011")
        conn.exec_driver_sql("INSERT OR IGNORE INTO characters(id) VALUES ('sofia')")
        conn.exec_driver_sql("""INSERT INTO messages(id,character_id,author,text,created_at,status,client_message_id)
                                VALUES (7,'sofia','assistant','Прежний ответ','2026-01-01','sent','old')""")
    engine.dispose()
    with TestClient(create_app(path,DemoProvider())) as api:
        assert api.get(S+POST).json()[0]["text"]=="Прежний ответ"
        assert why(api,7) is None
        assert why(api,send(api,"Привет")["id"])["sections"]


def test_proactive_and_news(tmp_path,monkeypatch):
    monkeypatch.setattr(news,"download",fixture)
    monkeypatch.setattr(Life,"activity",lambda *_:"гуляю")
    with TestClient(create_app(tmp_path/"social.db",DemoProvider())) as api:
        card = send(api,"Что нового у тебя в городе?")
        assert why(api,card["id"])["news"][0]["url"]==card["news"]["url"]
        api.put(M+"/initiative",json={"enabled":True}).raise_for_status()
        api.post(M+"/advance",json=dict(hours=24,request_id=str(uuid4()))).raise_for_status()
        mid = api.post(M+"/initiative").json()
        assert mid and "Лёша" in str(why(api,mid,M))


def test_reset_keeps_story_and_memory(tmp_path):
    with TestClient(create_app(tmp_path/"reset.db",DemoProvider())) as api:
        send(api,DOG)
        send(api,"Шути чаще")
        api.post(S+"/advance",json=dict(hours=24,request_id=str(uuid4()))).raise_for_status()
        before = api.get(S+"/life").json()
        assert before["events"]
        log = api.get(S+POST).json()
        api.delete(S+"/adaptation").raise_for_status()
        after = api.get(S+"/life").json()
        assert after["events"] == before["events"] and after["level"] == before["level"]
        assert api.get(S+POST).json()==log and memories(api)[0]["value"]=="Луна"


def test_long_history(tmp_path):
    with TestClient(create_app(tmp_path/"pages.db",DemoProvider())) as api:
        for i in range(28):
            send(api,f"Привет {i}")
        page = api.get(S+POST).json()
        older = api.get(S+POST,params={"before":page[0]["id"]}).json()
        assert len(page)==50 and len(older)==6
        assert len(set(m["id"] for m in older+page))==56
        assert why(api,older[1]["id"])["sections"]
