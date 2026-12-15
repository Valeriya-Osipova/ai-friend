from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from catalog import load_catalog
from database import Database
from emotions import apply_event, public
from life import Life, Step

START = datetime(2026, 1, 5, 10, tzinfo=timezone.utc)


@pytest.fixture
def world(tmp_path):
    people = load_catalog()[0]
    db = Database(tmp_path / "clock.db", people)
    yield db, Life(db, people["sofia"])
    db.engine.dispose()


@pytest.mark.parametrize("strength,minutes", [("low",15), ("medium",30), ("high",45)])
def test_interval_and_restart(world, tmp_path, strength, minutes):
    db, life = world
    life.sync(now=START)
    with db.engine.begin() as conn:
        apply_event(db, conn, life.person, "life_event", "meeting", "meeting_friend",
                    strength, at=START)
    db.engine.dispose()
    reopened = Database(tmp_path / "clock.db", load_catalog()[0])
    try:
        end = START + timedelta(minutes=minutes)
        assert public(reopened, "sofia", end-timedelta(seconds=1))["immediate_reaction"] == "happy"
        assert public(reopened, "sofia", end)["immediate_reaction"] is None
        assert public(reopened, "mark", START)["immediate_reaction"] is None
    finally:
        reopened.engine.dispose()


@pytest.mark.parametrize("hour,energy", [(0,60), (10,47)])
def test_hour(world, hour, energy):
    db, life = world
    start = START.replace(hour=hour)
    life.sync(now=start)
    with db.engine.begin() as conn:
        conn.execute(db.states.update().where(db.states.c.character_id=="sofia")
                     .values(mood=55, stress=40, energy=50, trust=66))
    before = db.state("sofia")
    end = start + timedelta(hours=1)
    life.sync(now=end)
    state = db.state("sofia")
    base = life.person.initial_state
    assert state["mood"] == pytest.approx(55 + .05*(base.mood-55))
    assert state["stress"] == pytest.approx(40 + .1*(base.stress-40))
    assert state["energy"] == pytest.approx(energy)
    for field in ("motivation","trust","self_esteem"):
        assert state[field] == before[field]
    life.sync(now=end)
    assert db.state("sofia") == state
    with db.engine.connect() as conn:
        assert not conn.execute(db.events.select()).all()


def test_story_and_polling(tmp_path):
    def simulate(hours):
        people = load_catalog()[0]
        db = Database(tmp_path / f"{hours}.db", people)
        life = Life(db, people["sofia"])
        life.sync(now=START)
        for _ in range(48//hours):
            step = Step(hours=hours, request_id=uuid4())
            result = life.sync(step, now=START)
            assert result == life.sync(step, now=START)
        assert len(result["events"]) == 2
        state = db.state("sofia")
        db.engine.dispose()
        return state, result
    assert simulate(24) == simulate(1)
