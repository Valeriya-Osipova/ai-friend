import json
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from config import ROOT
from social import LEVELS
from emotions import LIFE, apply_event
from errors import Conflict


class Step(BaseModel):
    hours: Literal[1, 24, 168]
    request_id: UUID


class Life:
    def __init__(self, db, person):
        self.db = db
        self.person = person
        self.key = person.profile.id
        self.zone = ZoneInfo(person.profile.timezone)
        self.rules = json.loads((ROOT / "characters" / self.key / "life.json").read_text("utf8"))
        self.friends = {f.id: f.name for f in person.relationships}
        known = set()
        for event in self.rules["events"]:
            if (event["id"] in known or event["effect"] not in LIFE
                    or not known.issuperset(event["requires"])
                    or not self.friends.keys() >= set(event["friends"])):
                raise ValueError("Ошибка в сюжете " + self.key)
            known.add(event["id"])

    def activity(self, local):
        schedule = self.rules["weekend" if local.weekday() >= 5 else "weekday"]
        return schedule[str(max(int(h) for h in schedule if int(h) <= local.hour))]

    def sync(self, step=None):
        key = self.key
        with self.db.engine.begin() as conn:
            sql = conn.exec_driver_sql
            sql("BEGIN IMMEDIATE")
            now = datetime.now(timezone.utc)
            sql("INSERT OR IGNORE INTO game_clock(character_id,started) VALUES (?,?)",
                (key, now.isoformat()))
            if step:
                params = (key, str(step.request_id))
                if sql("INSERT OR IGNORE INTO time_steps VALUES (?,?,?)", (*params,step.hours)).rowcount:
                    sql("UPDATE game_clock SET hours=hours+? WHERE character_id=?", (step.hours,key))
                elif sql("SELECT hours FROM time_steps WHERE character_id=? AND request_id=?",params).scalar() != step.hours:
                    raise Conflict("Этот запрос уже использован для другого шага.")
            level = sql("SELECT level FROM social WHERE character_id=?", (key,)).scalar()
            start, hours = sql("SELECT started,hours FROM game_clock WHERE character_id=?", (key,)).one()
            game = now + timedelta(hours=hours)
            events = {r.event_id:dict(r) for r in sql(
                "SELECT * FROM life_events WHERE character_id=? ORDER BY game_at", (key,)).mappings()}
            for item in self.rules["events"]:
                uid = item["id"]
                due = datetime.fromisoformat(start) + timedelta(hours=item["hours"])
                if uid in events or due > game or not events.keys() >= set(item["requires"]):
                    continue
                names = ", ".join(self.friends[f] for f in item["friends"])
                row = dict(character_id=key, event_id=uid, story=self.rules["story"],
                           game_at=due.isoformat(), description=item["text"], friends=names)
                sql("INSERT INTO life_events VALUES (?,?,?,?,?,?)", tuple(row.values()))
                apply_event(self.db,conn,self.person,"life_event",uid,item["effect"])
                events[uid] = row
        local = game.astimezone(self.zone)
        return dict(level=level, zone=self.person.profile.timezone, local=local.isoformat(), activity=self.activity(local), events=list(events.values()),
                    complete=self.rules["events"][-1]["id"] in events)


def story_context(life):
    events = life["events"]
    lines = [life["local"][:16] + " " + life["activity"],
             "Личная история " + ("завершена" if life["complete"] else "в процессе") +
             ". Факты ниже важнее исходной ситуации, примеров и памяти. Не выдумывай продолжение. Упоминай по делу."]
    level = LEVELS[life["level"]]
    lines.append(level[1]+". "+level[4]+" Без ревности, давления и требований внимания.")
    for row in events[-3:]:
        local = datetime.fromisoformat(row["game_at"]).astimezone(ZoneInfo(life["zone"]))
        lines.append(local.date().isoformat()+" "+row["friends"]+" · "+row["description"])
    return "\n".join(lines)


def reply(ctx, question):
    life = ctx.life
    if not life:
        return
    activity = "Сейчас " + life["activity"] + "."
    if question == "что делаешь":
        return activity
    if question in ("что там с выставкой","что с выставкой") and not ctx.outgoing:
        return "У меня пока музыкальные планы. Ты про какую выставку?"
    if question == "как дела с музыкой" and ctx.outgoing:
        return "Сейчас я больше занята фотографией."
    if question in ("как прошел день","что у тебя нового","что там с выставкой","что с выставкой",
                    "как дела с музыкой","расскажи про друзей"):
        events = life["events"]
        news = events[-1]["description"] if events else (
            "Анна предложила сделать мою выставку, а Даниэль подыскивает зал." if ctx.outgoing else
            "После распада группы редко играю. С Лёшей иногда говорим о музыке.")
        if question == "расскажи про друзей":
            return ("Анна моя близкая подруга. " if ctx.outgoing else "Лёша мой близкий друг. ") + news
        return activity + " Из последнего. " + news if question == "как прошел день" else news
