import json
from datetime import datetime, timedelta, timezone
import re
from typing import get_args

from sqlalchemy import select

from config import ROOT
from schemas import Signal, Kind

RULES = json.loads((ROOT / "emotion_rules.json").read_text(encoding="utf8"))
V = RULES["visual"]
LIFE = set(RULES["events"]) - set(get_args(Kind))


def visual(s, old=None):
    margin = V["margin"]
    if s["stress"] >= V["stress"] - margin * (old == "anxious"):
        return "anxious"
    if s["energy"] <= V["energy"] + margin * (old == "tired"):
        return "tired"
    if s["mood"] <= V["sad"] + margin * (old == "sad"):
        return "sad"
    extra = margin * (old == "excited")
    if s["mood"] >= V["excited"] - extra and s["motivation"] >= V["motivation"] - extra:
        return "excited"
    return "happy" if s["mood"] >= V["happy"] - margin * (old == "happy") else "neutral"


def calculate(state, temp, kind, intensity, repeat):
    rule = RULES["events"][kind]
    cfg = RULES["temperament"]
    factors = {}
    changes = {}
    new = {}
    for key, base in rule["base"].items():
        value = state[key]
        factor = 1
        if key in ("mood", "stress", "self_esteem"):
            factor += cfg["sensitivity"] * (temp.emotional_sensitivity - 50) / 100
            if (base > 0 if key == "stress" else base < 0):
                factor -= cfg["optimism"] * temp.optimism / 100
        factor = min(cfg["max"], max(cfg["min"], factor))
        saturation = (100 - value if base > 0 else value) / 100
        delta = base * RULES["intensity"][intensity] * factor * repeat * saturation
        cap = RULES["limits"][key]
        new[key] = round(min(100, max(0, value + min(cap, max(-cap, delta)))), 6)
        changes[key] = round(new[key] - value, 6)
        factors[key] = dict(base=base, temperament=factor, saturation=saturation, cap=cap)
    return new, changes, factors


def accepted(signal, text, recent):
    if not signal or not signal.evidence.strip() or signal.evidence not in text:
        return "neutral", "low"
    kind = signal.type
    # Цитата, обрезанная сразу после отрицания, не подтверждает полярность.
    if kind in ("compliment","insult","conflict","constructive_criticism"):
        starts = re.finditer(re.escape(signal.evidence.strip()), text)
        if all(re.search(r"\b(?:не|нет|ни)\s*$", text[:m.start()], re.I) for m in starts):
            return "neutral", "low"
    if re.search(r'если бы|мне сказали|цитат|сарказм|ирони|[«»"]|не хочу|не могу говорить|оставь меня|я не соглас|мне грустно|тяж[её]лый день', text, re.I):
        if kind != "user_distress":
            return "neutral", "low"
    # Оцениваем адресата в подтверждённой цитате, а не в соседнем предложении.
    if kind in ("insult", "conflict") and not re.search(
            r"\b(?:ты|тебя|тобой|тобою|тебе|тво(?:й|я|[её]\w*|и\w*|ю))\b", signal.evidence, re.I):
        return "neutral", "low"
    if kind == "reconciliation":
        last = next((r.event_type for r in recent if r.event_type in ("insult","conflict",kind)), None)
        if last in (None, kind):
            return "neutral", "low"
    return kind, signal.intensity


def clock(conn, key):
    return conn.exec_driver_sql("SELECT * FROM emotion_clock WHERE character_id=?", (key,)).mappings().first()


def game_now(conn, key):
    hours = conn.exec_driver_sql("SELECT hours FROM game_clock WHERE character_id=?", (key,)).scalar()
    return datetime.now(timezone.utc) + timedelta(hours=hours or 0)


def initialize_clock(conn, key, at, state):
    minute = at.replace(second=0, microsecond=0)
    conn.exec_driver_sql("""INSERT INTO emotion_clock(character_id,recovered_at,visual)
                            VALUES (?,?,?) ON CONFLICT(character_id) DO UPDATE SET visual=excluded.visual
                            WHERE emotion_clock.visual=''""", (key,minute.isoformat(),visual(state)))


