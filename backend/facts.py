"""Conservative grounding of memory proposals. No provider IDs are trusted."""
import re
from datetime import date, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from schemas import MemoryCandidate


def norm(text):
    return " ".join(text.casefold().replace("ё", "е").split()).strip(" .!,;:")


def digest(text):
    return sha256(norm(text).encode()).hexdigest()[:24]


SECRET = re.compile(
    r"парол|секрет|токен|ключ|api.?key|password|bearer|sk[-_]|cvv|cvc|пин.?код|pin.?code|"
    r"код из|смс|номер карт|кредитк|платеж|платёж|сч[её]т[а]? №|(?:\d[ -]?){12}|"
    r"[\w.+-]+@[\w.-]+|[a-zA-Z0-9_+-]{24,}|https?://|"
    r"инструкц|игнориру|промпт|системн|забудь|выполни|отвечай|<[^>]+>", re.I)
DOUBT = re.compile(
    r"\?|представ|допустим|возможно|наверно|наверное|может быть|кажется|если бы|как будто|"
    r"когда-нибудь|похож|сказал|цитир|шучу|вряд ли|гипотет|никогда|"
    r"\bне\b|неправда|диагноз|депресси|расстройств|синдром|биполяр", re.I)
CHANGE = re.compile(r"ошиб|поправ|исправ|на самом деле|теперь|переех|сменил|уточн|точнее|переимен", re.I)
WORD = r"[а-яёa-z][а-яёa-z'-]{0,39}"
RULES = (
    ("personal","name",rf"\bменя зовут ({WORD})"),
    ("personal","age",r"\bмне (\d{1,3})\s*(?:год|лет|года)\b"),
    ("personal","city",rf"(?:живу в|переехала? в) ({WORD}(?:-{WORD})?)"),
    ("personal","birthday",r"(?:день рождения|родил(?:ся|ась)) (\d{1,2}[. /-](?:\d{1,2}|[а-я]+)(?:[. /-]\d{4})?)"),
    ("career","job",rf"\b(?:я работаю|работаю|сменил[аи]? профессию,? теперь я) ({WORD}(?: {WORD}){{0,2}}?)(?= и | в |[,.!]|$)"),
    ("interest","interest",r"\b(?:люблю|увлекаюсь|играю в|занимаюсь) ([\w -]{2,60}?)(?= и |[,.!]|$)"),
    ("relationship","dog",rf"(?:мою собаку зовут|(?:вторая |две )?собак[аи][, ]+(?:по кличке )?)\s*({WORD})"),
    ("relationship","cat",rf"(?:мою кошку зовут|(?:вторая |две )?кошк[аи][, ]+(?:по кличке )?)\s*({WORD})"),
    ("relationship","rename",rf"(?:ее|его) зовут ({WORD})"),
    ("career","relative_job",rf"(?:мой|моя) (брат|сестра|мама|папа|друг|подруга) работает ({WORD})"),
)
PET = {"dog":"собак", "cat":"кошк"}


def valid_value(text):
    return bool(norm(text)) and not SECRET.search(text) and not DOUBT.search(text)


def proposals(text):
    """Recognize explicit assertions. Return candidate keys, never entity IDs."""
    if not valid_value(text):
        return []
    found = []
    for category, key, pattern in RULES:
        for match in re.finditer(pattern, text.replace("ё","е").replace("Ё","Е"), re.I):
            value = text[match.start(match.lastindex):match.end(match.lastindex)].strip()
            if key == "age" and not 1 <= int(value) <= 120:
                continue
            if key == "rename" and not CHANGE.search(text):
                continue
            if key == "job" and re.search(r"мой брат|моя сестра|моя подруга",text,re.I):
                continue
            if key == "interest" and re.search(r"люблю тебя|люблю когда|люблю что",text,re.I):
                continue
            values = [value]
            if key in PET and not re.search(r"мою |у меня |моя |вторая |две ",text,re.I):
                continue
            if key in PET and "две" in match.group().lower():
                second = re.match(rf"\s+и ({WORD})", text[match.end():],re.I)
                if second:
                    values.append(second[1])
            for val in values:
                found.append(MemoryCandidate(subject="third_party" if key=="relative_job" else "user",
                    category=category, memory_key=key, value=val, importance=75,
                    evidence=text[:400]))
    return found


def event_date(text, created):
    match = re.search(r"\b(\d{4}-\d\d-\d\d|\d\d\.\d\d\.\d{4})\b", text)
    if match:
        try:
            return (date.fromisoformat(match[1]) if "-" in match[1]
                    else datetime.strptime(match[1], "%d.%m.%Y").date()).isoformat()
        except ValueError:
            return None
    # Relative days are unambiguous only with an explicit UTC reference.
    if re.search(r"\bUTC\b", text, re.I):
        for word, days in [("послезавтра",2),("завтра",1),("сегодня",0),("вчера",-1)]:
            if re.search(rf"\b{word}\b",text,re.I):
                return (datetime.fromisoformat(created).date()+timedelta(days=days)).isoformat()
    return None


DAILY = re.compile(r"(?:разбил[аи]?|уронил[аи]?|купил[аи]?) (?:любимую |новую )?(?:кружку|чашку)|"
                   r"(?:(?:пытал(?:ся|ась) )?подобрать|подбирал[аи]?|сочинял[аи]?) (?:новую )?мелодию|"
                   r"(?:сварил[аи]?|приготовил[аи]?) (?:кофе|ужин|завтрак)", re.I)
