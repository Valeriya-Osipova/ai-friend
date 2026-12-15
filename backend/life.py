import json
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from config import ROOT
from social import LEVELS
from emotions import LIFE, apply_event, recover, initialize_clock, active_reaction, clock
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

    def sleeping(self, instant):
        return self.activity(instant.astimezone(self.zone)) == "сплю"

    def sync(self, step=None, *, now=None):
        with self.db.engine.begin() as conn:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            return self.sync_in(conn,step,now)

    def sync_in(self, conn, step=None, now=None):
        key = self.key
        sql = conn.exec_driver_sql
        now = now or datetime.now(timezone.utc)
        sql("INSERT OR IGNORE INTO game_clock(character_id,started) VALUES (?,?)",
            (key, now.isoformat()))
        runtime = clock(conn,key)
        if not runtime or not runtime.visual:
            hours = sql("SELECT hours FROM game_clock WHERE character_id=?", (key,)).scalar()
            state = sql("SELECT * FROM character_state WHERE character_id=?", (key,)).mappings().one()
            initialize_clock(conn,key,now+timedelta(hours=hours),state)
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
            recover(self.db,conn,self.person,due,self.sleeping)
            apply_event(self.db,conn,self.person,"life_event",uid,item["effect"],at=due)
            events[uid] = row
        recover(self.db,conn,self.person,game,self.sleeping)
        runtime = clock(conn,key)
        reaction = active_reaction(runtime,game)
        cause = sql("""SELECT explanation FROM emotion_events WHERE character_id=?
                    AND explanation IS NOT NULL ORDER BY id DESC LIMIT 1""",(key,)).scalar()
        local = game.astimezone(self.zone)
        schedule = self.rules["weekend" if local.weekday() >= 5 else "weekday"]
        today = [f"{h}:00 {schedule[str(h)]}" for h in sorted(map(int,schedule)) if h <= local.hour]
        return dict(level=level, reaction=reaction, visual=runtime.visual, zone=self.person.profile.timezone, local=local.isoformat(), activity=self.activity(local), events=list(events.values()),
                    today=today, causes=[v for v in (cause,runtime.recovery_reason) if v],
                    complete=self.rules["events"][-1]["id"] in events)


def story_context(life):
    events = life["events"]
    lines = [life["local"][:16] + " " + life["activity"],
             "Личная история " + ("завершена" if life["complete"] else "в процессе") +
             ". Факты ниже важнее исходной ситуации, примеров и памяти. Не выдумывай продолжение. Упоминай по делу."]
    lines.append("Временный тон, не черта личности: " +
                 (life.get("reaction") or life.get("visual") or "neutral") + ".")
    level = LEVELS[life["level"]]
    lines.append(level[1]+". "+level[4])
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
