from typing import get_args
import pytest
from catalog import load_catalog
from database import Database
from emotions import LIFE, RULES, apply_event, calculate, visual
from schemas import Kind, ChatResult
from test_characters import client, M, S, POST
from test_chat import payload


@pytest.mark.parametrize("kind", get_args(Kind))
def test_effect(kind):
    person = load_catalog()[0]["mark"]
    state = person.initial_state.model_dump()
    new, changes, factors = calculate(state,person.temperament,kind,"high",1)
    assert all(0 <= v <= 100 for v in new.values())
    assert all(abs(v) <= RULES["limits"][k] for k,v in changes.items())
    assert (new == state) == (kind in ("neutral","user_distress"))


def test_demo_life_events(tmp_path):
    people = load_catalog()[0]
    db = Database(tmp_path/"demo.db",people)
    with db.engine.begin() as conn:
        for kind in sorted(LIFE):
            for _ in range(2):
                apply_event(db,conn,people["mark"],"life_event",kind,kind)
        rows = conn.execute(db.events.select()).all()
        assert len(rows)==len(LIFE)
        for row in rows:
            assert row.explanation
            print("Тестовое событие",row.explanation,row.new_state)
    db.engine.dispose()


def test_repeat(client):
    before = client.get(S+"/state").json()
    for _ in range(10):
        data = payload("Ты очень талантливый")
        for fresh in (True,False):
            reply = client.post(M+POST+"?emotions=true",json=data).json()
            assert bool(reply["emotions"]["immediate_reaction"]) == fresh
    events = client.get(M+"/emotion-events").json()
    assert len(events)==10
    assert events[0]["applied_changes"]["mood"] < events[-1]["applied_changes"]["mood"]
    assert client.get(S+"/state").json()==before
    assert client.get(M+"/emotions").json()["immediate_reaction"] is None


def test_signal():
    assert ChatResult(messages=["да"],emotional_signal={"mood":100}).emotional_signal.type=="neutral"
    state=dict(mood=64,energy=70,stress=20,motivation=50)
    assert visual(state)=="neutral" and visual(state,"happy")=="happy"


def test_reconcile(client):
    for text in ("Ты идиот","Извини, я был неправ"):
        client.post(S+POST,json=payload(text)).raise_for_status()
    repair, insult = client.get(S+"/emotion-events").json()
    assert repair["applied_changes"]["stress"] < 0 < insult["applied_changes"]["stress"]