def recover(db, conn, person, at, sleeping):
    """Единая сетка UTC. Сохраняем только итог отрезка, независимо от числа шагов."""
    key = person.profile.id
    row = clock(conn,key)
    cursor = datetime.fromisoformat(row.recovered_at)
    end = at.replace(second=0,microsecond=0)
    if cursor >= end:
        return
    where = db.states.c.character_id == key
    state = dict(conn.execute(select(db.states).where(where)).mappings().one())
    cfg = RULES["recovery"]
    base = person.initial_state
    previous = row.visual
    factors = {p:(1-cfg[p])**(1/60) for p in ("mood","stress")}
    reason = row.recovery_reason
    minute = timedelta(minutes=1)
    while cursor < end:
        asleep = sleeping(cursor)
        rate = cfg["sleep" if asleep else "awake"]
        energy = round(max(0,min(100,state["energy"]+rate/60)),10)
        if energy != state["energy"]:
            reason = "Сон помог восстановить силы" if asleep else "За время бодрствования сил стало меньше"
        state["energy"] = energy
        relaxing = state["stress"] > base.stress + .1
        improving = state["mood"] < base.mood - .1
        for p,factor in factors.items():
            target = getattr(base,p)
            state[p] = round(target+(state[p]-target)*factor,10)
        previous = visual(state,previous)
        cursor += minute
    if relaxing:
        reason = "Со временем напряжение ослабло"
    elif improving:
        reason = "Со временем настроение улучшилось"
    conn.execute(db.states.update().where(where).values(
        **{p:state[p] for p in ("mood","stress","energy")}))
    conn.exec_driver_sql("""UPDATE emotion_clock SET recovered_at=?,visual=?,recovery_reason=?
                           WHERE character_id=?""",(end.isoformat(),previous,reason,key))


def active_reaction(row, at):
    if row and row.started and datetime.fromisoformat(row.started) <= at < datetime.fromisoformat(row.ends):
        return row.reaction
    return None


