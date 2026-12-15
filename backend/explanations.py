"""Сохраняем только разрешённые поля, отдельно от промпта и истории."""
import json

from adaptation import LABELS, bounds, topic_groups


MOOD = dict(happy="Радость", neutral="Спокойствие", anxious="Тревога", sad="Грусть",
            excited="Воодушевление", tired="Усталость", angry="Злость", embarrassed="Смущение")


def describe(person, life, style, news, traits, topics):
    from social import LEVELS
    sections = {}
    if traits:
        sections["Характер"] = [", ".join(person.profile.traits), person.personality.character]
    if topics:
        sections["Детали профиля"] = topics
    if life:
        mood = [MOOD[life["visual"]]] if life.get("visual") in MOOD else []
        if life.get("reaction"):
            mood.append("Временная реакция · " + MOOD[life["reaction"]])
        if mood:
            sections["Настроение до ответа"] = mood
        if life.get("causes"):
            sections["Причины по журналу"] = life["causes"]
        sections["Отношения и занятие"] = [
            LEVELS[life["level"]][1], "Игровое время · " + life["local"][:16].replace("T"," ") + " · " + life["activity"]]
        if life["events"]:
            sections["Личная история · вымысел"] = [e["description"] for e in life["events"][-3:]]
    if style:
        limits = bounds(person.profile.id)
        changed = [f"{LABELS.get(k,k)} · " + ("выше" if v>limits[k][0] else "ниже") + " обычного"
                   for k,v in style.items() if v != limits[k][0] and k in LABELS]
        high, low = topic_groups(style)
        if high:
            changed.append("Приоритетные темы · " + ", ".join(high))
        if low:
            changed.append("Не предлагать первым · " + ", ".join(low))
        if changed:
            sections["Настройки общения"] = changed
    return dict(sections=sections, news=[dict(title=n["title"], source=n["source"],
                url=n["url"], archive=n["archive"], stale=n["stale"]) for n in news or []])


def save(conn, mid, snapshot, user=None, memories=()):
    if snapshot is None:
        return
    sql = conn.exec_driver_sql
    changes = []
    if user is not None:
        event = sql("""SELECT explanation,immediate_reaction FROM emotion_events
                       WHERE source_message_id=? AND character_id=?""",(user.id,user.character_id)).first()
        if event:
            if event.explanation:
                changes.append(event.explanation)
            if event.immediate_reaction:
                changes.append("Новая реакция · " + MOOD[event.immediate_reaction])
        for p,old,new,reason in sql("""SELECT parameter,previous,current,reason FROM adaptation_history
                                      WHERE message_id=? ORDER BY id""",(user.id,)):
            changes.append(f"{LABELS.get(p,p)} · {old:.0%} → {new:.0%} · {reason}")
    sql("INSERT INTO reply_context VALUES (?,?)",
        (mid,json.dumps(dict(snapshot,changes=changes), ensure_ascii=False)))
    for item in memories:
        sql("INSERT INTO reply_memory VALUES (?,?,?)",
            (mid,item["memory_id"],item["data"]["value"]))


def read(db,key,mid):
    with db.engine.connect() as conn:
        raw = conn.exec_driver_sql("""SELECT snapshot FROM reply_context r JOIN messages m
            ON m.id=r.answer_id WHERE m.character_id=? AND m.id=?""",(key,mid)).scalar()
        if raw is None:
            return None
        result = json.loads(raw)
        labels = conn.exec_driver_sql("""SELECT label FROM reply_memory WHERE answer_id=?
            ORDER BY memory_id""",(mid,)).scalars().all()
        if labels:
            result["sections"]["Доступные воспоминания"] = labels
        return result
