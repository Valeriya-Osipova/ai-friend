from datetime import datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from catalog import load_catalog
from life import Life
from context import build_context
from main import create_app
from providers import DemoProvider
from test_characters import M, S, POST
from test_chat import payload


@pytest.mark.parametrize("path,other,zone", [(M,S,"Europe/Moscow"),(S,M,"Europe/Madrid")])
def test_week(tmp_path,path,other,zone):
    people,scenarios = load_catalog()
    person = people[path.split("/")[-1]]
    clock = Life(None,person)
    assert clock.activity(datetime(2026,12,14,10)) != clock.activity(datetime(2026,12,13,10))
    db = tmp_path/"demo.db"
    seen = []

    class Capture(DemoProvider):
        def generate(self,ctx):
            seen.append(ctx.instructions)
            return super().generate(ctx)

    with TestClient(create_app(db,Capture())) as api:
        initial = api.get(path+"/life").json()
        assert initial["zone"] == zone and initial["events"] == []
        mood = api.get(path+"/state").json()["mood"]
        api.post(path+POST,json=payload("Мою собаку зовут Луна"))
        for hours,count in [(1,0),(24,1),(168,7)]:
            step = dict(hours=hours,request_id=str(uuid4()))
            for _ in range(2):
                result = api.post(path+"/advance",json=step).json()
                assert len(result["events"]) == count
            elapsed = datetime.fromisoformat(result["local"]).timestamp()-datetime.fromisoformat(initial["local"]).timestamp()
            assert abs(elapsed - {1:1,24:25,168:193}[hours]*3600)<30
            if count == 1:
                assert api.get(path+"/state").json()["mood"] > mood
                answer = api.post(path+POST,json=payload("Что у тебя нового?")).json()[1]
                assert result["events"][0]["description"] in answer["text"]
                assert all(item["text"] not in seen[-1] for item in clock.rules["events"][1:])
        assert result["complete"] and not api.get(other+"/life").json()["events"]
        assert api.get(path+"/memories").json()[0]["value"] == "Луна"
        state = api.get(path+"/state").json()
        context = build_context(person,scenarios,state,[],"а"*4000,8000,life=result)
        assert len(context.instructions) <= 4000
        assert result["events"][-1]["description"] in context.instructions
    with TestClient(create_app(db,DemoProvider())) as api:
        assert api.get(path+"/life").json()["events"] == result["events"]
        assert api.get(path+"/state").json() == state
        events = api.get(path+"/emotion-events").json()
        assert [e["source_id"] for e in reversed(events) if e["source_type"]=="life_event"] == [
            item["id"] for item in clock.rules["events"]]
