import json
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
    if re.search(r'если бы|мне сказали|цитат|сарказм|ирони|[«»"]|не хочу|не могу говорить|оставь меня|ты не |я не соглас|мне грустно|тяж[её]лый день', text, re.I):
        if kind != "user_distress":
            return "neutral", "low"
    if kind in ("insult", "conflict") and not re.search(r"\b(ты|тебя|тобой|твой|тебе)\b", text, re.I):
        return "neutral", "low"
    if kind == "reconciliation":
        last = next((r.event_type for r in recent if r.event_type in ("insult","conflict",kind)), None)
        if last in (None, kind):
            return "neutral", "low"
    return kind, signal.intensity


def apply_event(db, conn, person, source, uid, kind=None, intensity="medium", user=None, signal=None):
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
    previous = conn.execute(log.limit(1)).first()
    old = visual(state, previous.visual_emotion if previous else None)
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
    conn.execute(db.states.update().where(where).values(**new))
    conn.execute(events.insert().values(character_id=key, source_id=uid, source_type=source,
        source_message_id=user.id if user else None, event_type=kind, intensity=intensity,
        previous_state=state, new_state=new, applied_changes=changes, previous_visual_emotion=old,
        visual_emotion=visual(new,old), immediate_reaction=rule["reaction"], explanation=reason,
        applied_modifiers=dict(fields=factors, intensity=RULES["intensity"][intensity],
                               repetition=repeat, count=count, identical=identical),
        rules_version=RULES["version"], created_at=now()))
    return rule["reaction"]


def public(db, key, reaction=None):
    e = db.events.c
    with db.engine.connect() as conn:
        log = select(e.visual_emotion, e.explanation).where(e.character_id == key).order_by(e.id.desc())
        last = conn.execute(log.limit(1)).first()
        reasons = conn.execute(log.where(e.explanation.is_not(None)).limit(3)).all()
    current = last.visual_emotion if last else visual(db.state(key))
    ending = "а" if key == "sofia" else ""
    labels = dict(happy="В хорошем настроении", neutral="Спокойно", anxious="Немного тревожно",
                  sad="Немного грустно", excited="Воодушевлен"+ending, tired="Немного устал"+ending,
                  angry="Сердится", embarrassed="Смущен"+ending)
    return dict(character_id=key, current_emotion=current, mood_label=labels[current],
                immediate_reaction=reaction, reaction_label=labels.get(reaction),
                reaction_duration_ms=V["duration_ms"], reasons=[r.explanation for r in reasons])


def demo(ctx):
    text = ctx.history[-1]["content"]
    line = text.lower().replace("ё","е").strip(" !?.")
    outgoing = ctx.outgoing
    if line == "как твои дела":
        if ctx.state["stress"] >= 70:
            return ["Немного на взводе сегодня" if outgoing else "пока напряжённо"], None
        if ctx.state["mood"] < 32:
            return ["Сегодня тихо, отдыхаю" if outgoing else "так себе. гитару даже не брал"], None
        return ["Хорошо) Думаю куда выбраться с камерой" if outgoing else "получше. думаю поиграть немного"], None
    for pattern, kind, sofia, mark in [
        ("ты (очень талантлив|мне нравишься)", "compliment","Ой, ты меня смущаешь)","даже смутился. спасибо"),
        ("я верю в тебя","support","Спасибо, мне это было важно","спасибо. правда полегче"),
        ("у тебя .*получится","encouragement","Попробую тогда!","начну с одной песни, пожалуй"),
        ("спасибо, что .*выслушал","gratitude","Рада, что ты поделился этим","да всегда пожалуйста"),
        ("расскажи про свои увлечения|расскажи.*гитар|про твою музыку|о твоей музыке","interest","Я люблю снимать людей на улицах, особенно вечером","играю на гитаре. хочу записать альбом"),
        ("мне кажется, .*ошибаешься","constructive_criticism","А где именно?","в чём именно?"),
        ("ты идиот","insult","Мне неприятно такое слышать","давай без оскорблений"),
        ("я с тобой ссорюсь|я злюсь на тебя","conflict","Давай разберёмся, что случилось?","а что произошло?"),
        ("извини","reconciliation","Спасибо, что говоришь об этом","ладно, проехали"),
        (".*(тяжелый день|грустно)","user_distress","Хочешь рассказать, что случилось?","я слушаю, если хочется рассказать"),
        ("я сегодня выиграл","good_news","Ого, поздравляю!","круто, поздравляю"),
        ("шутка дня","friendly_joke","ахах)","хах")]:
        if re.match(pattern,line):
            return [sofia if outgoing else mark], Signal(type=kind,intensity="medium",evidence=text[:160])
    return None
