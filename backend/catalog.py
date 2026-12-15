from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

from config import ROOT
from schemas import ChatResult

Score = Annotated[int, Field(ge=0, le=100)]
Identifier = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]


class Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True, str_min_length=1)


class Profile(Record):
    id: Identifier
    name: str
    surname: str
    age: int = Field(ge=18, le=100)
    gender: str
    city: str
    country: str
    timezone: str
    job: str
    education: str
    bio: str
    interests: list[str] = Field(min_length=1)
    traits: list[str] = Field(min_length=1)
    confidant: Identifier
    childhood: str
    family: str
    past: str
    situation: str
    goals: str
    dream: str

    @field_validator("timezone")
    @classmethod
    def check_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Неизвестный часовой пояс") from None
        return value


class Personality(Record):
    character: str
    strengths: str
    flaws: str
    beliefs: str
    values: str
    fears: str
    boundaries: str
    preferences: str
    music: str
    screen: str
    food: str
    places: str
    annoyances: str
    ambitions: str
    habits: str
    style: str


class Temperament(Record):
    sociability: Score
    emotional_sensitivity: Score
    initiative: Score
    curiosity: Score
    optimism: Score


class State(Record):
    mood: Score
    energy: Score
    stress: Score
    trust: Score
    self_esteem: Score
    motivation: Score


class Relationship(Record):
    id: Identifier
    name: str
    age: int = Field(ge=0, le=100)
    relation: str
    bio: str
    character: str
    meeting: str
    interests: str
    dynamics: str


class Scenario(Record):
    text: str
    keywords: list[str] = Field(min_length=1)


class Character(Record):
    profile: Profile
    personality: Personality
    temperament: Temperament
    initial_state: State
    relationships: list[Relationship] = Field(min_length=3)
    dialogues: dict[Identifier, list[str]] = Field(min_length=12)

    @field_validator("dialogues")
    @classmethod
    def validate_examples(cls, data):
        return {key: ChatResult(messages=value).messages for key, value in data.items()}

    @model_validator(mode="after")
    def references(self):
        ids = {x.id for x in self.relationships}
        if len(ids) != len(self.relationships) or self.profile.confidant not in ids:
            raise ValueError("Повтор ID или неизвестная ссылка в окружении")
        return self

    def public(self):
        return self.profile.model_dump(include={
            "id", "name", "surname", "city", "country", "age", "job", "bio", "interests", "traits"
        })


def load_catalog(root=ROOT / "characters"):
    scenarios = TypeAdapter(dict[Identifier, Scenario]).validate_json((root / "scenarios.json").read_bytes())
    if len({s.text.casefold() for s in scenarios.values()}) != len(scenarios):
        raise ValueError("Повтор реплики")
    people = {}
    for folder in sorted(root.iterdir()):
        if not folder.is_dir():
            continue
        data = {field: TypeAdapter(info.annotation).validate_json((folder / f"{field}.json").read_bytes(), strict=True)
                for field, info in Character.model_fields.items()}
        person = Character(**data)
        key = person.profile.id
        if key in people or key != folder.name or person.dialogues.keys() != scenarios.keys():
            raise ValueError(f"Проверьте ID и сценарии в {folder.name}")
        people[key] = person
    if not {"sofia", "mark"} <= people.keys():
        raise ValueError("Отсутствует обязательная конфигурация персонажа")
    return people, scenarios