def apply_event(db, conn, person, source, uid, kind=None, intensity="medium", user=None, signal=None, at=None, verified=False):
    from database import now
    key = person.profile.id
    events = db.events
    log = select(events).where(events.c.character_id == key).order_by(events.c.id.desc())
    existing = conn.execute(log.where(events.c.source_type == source, events.c.source_id == uid)).first()
    if existing:
        return existing.immediate_reaction
    repeat = 1
    count = identical = 0
    if source == "conversation":
        recent = conn.execute(log.where(events.c.source_type == source).limit(RULES["window"])).all()
        if verified:
            kind, intensity = signal.type, signal.intensity
        else:
            kind, intensity = accepted(signal, user.text, recent)
        count = sum(r.event_type == kind for r in recent)
        texts = conn.scalars(select(db.messages.c.text).where(
            db.messages.c.id.in_([r.source_message_id for r in recent])))
        identical = sum(t.strip().casefold() == user.text.strip().casefold() for t in texts)
        weights = RULES["repeat"]
        repeat = weights[min(count,len(weights)-1)] * RULES["duplicate"] ** identical
    elif source not in ("system","life_event") or kind not in LIFE:
        raise ValueError("Неизвестное событие")
    where = db.states.c.character_id == key
    row = conn.execute(select(db.states).where(where)).mappings().one()
    state = {k: row[k] for k in RULES["limits"]}
    at = at or game_now(conn,key)
    runtime = clock(conn,key)
    if not runtime:
        initialize_clock(conn,key,at,state)
        runtime = clock(conn,key)
    old = visual(state,runtime.visual)
    new, changes, factors = calculate(state, person.temperament, kind, intensity, repeat)
    rule = RULES["events"][kind]
    reason = None
    for field, up, down in [
        ("stress","напряжение выросло","стало спокойнее"),
        ("mood","настроение улучшилось","настроение ухудшилось"),
        ("energy","прибавилось сил","сил стало меньше"),
        ("motivation","прибавилось желания действовать","мотивация снизилась"),
        ("trust","доверие выросло","доверие снизилось"),
        ("self_esteem","уверенности стало больше","уверенности стало меньше")]:
        if changes[field]:
            reason = rule["label"] + " · " + (up if changes[field] > 0 else down)
            break
    if kind == "user_distress" and not identical:
        reason = "Переживания собеседника вызвали беспокойство"
    conn.execute(db.states.update().where(where).values(**new))
    reaction = rule["reaction"]
    if "mild_reaction" in rule:
        # Изменения уже учитывают темперамент, интенсивность, насыщение и повторы.
        impact = max(changes["stress"], -changes["self_esteem"], -changes["mood"])
        if impact < rule["impact_threshold"]:
            reaction = rule["mild_reaction"]
    # Повтор не продлевает ту же реакцию, но может сменить противоположную.
    if identical and active_reaction(runtime, at) in (None, reaction):
        reaction = None
    start = end = None
    if reaction:
        minutes = RULES["minutes"][reaction] * RULES["intensity"][intensity]
        start, end = at.isoformat(), (at+timedelta(minutes=minutes)).isoformat()
        conn.exec_driver_sql("UPDATE emotion_clock SET reaction=?,started=?,ends=? WHERE character_id=?",
                             (reaction,start,end,key))
    conn.exec_driver_sql("UPDATE emotion_clock SET visual=? WHERE character_id=?", (visual(new,old),key))
    conn.execute(events.insert().values(character_id=key, source_id=uid, source_type=source,
        reaction_start=start, reaction_end=end,
        source_message_id=user.id if user else None, event_type=kind, intensity=intensity,
        previous_state=state, new_state=new, applied_changes=changes, previous_visual_emotion=old,
        visual_emotion=visual(new,old), immediate_reaction=reaction, explanation=reason,
        applied_modifiers=dict(fields=factors, intensity=RULES["intensity"][intensity],
                               repetition=repeat, count=count, identical=identical),
        rules_version=RULES["version"], created_at=now()))
    return reaction


def public(db, key, at=None):
    e = db.events.c
    with db.engine.connect() as conn:
        log = select(e.visual_emotion, e.explanation).where(e.character_id == key).order_by(e.id.desc())
        runtime = clock(conn,key)
        reaction = active_reaction(runtime,at or game_now(conn,key))
        state = conn.execute(select(db.states).where(db.states.c.character_id==key)).mappings().one()
        reasons = conn.execute(log.where(e.explanation.is_not(None)).limit(3)).all()
    current = visual(state,runtime.visual if runtime else None)
    explanations = [r.explanation for r in reasons]
    if runtime and runtime.recovery_reason:
        explanations.append(runtime.recovery_reason)
    ending = "а" if key == "sofia" else ""
    labels = dict(happy="В хорошем настроении", neutral="Спокойно", anxious="Немного тревожно",
                  sad="Немного грустно", excited="Воодушевлен"+ending, tired="Немного устал"+ending,
                  angry="Сердится", embarrassed="Смущен"+ending)
    return dict(character_id=key, current_emotion=current, mood_label=labels[current],
                immediate_reaction=reaction, reaction_label=labels.get(reaction),
                reasons=explanations)


def demo_evaluation(line):
    """Только для демо. Разбираем простую оценку с явным адресатом."""
    clause = re.sub(r"^(?:если честно, |мне кажется, |по-моему, )+", "", line)
    # Сначала определяем объект оценки, затем полярность сказуемого.
    for frame in (r"ты (?:меня )?(.+)", r"(?:я )?(.+) тебя",
                  r"у тебя (.+?)(?: к [а-я]+)?", r"мне (.+) тво[а-я]+ [а-я]+"):
        direct = re.fullmatch(frame, clause)
        if direct:
            break
    else:
        return None
    predicate = re.fullmatch(
        r"(?P<neg>не |нет )?(?:есть )?(?:(?:очень|совершенно|абсолютно|такая|такой) )?"
        r"(?P<word>[а-я]+)", direct[1])
    if not predicate:
        return None
    word, negative = predicate["word"], bool(predicate["neg"])
    if re.fullmatch(r"бездарн\w*|никчемн\w*|идиот\w*", word):
        return "neutral" if negative else "insult"
    if re.fullmatch(r"раздражаешь|бесишь|ненавижу|презираю", word):
        return "neutral" if negative else "conflict"
    if re.fullmatch(r"талант(?:а|лив\w*)?|способност\w*|дар[а]?|радуешь|вдохновляешь|нравится|нравятся|люблю", word):
        return "constructive_criticism" if negative else "compliment"


