import json
import re
import time
from datetime import datetime
from uuid import uuid4

from config import ROOT
from news import recent, checked
from explanations import save
from adaptation import settings as read_style, topics
from schemas import ChatResult, clean_punctuation

RULES = json.loads((ROOT / "social.json").read_text("utf8"))
LEVELS = RULES["levels"]


def relationship(conn, key, message=None):
    sql = conn.exec_driver_sql
    old = sql("SELECT level FROM social WHERE character_id=?", (key,)).scalar()
    if old is not None and message is None:
        return
    texts = sql("""SELECT u.text FROM messages u JOIN messages a
        ON u.character_id=a.character_id AND u.client_message_id=a.client_message_id
        WHERE u.character_id=? AND u.author='user' AND a.author='assistant'
        AND u.status='sent' AND a.status='sent'""", (key,))
    unique = {" ".join(re.findall(r"[а-яa-z]+", text.casefold().replace("ё","е"))) for text, in texts}
    if message:
        unique.add(" ".join(re.findall(r"[а-яa-z]+", message.text.casefold().replace("ё","е"))))
    count = sum(len(t)>=4 and t not in ("привет","пока","спасибо","здравствуй","ахаха") for t in unique)
    trust = sql("SELECT trust FROM character_state WHERE character_id=?", (key,)).scalar()
    current = 0
    for i, (_, _, threshold, minimum, _) in enumerate(LEVELS):
        margin = RULES["margin"] if i <= (old or 0) else 0
        if trust >= threshold-margin and count >= minimum:
            current = i
    sql("""INSERT INTO social(character_id,level,turns) VALUES (?,?,?)
           ON CONFLICT(character_id) DO UPDATE SET level=excluded.level,turns=excluded.turns,typing_until=0""",
        (key,current,count))
    if message and current != old:
        sql("INSERT INTO relationship_changes VALUES (?,?,?,?,?,?,?)",
            (message.id,key,old,current,trust,count,message.created_at))


def info(db,key,mode):
    with db.engine.connect() as conn:
        row = conn.exec_driver_sql("SELECT * FROM social WHERE character_id=?", (key,)).mappings().one()
        unread = conn.exec_driver_sql("SELECT count(*) FROM initiatives WHERE character_id=? AND unread=1",
                                      (key,)).scalar()
    return dict(level=LEVELS[row.level][0], label=LEVELS[row.level][1], enabled=bool(row["openai" if mode=="openai" else "demo"]),
                unread=unread, typing=RULES["typing"], poll=RULES["poll"], paid=mode=="openai")


def choose(service,conn,life,mode,now):
    key = service.person.profile.id
    sql = conn.exec_driver_sql
    last = sql("SELECT * FROM messages WHERE character_id=? ORDER BY id DESC LIMIT 1",(key,)).first()
    if life["activity"]=="сплю" or (last and last.status!="sent"):
        return
    attempts = sql("SELECT * FROM initiatives WHERE character_id=? ORDER BY started DESC",(key,)).all()
    if attempts:
        if sum(a.started > now-RULES["day"] for a in attempts)>=RULES["daily"]:
            return
        if now-attempts[0].started < RULES["cooldown"] and (mode!="demo" or not life["advanced"]):
            return
        if last and any(a.message_id==last.id for a in attempts):
            return
    used = {a.source for a in attempts}
    state = sql("SELECT * FROM character_state WHERE character_id=?",(key,)).mappings().one()
    traits = dict(state) | service.person.temperament.model_dump()
    _, style = read_style(conn,key)
    traits["initiative"] = style["initiative"] * 100
    score = sum(traits[k]*v for k,v in RULES["weights"].items())
    def allowed(kind):
        return score >= RULES["thresholds"][kind]
    facts = conn.execute(service.db.memory.query(key)).mappings().all()
    due = [f for f in facts if f.category in ("promise","plan") and f.event_at
           and f.event_at[:10]<=life["local"][:10] and "due:"+str(f.id) not in used]
    if due and allowed("due"):
        fact = max(due,key=lambda f:(f.event_at,f.id))
        return "due:"+str(fact.id), "Как всё прошло? Помню, мы обсуждали это. "+fact.value
    if life["events"] and allowed("story"):
        event = life["events"][-1]
        source = "story:"+event["event_id"]
        if source not in used:
            return source,event["description"]
    if not last or now-datetime.fromisoformat(last.created_at).timestamp()<RULES["absence"]:
        return
    floor = service.db.memory.floor(conn,key)
    user = sql("""SELECT id,text FROM messages WHERE character_id=? AND author='user'
                  AND status='sent' AND id>? ORDER BY id DESC LIMIT 1""",(key,floor)).first()
    if not user:
        return
    topic = re.search(r"\b(музык\w*|футбол\w*|фотограф\w*|выставк\w*|гитар\w*|учеб\w*)",user.text,re.I)
    if topic and all(style[t]>.3 for t in topics(topic[0])) and allowed("topic") and "topic:"+str(user.id) not in used:
        return "topic:"+str(user.id), "Помнишь наш разговор про «"+topic[0]+"»? Хочешь продолжить?"
    def priority(fact):
        return max((style[t] for t in topics(fact.value)),default=.5)
    for fact in sorted(facts,key=lambda f:(priority(f),f.id),reverse=True):
        if priority(fact)<=.3:
            continue
        if fact.category in ("interest","shared_memory","preference") and allowed("memory"):
            source = "memory:"+str(fact.id)
            if source not in used:
                return source,"Вспомнилось кое-что из нашего разговора. "+fact.value+". Ещё актуально?"
    if allowed("topic"):
        for article in recent(conn,key):
            source = "news:"+str(article["id"])
            if article["archive"] or article["stale"] or source in used:
                continue
            if not sql("SELECT 1 FROM messages WHERE news_id=? LIMIT 1",(article["id"],)).first():
                return source,"Поделись одной реальной новостью из RSS."

    if allowed("greeting"):
        return "hello:"+str(user.id),"Как у тебя сегодня дела?"


