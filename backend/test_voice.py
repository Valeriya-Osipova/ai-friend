"""Контекст речи без БД, SDK и сетевых вызовов."""
import pytest

from adaptation import bounds
from catalog import load_catalog
from context import build_context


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
    assert "emotional_signal" in prompt and "adaptation_signals" in prompt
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
    assert "adaptation_signals=[]" in close.instructions
    assert "increase/decrease" not in close.instructions
    assert close.history[0]["role"] == "developer"
    assert person.personality.style in close.instructions