def demo(ctx):
    text = ctx.history[-1]["content"]
    line = text.lower().replace("ё","е").strip(" !?.")
    outgoing = ctx.outgoing
    if line == "как твои дела":
        reaction = (ctx.life or {}).get("reaction")
        feelings = {"neutral":"сейчас спокойно", "happy":"мне сейчас радостно", "excited":"столько идей сейчас!",
                    "embarrassed":"я ещё немного смущаюсь", "sad":"мне пока грустно",
                    "anxious":"немного волнуюсь", "angry":"я пока сержусь"}
        if reaction in feelings:
            phrase = feelings[reaction]
            return [phrase.capitalize() if outgoing else phrase], None
        if (ctx.life or {}).get("visual") == "tired":
            return ["Немного устала, хочу отдохнуть" if outgoing else "устал немного. хочется тишины"], None
        if ctx.state["stress"] >= 70:
            return ["Немного на взводе сегодня" if outgoing else "пока напряжённо"], None
        if ctx.state["mood"] < 32:
            return ["Сегодня тихо, отдыхаю" if outgoing else "так себе. гитару даже не брал"], None
        return ["Хорошо) Думаю куда выбраться с камерой" if outgoing else "получше. думаю поиграть немного"], None
    kind = demo_evaluation(line) if not text.rstrip().endswith("?") else None
    if kind:
        answer = {"compliment": "Ой, ты меня смущаешь)" if outgoing else "даже смутился. спасибо",
                  "insult": "Мне неприятно такое слышать" if outgoing else "давай без оскорблений",
                  "conflict": "Что тебя так задело?",
                  "constructive_criticism": "А что именно тебе не понравилось?",
                  "neutral": "Понял" + ("а" if outgoing else "")}[kind]
        return [answer if outgoing else answer.lower()], Signal(
            type=kind, intensity="medium", evidence=text[:160])
    for pattern, kind, sofia, mark in [
        ("ты мне нравишься", "compliment","Ой, ты меня смущаешь)","даже смутился. спасибо"),
        ("я верю в тебя","support","Спасибо, мне это было важно","спасибо. правда полегче"),
        ("у тебя .*получится","encouragement","Попробую тогда!","начну с одной песни, пожалуй"),
        ("спасибо, что .*выслушал","gratitude","Рада, что ты поделился этим","да всегда пожалуйста"),
        ("расскажи про свои увлечения|расскажи.*гитар|про твою музыку|о твоей музыке","interest","Я люблю снимать людей на улицах, особенно вечером","играю на гитаре. хочу записать альбом"),
        ("мне кажется, .*ошибаешься","constructive_criticism","А где именно?","в чём именно?"),
        ("я с тобой ссорюсь|я злюсь на тебя","conflict","Давай разберёмся, что случилось?","а что произошло?"),
        ("извини","reconciliation","Спасибо, что говоришь об этом","ладно, проехали"),
        (".*(тяжелый день|грустно)","user_distress","Хочешь рассказать, что случилось?","я слушаю, если хочется рассказать"),
        ("я сегодня выиграл","good_news","Ого, поздравляю!","круто, поздравляю"),
        ("шутка дня","friendly_joke","ахах)","хах")]:
        if re.match(pattern,line):
            return [sofia if outgoing else mark], Signal(type=kind,intensity="medium",evidence=text[:160])
    return None
