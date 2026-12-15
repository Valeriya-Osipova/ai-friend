"""Selection, versioning and per-dialogue memory operations."""
import json
import re
from datetime import datetime, timezone

from sqlalchemy import Table, func, select

from errors import Conflict
from facts import CHANGE, DAILY, MAJOR, PET, grounded, norm, proposals, valid_value

ALIASES = {
    "dog": "собака пес щенок питомец кличка",
    "cat": "кошка кот котенок питомец кличка",
    "name": "имя зовут",
    "age": "возраст лет",
    "job": "работа профессия карьера",
    "city": "город живу живешь",
    "birthday": "рождение родился",
    "interest": "хобби интерес увлекаюсь люблю",
    "preference": "любимое предпочитаю нравится",
    "plan": "планы собираюсь",
    "promise": "обещание договорились",
    "shared_memory": "обсуждали вместе",
    "emotional_event": "переживания",
    "career": "учеба работа",
    "work_city": "где работаю работа город",
    "location": "где сейчас нахожусь страна",
    "experience": "стаж опыт сколько лет давно",
    "team": "болею команда футбол спорт",
    "relationship": "семья близкие",
}


def stamp():
    return datetime.now(timezone.utc).isoformat()


def words(text):
    return {w[:4] for w in re.findall(r"[а-яa-z0-9]+", norm(text))
            if len(w)>=3 and w not in {"как","мой","моя","мою","тебя","меня","нас","что","это","его","она","так","есть","для","про","или","только"}}


def affinity(row, text):
    tokens = words(text)
    topic = row.memory_key.split(".")[0]
    if re.search(r"что .*помнишь|что .*знаешь обо мне", norm(text)):
        return 1.0 if row.subject=="user" else 0
    if topic=="name" and tokens & {"соба","кошк","кота","брат"}:
        return 0
    if row.subject=="third_party" and row.entity_id.startswith("user.") and not (
            tokens & words(row.entity_id.split(".")[-1])):
        return 0
    if topic=="job" and row.subject=="user" and tokens & {"брат","сест","мама","папа"}:
        return 0
    if topic in PET and words(ALIASES[topic]) & tokens:
        return 1.0
    if tokens & words(row.value):
        return 1.0
    if tokens & words(ALIASES.get(topic,"")):
        return 0.9
    return 0.5 if tokens & words(ALIASES.get(row.category,"")) else 0.0


def rank(rows, current, previous, settings, recall=()):
    recent = " ".join(m.text for m in previous[-3:])
    correcting = CHANGE.search(current)
    stated = {p.memory_key for p in proposals(current)}
    ranked = []
    for row in rows:
        key = row.memory_key
        if key.split(".")[0] not in recall and (key in stated or (correcting and (key in PET or key in ("name","job","city","age")))):
            continue
        basic = key=="name" and row.subject=="user"
        rel = 1.0 if key.split(".")[0] in recall else affinity(row,current)
        if not basic and rel < settings.threshold:
            continue
        importance = row.importance / 100
        match = affinity(row,recent)
        score = round(0.6*rel + 0.3*importance + 0.1*match, 6)
        ranked.append(dict(memory_id=row.id, relevance=rel, importance=importance,
            context_match=match, score=score, basic=basic,
            data=dict(subject=row.subject, category=row.category,
                      key=key.split(".")[0], value=row.value,
                      owner=row.entity_id if row.subject=="third_party" else None,
                      date=row.event_at)))
    ranked.sort(key=lambda r:(not r["basic"],-r["score"],r["memory_id"]))
    return ranked[:settings.limit]


def block(ranked, budget):
    selected, content = [], ""
    for item in ranked:
        data = {k:v for k,v in item["data"].items() if v is not None}
        line = ("Основное" if item["basic"] else "Факт") + " " + json.dumps(
            data, ensure_ascii=False, separators=(",",":")) + "\n"
        if len(content)+len(line) <= budget:
            selected.append(item)
            content += line
    return selected, content


