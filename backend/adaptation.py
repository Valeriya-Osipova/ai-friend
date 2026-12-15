"""Настройки общения, журнал и пересчёт оценок внутри транзакции SQLite."""
import json
import re
from contextlib import contextmanager
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from config import ROOT
from schemas import AdaptationSignal, ChatResult

CONFIG = json.loads((ROOT / "adaptation.json").read_text("utf8"))
TOPICS = CONFIG["topics"]
LABELS = CONFIG["labels"]
ONCE = re.compile(r"сейчас|этот раз|в этот раз|разово|только сегодня|один раз|этот ответ|в этом ответе|^ответь\b|^расскажи\b", re.I)
LESS = re.compile(r"короч|крат|сократ|меньш|реже|не хочу|не задавай|не обсужда|не пиши|без |убери|хватит|перестань", re.I)
MORE = re.compile(r"подроб|длинн|разв[её]рнут|больш|чаще|добав|повыс|увелич", re.I)
PARAMS = {
    "length":r"короч|крат|подроб|длинн|разв[её]рнут|длин[ау]|длин[ыо]|сократ",
    "questions":r"вопрос|спрашива",
    "emoji":r"эмод|смайл",
    "humor":r"шут|юмор",
    "initiative":r"перв[аы]|инициатив|пиши сам|писать сам",
}


def topics(text):
    return [name for name, stems in TOPICS.items()
            if re.search(r"\b(?:"+stems+")", text, re.I)]


def bounds(key):
    cfg = CONFIG.get(key, CONFIG["mark"])
    default, low, high = cfg["topic"]
    return {p:cfg[p] for p in LABELS} | {
        name:[cfg["favorites"].get(name,default),low,high] for name in TOPICS}


def settings(conn,key):
    row = conn.exec_driver_sql("SELECT generation, settings FROM adaptation WHERE character_id=?", (key,)).first()
    values = {p:v[0] for p,v in bounds(key).items()}
    return (row.generation,values | json.loads(row.settings)) if row else (0,values)


def topic_groups(values):
    preferred = sorted(TOPICS,key=values.get,reverse=True)
    return [t for t in preferred[:3] if values[t]>.3], [t for t in preferred if values[t]<=.3]


def guidance(values, *, initiative=False):
    style = ", ".join(f"{label} {values[p]:.2f}" for p,label in LABELS.items())
    high, low = topic_groups(values)
    favorite = ", ".join(f"{t} {values[t]:.2f}" for t in high)
    avoid = ", ".join(low)
    base = (f"Стиль 0–1 в рамках характера и настроения. {style}. Длина от фразы до деталей. "
            f"Ближе темы: {favorite}. Не начинай: {avoid or 'нет ограничений'}.")
    if initiative:
        return base
    return (base + " Настройки важнее прошлых просьб. Разовую учти сейчас. "
            "adaptation_signals: только последняя реплика, evidence дословно. "
            "Устойчивые просьбы increase/decrease, разовая once, своя тема topic/interest, иначе [].")


def apply(conn,key,source,reason,mid=None,changes=None,rating=None):
    sql = conn.exec_driver_sql
    generation, old = settings(conn,key)
    limits = bounds(key)
    values = old.copy()
    if source=="reset":
        generation += 1
        sql("UPDATE adaptation_inputs SET active=0 WHERE character_id=? AND active=1",(key,))
        values = {p:v[0] for p,v in limits.items()}
    else:
        if source=="feedback":
            sql("UPDATE adaptation_inputs SET active=0 WHERE message_id=? AND source='feedback'",(mid,))
        for parameter, amount in (changes or {}).items():
            sql("""INSERT OR IGNORE INTO adaptation_inputs
                (character_id,generation,source,parameter,amount,message_id,rating,reason)
                VALUES (?,?,?,?,?,?,?,?)""",(key,generation,source,parameter,amount,mid,rating,reason))
        # Replay in order so reversing a clipped vote also respects later slider overrides.
        values = {p:v[0] for p,v in limits.items()}
        for p,kind,amount in sql("""SELECT parameter,source,amount FROM adaptation_inputs
                WHERE character_id=? AND generation=? AND active=1 AND parameter IS NOT NULL ORDER BY id""",
                (key,generation)):
            _,low,high = limits[p]
            target = amount if kind=="slider" else values[p]+amount
            values[p] = round(max(low,min(high,target)),2)
    sql("""INSERT INTO adaptation VALUES (?,?,?) ON CONFLICT(character_id)
           DO UPDATE SET settings=excluded.settings,generation=excluded.generation""",
        (key,generation,json.dumps(values)))
    for p,value in values.items():
        if old[p]!=value:
            explanation = reason
            if source=="feedback":
                explanation = CONFIG["reasons"][reason][0] if reason else (
                    "Понравилась тема" if rating==1 else "Оценка изменена" if rating else "Оценка отменена")
                if rating and p not in changes:
                    explanation = "Предыдущая оценка заменена"
            sql("""INSERT INTO adaptation_history
                (character_id,generation,parameter,source,previous,current,reason,message_id)
                VALUES (?,?,?,?,?,?,?,?)""",(key,generation,p,source,old[p],value,explanation,mid))


