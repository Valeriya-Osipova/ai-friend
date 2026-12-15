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
        for _ in range(2):
            reply = client.post(M+POST+"?emotions=true",json=data).json()
            assert reply["emotions"]["immediate_reaction"] == "embarrassed"
    events = client.get(M+"/emotion-events").json()
    assert len(events)==10
    assert sum(bool(e["reaction_end"]) for e in events) == 1
    assert events[0]["applied_changes"]["mood"] < events[-1]["applied_changes"]["mood"]
    assert client.get(S+"/state").json()==before
    assert client.get(M+"/emotions").json()["immediate_reaction"] == "embarrassed"


def test_neutral_and_replacement(client):
    for text, expected in [("Ты идиот","angry"), ("Как твои дела?","angry"),
                           ("Извини","happy"), ("Мне грустно","anxious")]:
        result = client.post(S+POST+"?emotions=true", json=payload(text)).json()
        assert result["emotions"]["immediate_reaction"] == expected
    from uuid import uuid4
    step = {"hours":1, "request_id":str(uuid4())}
    assert client.post(S+"/advance",json=step).json()["emotions"]["immediate_reaction"] is None


def test_signal():
    assert ChatResult(messages=["да"],emotional_signal={"mood":100}).emotional_signal.type=="neutral"
    state=dict(mood=64,energy=70,stress=20,motivation=50)
    assert visual(state)=="neutral" and visual(state,"happy")=="happy"


def test_reconcile(client):
    for text in ("Ты идиот","Извини, я был неправ"):
        client.post(S+POST,json=payload(text)).raise_for_status()
    repair, insult = client.get(S+"/emotion-events").json()
    assert repair["applied_changes"]["stress"] < 0 < insult["applied_changes"]["stress"]


@pytest.mark.parametrize("path", [M,S])
def test_reaction_chain(client, path):
    for _ in range(2):
        for text, kind, expected in [
            ("Ты очень талантливый", "compliment", "embarrassed"),
            ("Ты идиот", "insult", "angry"),
            ("Извини", "reconciliation", "happy"),
            ("Как твои дела?", "neutral", "happy"),
        ]:
            reply = client.post(path+POST+"?emotions=true", json=payload(text)).json()
            event = client.get(path+"/emotion-events").json()[0]
            assert event["event_type"] == kind
            if kind != "neutral":
                assert event["previous_state"] != event["new_state"]
            assert reply["emotions"]["immediate_reaction"] == expected
            assert client.get(path+"/life").json()["emotions"]["immediate_reaction"] == expected


@pytest.mark.parametrize("path", [M,S])
def test_contrasts(client,path):
    for text,kind in [
        ("Ты талантливая","compliment"), ("Ты совершенно бездарная","insult"),
        ("У тебя есть талант","compliment"), ("У тебя нет таланта","constructive_criticism"),
        ("Мне нравятся твои фотографии","compliment"),
        ("Мне не нравятся твои фотографии","constructive_criticism"),
        ("Ты меня радуешь","compliment"), ("Ты меня раздражаешь","conflict"),
        ("Я ненавижу тебя","conflict"), ("Я не ненавижу тебя","neutral"),
        ("Ты не идиот","neutral"), ("Мне сказали «Ты идиот»","neutral"),
        ("Ты знаешь, я ненавижу его","neutral"), ("Ты талантливая (сарказм)","neutral")
    ]:
        client.post(path+POST,json=payload(text)).raise_for_status()
        event = client.get(path+"/emotion-events").json()[0]
        assert event["event_type"] == kind, text
        if kind == "constructive_criticism":
            assert event["immediate_reaction"] in ("neutral","sad")
        if kind == "neutral":
            assert event["immediate_reaction"] is None


@pytest.mark.parametrize("text,quote,kind", [
    ("Я не ненавижу тебя","ненавижу тебя","conflict"),
    ("Мне не нравятся твои работы","нравятся твои работы","compliment"),
    ("Ты слышал? Он идиот","Он идиот","insult"),
    ("Ты гений, это сарказм","Ты гений","compliment"),
])
def test_unreliable_evidence(text,quote,kind):
    from emotions import accepted
    from schemas import Signal
    signal = Signal(type=kind,intensity="medium",evidence=quote)
    assert accepted(signal,text,[])[0] == "neutral"