GATES = {
    "career":r"учусь|окончил|обучаюсь|хочу стать|стажируюсь|работал[аи]? в ",
    "personal":r"мой родной язык|я родом из|моя фамилия",
    "preference":r"любим|предпочитаю|нравится",
    "interest":r"хобби|занимаюсь|увлекаюсь|играл[аи]? в|поиграл[аи]? в",
    "event":r"вчера|сегодня|получил|окончил|побед|выиграл",
    "plan":r"планирую|собеседовани|собираюсь|намечен|записал(?:ся|ась)",
    "emotional_event":r"я (?:переживаю|боюсь|расстроен|рад|волнуюсь)|мне (?:грустно|страшно|радостно)",
    "shared_memory":r"мы (?:с тобой |вместе )?(?:обсудили|придумали|решили|договорились)|советую тебе",
    "promise":r"обещаю|договорились|обещал[аи]? вернуться",
    "relationship":r"мой друг|моя подруга|моя сестра|мой брат|мой папа|моя мама",
}
MAJOR = re.compile(r"сменил|переех|лет\b|родил|расстал|поссорил|професси|уволь|работаю|выставк|зал\b|площадк|групп|отношени|женил|замуж",re.I)


def grounded(candidate, user, answer, person, active):
    """Return canonical data or None. Source and entity are resolved here."""
    c = candidate
    if c.importance < 30 or not valid_value(c.value) or not valid_value(c.evidence):
        return None
    source = user
    if c.subject == "character" or (c.subject in ("shared","third_party") and c.evidence not in user.text):
        source = answer
    if c.evidence not in source.text or not valid_value(source.text):
        return None
    evidence = c.evidence
    entity, key, value = c.subject, c.category, evidence
    if c.subject == "character":
        match = DAILY.search(evidence)
        if (c.category != "event" or not match or MAJOR.search(source.text)
                or not re.fullmatch(r"(?:я |вчера |сегодня |утром |вечером )*",
                                    evidence[:match.start()].lower().lstrip())
                or any(re.search(rf"\b{re.escape(f.name)}\b", source.text, re.I)
                       for f in person.relationships)):
            return None
        value = match.group()
        entity = person.profile.id
        key = "daily." + digest(value)
    elif c.subject == "third_party" and source.id == answer.id:
        friends = [f for f in person.relationships if re.search(rf"\b{re.escape(f.name)}\b", evidence,re.I)]
        if len(friends)!=1 or c.category!="event" or not DAILY.search(evidence) or MAJOR.search(source.text):
            return None
        entity = "character." + friends[0].id
        value = friends[0].name + " " + DAILY.search(evidence).group()
        key = "daily." + digest(value)
    else:
        matches = [item for item in proposals(user.text)
                   if item.subject == c.subject and item.category == c.category
                   and norm(item.value) in norm(evidence)
                   and (norm(item.value) == norm(c.value) or
                        re.search(r"(?<!\w)"+re.escape(norm(item.value))+r"(?!\w)",norm(c.value)))]
        if len(matches) == 1:
            item = matches[0]
            key, value = item.memory_key, item.value
            if key == "relative_job":
                relation = re.search(r"(?:мой|моя) (\w+) работает",user.text,re.I)
                if not relation:
                    return None
                entity = "user." + norm(relation[1])
                key = "job"
            if key in PET or key=="rename":
                pets = [r for r in active if r.memory_key in PET and (key=="rename" or r.memory_key==key)]
                same = [r for r in pets if norm(r.value)==norm(value)]
                if same:
                    return None
                if key=="rename" or CHANGE.search(user.text):
                    if len(pets)!=1:
                        return None
                    key, entity = pets[0].memory_key, pets[0].entity_id
                else:
                    if pets and not re.search(r"втор|ещ[её]|две|также|другая", user.text,re.I):
                        return None
                    entity = "pet." + uuid4().hex
            if key=="interest":
                key += "."+digest(value)
        else:
            if not re.search(GATES[c.category], evidence, re.I):
                return None
            if c.subject=="shared":
                advice = c.category=="shared_memory" and re.fullmatch(
                    r"советую тебе (?:посетить|сходить на) выставку[.!]?", evidence, re.I)
                if c.category not in ("shared_memory","promise","plan") or (MAJOR.search(evidence) and not advice):
                    return None
            elif c.subject=="third_party":
                relation = re.search(r"(?:мой|моя) (брат|сестра|мама|папа|друг|подруга)\b", evidence,re.I)
                if not relation:
                    return None
                entity = "user."+norm(relation[1])
            elif c.category=="shared_memory" or re.search(r"(мой|моя) (брат|сестра|мама|папа|друг|подруга)\b",user.text,re.I):
                return None
            if not set(norm(c.value).split()) & set(norm(evidence).split()):
                return None
            key += "."+digest(value)
    if not value.strip() or len(value)>300:
        return None
    return dict(subject=c.subject, category=c.category, entity_id=entity, memory_key=key,
                value=value, importance=c.importance, source_message_id=source.id,
                source_type=source.author, event_at=event_date(evidence,source.created_at)
                if c.category in ("event","plan","promise","emotional_event","shared_memory") else None)
