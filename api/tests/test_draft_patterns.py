import json

import pytest

from app.llm.fake import FakeLLM
from app.llm.grounding import filter_unsupported
from app.llm.prompts import draft_system
from app.llm.providers import _GeminiProvider, _OpenAICompatible
from app.models import Fact, VoiceContext
from tests.conftest import approve, create_text, gen_drafts


def _fact(category, text):
    return Fact(id=category, category=category, text=text, source="user")


@pytest.mark.parametrize("fact, linkedin, x", [
    (_fact("project", "Participamos en un hackatón"), "hito del hackathon", "lo construido"),
    (_fact("impact", "Bajaron los tiempos de espera"), "situación laboral", "cambio laboral"),
    (_fact("role", "Asumí un nuevo puesto"), "situación laboral", "cambio laboral"),
    (_fact("project", "Hicimos una app de turnos"), "necesidad concreta", "avance del proyecto"),
])
def test_only_selected_platform_and_context_in_prompt(fact, linkedin, x):
    li_system = draft_system("linkedin", 1200, facts=[fact])
    x_system = draft_system("x", 220, facts=[fact])
    assert linkedin in li_system and x not in li_system
    assert x in x_system and linkedin not in x_system
    assert fact.text not in li_system and fact.text not in x_system


@pytest.mark.parametrize("provider", [
    _OpenAICompatible("https://provider.test", "key", "model"),
    _GeminiProvider("key", "model"),
])
def test_provider_passes_only_facts_as_content_and_selects_length(monkeypatch, provider):
    calls = []

    def capture(system, user):
        calls.append((system, json.loads(user)))
        return {"body": "Hicimos un mapa."}

    monkeypatch.setattr(provider, "_chat_json", capture)
    facts = [_fact("project", "Hicimos un mapa en un hackathon"),
             _fact("impact", "Lo probaron dos personas")]
    voice = VoiceContext(author_hint="Vendimos licencias en mi trabajo",
                         sample_posts={"x": ["al grano"], "linkedin": ["Texto largo"]})
    for length in ("short", "medium", "long"):
        provider.draft(platform="x", facts=facts, voice=voice, max_chars=210, length=length)

    assert len(calls) == 3
    assert len({system for system, _ in calls}) == 3
    for system, payload in calls:
        assert "hackathon" in system and "210 caracteres" in system
        assert "CERO INVENCIÓN" in system and "SOLO estilo" in system
        assert voice.author_hint not in system
        assert payload["voice_context"]["sample_posts"] == {"x": ["al grano"]}
        assert [f["text"] for f in payload["facts"]] == [f.text for f in facts]


@pytest.mark.parametrize("platform", ["linkedin", "x"])
def test_fake_uses_existing_details_without_padding(platform):
    facts = [_fact("project", "Hicimos un mapa"),
             _fact("role", "Yo diseñé la portada"),
             _fact("impact", "Lo usaron tres vecinos"),
             _fact("learning", "Aprendí a dibujar rutas"),
             _fact("context", "El mapa es público")]
    bodies = [FakeLLM().draft(platform=platform, facts=facts, voice=None,
                              max_chars=280, length=length)
              for length in ("short", "medium", "long")]
    assert len(bodies[0]) < len(bodies[1]) < len(bodies[2])
    for body in bodies:
        assert filter_unsupported(body, [f.text for f in facts]) == (body, [])
        assert "Hicimos un mapa" in body
        assert "Hice un mapa" not in body


@pytest.mark.parametrize("length, limits", [
    ("short", {"linkedin": 500, "x": 140}),
    ("medium", {"linkedin": 1200, "x": 220}),
    ("long", {"linkedin": 3000, "x": 280}),
    (None, {"linkedin": 3000, "x": 280}),
])
def test_generation_applies_length_but_keeps_platform_edit_limit(
        client, services, ready, monkeypatch, length, limits):
    achievement = approve(client, ready, create_text(client, ready))
    calls = {}

    def oversized_draft(*, platform, facts, voice, max_chars, length=None):
        calls[platform] = (length, max_chars)
        return (facts[0].text + ". ") * 50

    monkeypatch.setattr(services.core.llm, "draft", oversized_draft)
    params = {"length": length} if length else {}
    drafts = gen_drafts(client, ready, achievement, **params)["drafts"]
    assert calls == {platform: (length, limit) for platform, limit in limits.items()}
    assert {d["platform"]: d["max_chars"] for d in drafts} == {"linkedin": 3000, "x": 280}
    for draft in drafts:
        assert 0 < len(draft["body"]) == draft["char_count"] <= limits[draft["platform"]]