def initiate(service,mode):
    from database import now
    key = service.person.profile.id
    db = service.db
    if not info(db,key,mode)["enabled"]:
        return
    life = service.life.sync()
    with db.engine.begin() as conn:
        sql = conn.exec_driver_sql
        sql("BEGIN IMMEDIATE")
        current = time.time()
        row = sql("SELECT * FROM social WHERE character_id=?", (key,)).mappings().one()
        if not row[mode] or row.typing_until>current:
            return
        life["advanced"] = bool(sql("""SELECT 1 FROM time_steps WHERE character_id=? AND rowid >
            coalesce((SELECT last_step FROM social WHERE character_id=?),0)""",(key,key)).scalar())
        choice = choose(service,conn,life,mode,current)
        if not choice:
            return
        source, text = choice
        kind, _, reference = source.partition(":")
        memories = []
        if kind in ("memory","due"):
            fact = db.memory.get(conn,key,int(reference))
            if fact:
                memories.append(dict(memory_id=fact.id,data=dict(value=fact.value)))
        floor = db.memory.floor(conn,key)
        _, style = read_style(conn,key)
        news = None
        if source.startswith("news:"):
            news = [a for a in recent(conn,key) if str(a["id"])==source.split(":")[1]]
        if not sql("INSERT OR IGNORE INTO initiatives(character_id,source,started,mode) VALUES (?,?,?,?)",
                   (key,source,current,mode)).rowcount:
            return
        sql("UPDATE social SET last_step=(SELECT max(rowid) FROM time_steps WHERE character_id=?) WHERE character_id=?",(key,key))
    from context import build_context
    state = db.state(key)
    previous = [m for m in db.history(key,limit=6,sent_only=True)
                if m.id > floor and m.author == "assistant"][-2:]
    ctx = build_context(service.person, service.scenarios, state, previous, text, service.budget,
                        life=life, news=news, initiative=source.partition(":")[0], style=style)
    ctx.initiative = text
    parts = None
    try:
        result = ChatResult.model_validate(service.provider.generate(ctx))
        messages, news_id = checked(result,ctx)
        if (news and not news_id) or messages == ["…"]:
            return
        parts = [clean_punctuation(part) for part in messages]
    finally:
        with db.engine.begin() as conn:
            mid = None
            if parts:
                mid = conn.execute(db.messages.insert().values(character_id=key,author="assistant",
                    client_message_id=str(uuid4()),news_id=news_id,text="\n".join(parts),parts=parts,
                    created_at=now(),status="sent")).inserted_primary_key[0]
                save(conn,mid,ctx.snapshot,memories=memories)
                if ctx.attempt:
                    conn.execute(db.requests.insert().values(message_id=mid,**ctx.attempt))
            conn.exec_driver_sql("UPDATE initiatives SET message_id=?,unread=?,attempt=? WHERE character_id=? AND source=?",
                (mid,int(bool(mid)),json.dumps(ctx.attempt),key,source))
    return mid