def signals(conn,user,items):
    if not items or ONCE.search(user.text) or re.search(r"если бы|цитирую|«|не (?:надо|нужно) (?:чаще|реже)",user.text,re.I):
        return
    seen = set()
    for signal in items:
        text = signal.evidence
        if not text.strip() or text not in user.text or signal.action=="once":
            continue
        interest = signal.action=="interest"
        if signal.parameter=="topic":
            params = topics(text)
            if interest and (LESS.search(user.text) or re.search(r"не люблю|не нравится|не интерес",user.text,re.I)):
                continue
        elif interest or not re.search(PARAMS[signal.parameter],text,re.I):
            continue
        else:
            params = [signal.parameter]
        if not interest and not (LESS if signal.action=="decrease" else MORE).search(text):
            continue
        if interest and MORE.search(text):
            continue
        kind = "interest" if interest else "explicit"
        amount = CONFIG["steps"][kind] * (-1 if signal.action=="decrease" else 1)
        for p in params:
            if p in seen:
                continue
            seen.add(p)
            reason = "Вы подняли тему" if interest else "По вашей просьбе"
            apply(conn,user.character_id,kind,reason,user.id,{p:amount})


def demo(ctx):
    text = ctx.history[-1]["content"]
    if not ctx.style:
        return
    if text.lower().strip(" !?.")=="расскажи о себе":
        short = "Я фотограф из Барселоны." if ctx.outgoing else "я из Питера, играю на гитаре."
        detail = " Люблю ловить утренний свет на улицах." if ctx.outgoing else " иногда записываю свои мелодии."
        extra = " Сейчас отбираю фотографии для серии." if ctx.outgoing else " пробую разные варианты припева."
        length = ctx.style["length"]
        base = bounds(ctx.character_id)["length"][0]
        return ChatResult(messages=[short+(detail if length>=base else "")+(extra if length>base else "")])
    if len(text)>180:
        return
    params = [p for p,pattern in PARAMS.items() if re.search(pattern,text,re.I)]
    if not params and topics(text):
        params = ["topic"]
    direction = "decrease" if LESS.search(text) else "increase" if MORE.search(text) else None
    if params and direction and not ONCE.search(text):
        return ChatResult(messages=["Хорошо, учту)" if ctx.outgoing else "ладно, учту"],
            adaptation_signals=[AdaptationSignal(parameter=p,action=direction,evidence=text) for p in params])


class Slider(BaseModel):
    parameter: str
    value: float = Field(ge=0,le=1,allow_inf_nan=False)


class Vote(BaseModel):
    rating: Literal[-1,0,1]
    reason: str | None = None


def snapshot(conn,key):
    generation, values = settings(conn,key)
    sql = conn.exec_driver_sql
    history = sql("""SELECT parameter,previous,current,reason,created_at FROM adaptation_history
                     WHERE character_id=? AND generation=? ORDER BY id DESC LIMIT 6""",(key,generation))
    votes = sql("""SELECT message_id,rating,reason FROM adaptation_inputs
                   WHERE character_id=? AND source='feedback' AND active=1""",(key,))
    return dict(values=values,limits=bounds(key),labels=LABELS,history=history.mappings().all(),
                reasons={k:v[0] for k,v in CONFIG["reasons"].items()},
                votes={mid:dict(rating=r,reason=reason) for mid,r,reason in votes})


def mount_adaptation(app,db,services,lookup):
    root = "/api/characters/{character_id}/adaptation"

    @contextmanager
    def write(key):
        lookup(key)
        lock = services[key].sending
        if not lock.acquire(blocking=False):
            raise HTTPException(409,"Дождитесь окончания ответа.")
        try:
            with db.engine.begin() as conn:
                conn.exec_driver_sql("BEGIN IMMEDIATE")
                yield conn
        finally:
            lock.release()

    @app.get(root)
    def read(character_id:str):
        lookup(character_id)
        with db.engine.connect() as conn:
            return snapshot(conn,character_id)

    @app.patch(root)
    def adjust(character_id:str, body:Slider):
        with write(character_id) as conn:
            if body.parameter not in bounds(character_id):
                raise HTTPException(422,"Неизвестный параметр")
            apply(conn,character_id,"slider","Настройка вручную",changes={body.parameter:body.value})
            return snapshot(conn,character_id)

    @app.delete(root)
    def reset(character_id:str):
        with write(character_id) as conn:
            apply(conn,character_id,"reset","Сброс настроек")
            return snapshot(conn,character_id)

    @app.put(root+"/{message_id}")
    def vote(character_id:str,message_id:int,body:Vote):
        with write(character_id) as conn:
            sql = conn.exec_driver_sql
            row = sql("""SELECT a.text,u.text AS question FROM messages a LEFT JOIN messages u
                ON a.character_id=u.character_id AND a.client_message_id=u.client_message_id AND u.author='user'
                WHERE a.character_id=? AND a.author='assistant' AND a.status='sent' AND a.id=?""",
                (character_id,message_id)).first()
            if not row:
                raise HTTPException(404,"Ответ не найден")
            if body.reason and (body.rating!=-1 or body.reason not in CONFIG["reasons"]):
                raise HTTPException(422,"Недопустимая причина")
            old = sql("""SELECT rating,reason FROM adaptation_inputs WHERE message_id=?
                         AND active=1 AND source='feedback'""",(message_id,)).first()
            if old == (body.rating,body.reason) or (not old and not body.rating):
                return snapshot(conn,character_id)
            reason = body.reason
            parameter, direction = ("topic",1) if body.rating==1 else (None,0)
            if reason:
                _,parameter,direction = CONFIG["reasons"][reason]
            if parameter=="topic":
                matched = topics(row.text) or topics(row.question or "")
                parameter = matched[0] if matched else None
            changes = {parameter:direction*CONFIG["steps"]["feedback"]} if body.rating else {}
            apply(conn,character_id,"feedback",reason,message_id,changes,body.rating)
            return snapshot(conn,character_id)