class MemoryStore:
    def __init__(self, conn, metadata, messages, characters):
        self.table = Table("memories", metadata, autoload_with=conn)
        self.links = Table("memory_usage", metadata, autoload_with=conn)
        self.messages, self.characters = messages, characters

    def query(self, key):
        m = self.table
        return select(m).where(m.c.character_id==key, m.c.status=="active")

    def get(self, conn, key, mid):
        return conn.execute(self.query(key).where(self.table.c.id==mid)).mappings().one_or_none()

    def floor(self, conn, key):
        c = self.characters.c
        return conn.scalar(select(c.history_floor).where(c.id==key))

    def barrier(self, conn, key):
        m, c = self.messages, self.characters
        latest = conn.scalar(select(func.max(m.c.id)).where(m.c.character_id==key)) or 0
        conn.execute(c.update().where(c.c.id==key).values(history_floor=latest))

    def remove(self, conn, key, mid=None):
        m = self.table
        q = m.delete().where(m.c.character_id==key)
        if mid is not None:
            row = self.get(conn,key,mid)
            if row is None:
                return False
            q = q.where(m.c.subject==row.subject, m.c.memory_key==row.memory_key,
                        m.c.entity_id==row.entity_id)
        conn.execute(q)
        self.barrier(conn,key)
        return True

    def edit(self, conn, key, row, value):
        m = self.table
        if not valid_value(value):
            raise ValueError
        if row.subject=="character" or row.entity_id.startswith("character."):
            if not DAILY.fullmatch(value) or MAJOR.search(value):
                raise ValueError
        if row.memory_key=="age" and not re.fullmatch(r"[1-9]\d?|1[01]\d|120",value):
            raise ValueError
        if row.memory_key in ("name","dog","cat") and not re.fullmatch(r"[а-яёa-z'-]{1,40}",value,re.I):
            raise ValueError
        if row.subject=="shared" and MAJOR.search(value):
            raise ValueError
        if any(other.id!=row.id and other.subject==row.subject and other.category==row.category
               and norm(other.value)==norm(value) for other in conn.execute(self.query(key)).mappings()):
            raise Conflict("Такая запись уже есть.")
        conn.execute(m.update().where(m.c.id==row.id).values(
            value=value, updated_at=stamp(), source_type="manual", event_at=None))
        self.barrier(conn,key)
        return self.get(conn,key,row.id)

    def commit(self, conn, user, answer, candidates, selected, person, plan=None):
        m, key, now = self.table, user.character_id, stamp()
        for item in selected:
            metrics = {k:item[k] for k in ("memory_id","relevance","importance","context_match","score")}
            conn.execute(self.links.insert().values(answer_id=answer.id, **metrics))
            conn.execute(m.update().where(m.c.id==item["memory_id"]).values(last_used_at=now))
        if user.id <= self.floor(conn,key):
            return
        rows = list(conn.execute(self.query(key)).mappings())
        for candidate in candidates:
            if plan and candidate.subject=="user" and candidate.memory_key not in ("other","dog","cat"):
                from semantic import semantic_fact
                data, reason = semantic_fact(candidate,user,plan.previous)
            else:
                reason = "grounding"
                data = grounded(candidate,user,answer,person,rows)
            if not data:
                if plan:
                    plan.report("fact",candidate.category,reason)
                continue
            old = next((r for r in rows if r.subject==data["subject"] and
                        r.entity_id==data["entity_id"] and r.memory_key==data["memory_key"]),None)
            if any(r.entity_id==data["entity_id"] and r.category==data["category"] and
                   norm(r.value)==norm(data["value"]) for r in rows):
                if plan:
                    plan.report("fact",candidate.category,"duplicate")
                continue
            if old:
                correction = plan and getattr(candidate,"correction",False)
                if not (correction or CHANGE.search(user.text)) or old.source_message_id==user.id:
                    if plan:
                        plan.report("fact",candidate.category,"conflict")
                    continue
                conn.execute(m.update().where(m.c.id==old.id).values(status="superseded",updated_at=now))
            mid = conn.execute(m.insert().values(**data, character_id=key, status="active",
                created_at=now, updated_at=now)).inserted_primary_key[0]
            if old:
                conn.execute(m.update().where(m.c.id==old.id).values(superseded_by=mid))
                rows.remove(old)
                self.barrier(conn,key)
            rows.append(self.get(conn,key,mid))
            if plan:
                plan.report("fact",candidate.category,"updated" if old else "created")


def demo_memory(ctx):
    """Use only the budgeted selection, never a private demo dictionary of facts."""
    current = ctx.history[-1]["content"]
    text = norm(current)
    items = [r["data"] for r in ctx.memories]
    outgoing = proposals(current)[:ctx.candidate_limit]
    if outgoing:
        return (["Ого, я тоже люблю футбол! А ты играешь?"] if ctx.outgoing and text=="я люблю футбол"
                else ["Запомнила)" if ctx.outgoing else "запомнил"]), outgoing
    query = None
    if "зовут" in text or "кличк" in text:
        query = next((k for k,stem in PET.items() if stem in text), "name")
    elif "кем я работаю" in text:
        query = "job"
    elif "чем я увлекаюсь" in text or "что я люблю" in text:
        query = "interest"
    if query or "что ты обо мне помнишь" in text:
        values = [x["value"] for x in items if x["subject"]=="user" and
                  (not query or x["key"]==query)]
        if values:
            return [", ".join(values)+(")" if ctx.outgoing else "")], []
        return ["Пока не знаю. Расскажешь?" if ctx.outgoing else "пока не знаю"], []
    return None
