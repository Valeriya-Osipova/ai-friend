"""Контекст речи без БД, SDK и сетевых вызовов."""
from types import SimpleNamespace

import pytest

from adaptation import bounds
from catalog import load_catalog
from context import ChatContext, build_context
from providers import without_echo
from schemas import ChatResult, clean_punctuation


@pytest.fixture(params=["mark", "sofia"])
def speaker(request):
    people, scenarios = load_catalog()
    person = people[request.param]
    weights = {k: v[0] for k, v in bounds(request.param).items()}

    def compose(reaction=None, level=0, initiative=None, text="О чём ты мечтаешь?"):
        life = dict(local="2026-12-15T17:00:00+00:00", activity="гуляю", level=level,
                    events=[], complete=False, visual="happy", reaction=reaction)
        state = person.initial_state.model_dump() | dict(energy=80, stress=20, mood=80)
        return build_context(person, scenarios, state, [], text, 12000,
                             life=life, style=weights, initiative=initiative)
    return person, compose


def test_voice_and_boundaries(speaker):
    person, compose = speaker
    ctx = compose()
    prompt = ctx.instructions
    assert person.personality.style in prompt
    assert ("со строчной" in prompt) == (person.profile.id == "mark")
    assert ("болельщица" in prompt) == (person.profile.id == "sofia")
    assert "Вопрос необязателен" in prompt and "задай один" not in prompt
    assert "совершеннолетии обоих" in prompt and "При отказе прекрати" in prompt
    assert "В кризисе" in prompt and "Не приписывай чувства" in prompt
    assert "emotional_signal" not in prompt and "adaptation_signals" not in prompt
    assert "учитывают текущую реплику" in prompt
    assert ctx.history == [{"role":"user", "content":"О чём ты мечтаешь?"}]


def test_reaction_overrides_sample_without_changing_demo(speaker):
    person, compose = speaker
    happy, angry = compose(), compose("angry")
    assert "подхвати новую тему" in happy.instructions
    assert "подхвати новую тему" not in angry.instructions
    assert "меньше шуток" in angry.instructions
    assert "angry" in angry.instructions and "17:00 гуляю" in angry.instructions
    assert person.dialogues["dream"][0] in happy.instructions
    assert "Пример стиля ответа" not in angry.instructions
    assert happy.examples == angry.examples


def test_proactive_context(speaker):
    person, compose = speaker
    close = compose("sad", level=4, initiative="story")
    assert "Близкие друзья" in close.instructions
    assert "Незнакомцы" in compose().instructions
    assert "от первого лица" in close.instructions
    assert "adaptation_signals" not in close.instructions
    assert "Не добавляй событий" in close.instructions
    assert "increase/decrease" not in close.instructions
    assert close.history[0]["role"] == "developer"
    assert person.personality.style in close.instructions


def test_role_and_preferences(speaker):
    person, compose = speaker
    invitation = compose(text="Зайдём вместе в кофейню?")
    assert "в вымышленном мире" in invitation.instructions
    assert "без услуг и обещаний реальных встреч" in invitation.instructions.lower()
    assert "честно назови себя виртуальным персонажем" in invitation.instructions
    for question, field in [("Что слушаешь последнее время?", "music"),
                            ("Какой сериал любишь?", "screen"),
                            ("Что обычно ешь?", "food"),
                            ("Где любишь гулять?", "places"),
                            ("Что тебя бесит?", "annoyances")]:
        ctx = compose(text=question)
        assert getattr(person.personality, field) in ctx.instructions
        if field != "music":
            assert person.personality.music not in ctx.instructions


def test_long_history_and_day(speaker):
    person, _ = speaker
    scenarios = load_catalog()[1]
    previous = [SimpleNamespace(author="assistant", text="первая деталь"),
                SimpleNamespace(author="user", text="а"*4000),
                SimpleNamespace(author="assistant", text="б"*3990 + "последняя")]
    life = dict(local="2026-12-15T17:00:00+00:00", activity="гуляю", level=0,
                events=[], complete=False, today=["10:00 учусь","16:00 гуляю"])
    ctx = build_context(person, scenarios, person.initial_state.model_dump(), previous,
                        "Как прошёл день?", 8000, life=life, repeated_insults=True)
    assert ctx.history[0]["content"] == "первая деталь"
    assert ctx.history[-2]["content"].endswith("последняя")
    assert "16:00 гуляю" in ctx.instructions and "оскорбляли неоднократно" in ctx.instructions
    assert "Пример стиля ответа" not in ctx.instructions
    assert len(ctx.instructions)+sum(len(row["content"]) for row in ctx.history) <= 8000


def test_echo_filter():
    line = "не злюсь, просто у меня лицо такое"
    ctx = ChatContext("", {}, [{"role":"assistant","content":line},
                               {"role":"user","content":"ахахах"}])
    reply = ChatResult(messages=[line, "и так с детства"])
    assert without_echo(reply,ctx).messages == ["и так с детства"]
    assert without_echo(ChatResult(messages=[line]),ctx).messages != [line]
    ctx.history[-1]["content"] = "Повтори ещё раз"
    assert without_echo(reply,ctx) == reply
    ctx.history[-1]["content"] = "и?"
    for word in ("да", "нет", "ахах"):
        ctx.history[0]["content"] = word
        assert without_echo(ChatResult(messages=[word]),ctx).messages == [word]


def test_prose_punctuation():
    assert clean_punctuation("закончу работу — напишу") == "закончу работу, напишу"
    assert clean_punctuation("я — за") == "я за"
    protected = "«Слово — дело» https://example.org/а—б как-то 3–5"
    assert clean_punctuation(protected) == protected
