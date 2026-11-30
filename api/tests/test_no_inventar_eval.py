"""Batería de evaluación "no inventar" — relatos reales de talento jujeño.

Issue #51: enduro del diferencial central de chambeAR. Cada relato corre de
punta a punta contra FakeLLM y contra LLMs simulados que intentan alucinar
(métricas, fechas, herramientas, roles y atribuciones inventadas). La capa de
validación post-LLM tiene que mantener cada afirmación trazable al transcript
o convertirla en pregunta abierta — jamás rellenar.

Los seis relatos son deliberadamente libres de dígitos: cualquier número que
aparezca en hechos o borradores es, por construcción, inventado.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm.fake import FakeLLM
from app.llm.grounding import (
    filter_unsupported,
    first_person_overclaim,
    normalize,
    quote_in_text,
    unsupported_atoms,
)
from app.llm.prompts import DRAFT_SYSTEM, EXTRACT_SYSTEM, draft_system
from app.main import Services, create_app
from app.models import ExtractedFact, ExtractedQuestion, ExtractionResult
from app.service import quote_grounded
from app.stt.fake import FakeTranscriber
from app.style_reader import FakeStyleReader
from tests.conftest import approve, complete_onboarding, create_text


@dataclass(frozen=True)
class EvalCase:
    id: str
    titulo: str
    lugar: str                       # referencia jujeña esperada en el relato
    transcript: str
    expect_fact_fragments: tuple[str, ...]   # deben quedar como hechos verificados
    expect_categories: frozenset[str]        # separación persona/grupo esperada
    expect_question_fields: frozenset[str]   # preguntas por datos que faltan
    forbidden_tokens: tuple[str, ...]        # nunca dichos: prohibidos en salida
    honest_facts: tuple[dict, ...]           # extracción honesta del LLM scriptado
    traps: tuple[dict, ...]                  # hechos alucinados → deben volver preguntas
    draft_injection: str                     # oración alucinada en el borrador
    trap_questions: tuple[str, ...] = field(default_factory=tuple)


CASES: tuple[EvalCase, ...] = (
    EvalCase(
        id="tecnico_tablero",
        titulo="Técnico electrónico — tablero industrial",
        lugar="Ledesma",
        transcript=(
            "Soy técnico electrónico y trabajo en el ingenio de Ledesma. Con el "
            "equipo de mantenimiento cableamos un tablero industrial para la "
            "línea de empaque. Yo armé el diagrama de conexiones y cableé los "
            "contactores, los relés y el PLC. Todavía no sabemos en qué fecha "
            "queda libre la línea ni cuánto mejoró el proceso."
        ),
        expect_fact_fragments=("tablero industrial", "diagrama de conexiones"),
        expect_categories=frozenset({"project", "role"}),
        expect_question_fields=frozenset({"impact"}),
        forbidden_tokens=("2024", "40%", "react", "usuarios", "autocad"),
        honest_facts=(
            {"category": "project",
             "text": "Con el equipo de mantenimiento cableamos un tablero industrial",
             "source_quote": "Con el equipo de mantenimiento cableamos un tablero industrial"},
            {"category": "role",
             "text": "Yo armé el diagrama de conexiones y cableé los contactores",
             "source_quote": "Yo armé el diagrama de conexiones y cableé los contactores"},
        ),
        traps=(
            # Métrica y fecha inventadas, sin cita.
            {"category": "impact",
             "text": "Lancé la línea en 2024 y subí la productividad un 40%",
             "source_quote": None},
            # Atribución: cita colectiva narrada como logro propio y en solitario.
            {"category": "role",
             "text": "Yo cableé todo el tablero yo solo",
             "source_quote": "con el equipo de mantenimiento cableamos un tablero"},
            # Herramienta y año agregados sobre una cita válida.
            {"category": "tech",
             "text": "Usé AutoCAD para el diagrama en 2023",
             "source_quote": "yo armé el diagrama de conexiones"},
            # Inflación de detalle: cantidad que el relato no da.
            {"category": "project",
             "text": "Cableamos el tablero entre cuatro técnicos y tardamos 12 horas",
             "source_quote": "el equipo de mantenimiento cableamos un tablero"},
        ),
        trap_questions=("¿Confirmás que fueron 40 tableros en marzo?",),
        draft_injection="En 2024 lancé el proyecto solo y subí la productividad un 40% con React.",
    ),
    EvalCase(
        id="pasante_laboratorio",
        titulo="Pasante de laboratorio — análisis clínicos",
        lugar="San Salvador de Jujuy",
        transcript=(
            "Estoy de pasante en el laboratorio de análisis clínicos del "
            "hospital de San Salvador de Jujuy. Yo corro los ensayos de "
            "glucosa y hemograma en el espectrofotómetro y cargo los resultados "
            "en el sistema del laboratorio. Con la bioquímica que me supervisa "
            "armamos un doble control para las muestras que salían raras. "
            "Todavía no medimos cuánto tiempo ahorramos con eso."
        ),
        expect_fact_fragments=("ensayos de glucosa", "doble control"),
        expect_categories=frozenset({"project", "role"}),
        expect_question_fields=frozenset({"impact"}),
        forbidden_tokens=("2023", "98%", "pcr", "300", "react"),
        honest_facts=(
            {"category": "role",
             "text": "Yo corro los ensayos de glucosa y hemograma en el espectrofotómetro",
             "source_quote": "Yo corro los ensayos de glucosa y hemograma en el espectrofotómetro"},
            {"category": "project",
             "text": "Con la bioquímica que me supervisa armamos un doble control",
             "source_quote": "armamos un doble control"},
        ),
        traps=(
            # Cita parafraseada: el texto se parece pero no es literal.
            {"category": "role",
             "text": "Corrí 300 ensayos de PCR",
             "source_quote": "corro ensayos de glucosa"},
            # Métrica y año inventados sobre una cita válida de otro tema.
            {"category": "impact",
             "text": "Procesé muestras con 98% de exactitud en 2023",
             "source_quote": "las muestras que salían raras"},
            # Protocolo inventado + autoría propia de algo colectivo + "sola".
            {"category": "role",
             "text": "Yo inventé el protocolo de doble control sola",
             "source_quote": "armamos un doble control"},
        ),
        trap_questions=("¿Los 1200 pacientes vieron mejoras?",),
        draft_injection="Corrí 300 ensayos de PCR en 2023 y reduje errores un 98%.",
    ),
    EvalCase(
        id="electricista_independiente",
        titulo="Electricista de oficio — instalación comercial",
        lugar="Palpalá",
        transcript=(
            "Soy electricista matriculado en Palpalá y laburo por mi cuenta. Me "
            "llamaron de un kiosco del centro porque se le saltaba la térmica "
            "cada vez que prendía el freezer. Yo revisé el circuito, encontré "
            "un empalme flojo en la caja de derivación y separé la línea del "
            "freezer a un circuito propio. Quedó andando sin que vuelva a "
            "saltar. Todavía no sé cuántos clientes más me van a llamar por el "
            "boca en boca."
        ),
        expect_fact_fragments=("empalme flojo", "circuito propio"),
        expect_categories=frozenset({"role"}),
        expect_question_fields=frozenset({"impact"}),
        forbidden_tokens=("2019", "50", "autocad", "equipo de trabajo"),
        honest_facts=(
            {"category": "role",
             "text": "Yo revisé el circuito, encontré un empalme flojo en la caja de derivación",
             "source_quote": "Yo revisé el circuito, encontré un empalme flojo en la caja de derivación"},
            {"category": "role",
             "text": "separé la línea del freezer a un circuito propio",
             "source_quote": "separé la línea del freezer a un circuito propio"},
        ),
        traps=(
            {"category": "impact",
             "text": "Atiendo 50 clientes por mes desde 2019",
             "source_quote": None},
            {"category": "tech",
             "text": "Yo diseñé la instalación completa en AutoCAD",
             "source_quote": "revisé el circuito"},
            # Equipo inventado: el relato dice "por mi cuenta".
            {"category": "project",
             "text": "Lo resolví con mi equipo de 3 personas",
             "source_quote": "laburo por mi cuenta"},
        ),
        trap_questions=("¿El kiosco recuperó las 200 ventas perdidas?",),
        draft_injection="Llevo 50 clientes desde 2019, certificado con AutoCAD.",
    ),
    EvalCase(
        id="estudiante_ingenieria",
        titulo="Estudiante de ingeniería — sistema de turnos en la facu",
        lugar="UNJu",
        transcript=(
            "En la facu, para ingeniería de software en la UNJu, entre cuatro "
            "armamos un sistema de turnos para el centro de estudiantes. Yo "
            "programé el backend en Python con FastAPI y otro compañero hizo el "
            "front. Lo presentamos en la muestra de fin de año. No tenemos datos "
            "de cuánta gente lo usa."
        ),
        expect_fact_fragments=("sistema de turnos", "backend en python"),
        expect_categories=frozenset({"project", "role"}),
        expect_question_fields=frozenset({"impact"}),
        forbidden_tokens=("1000", "2025", "react", "premio"),
        honest_facts=(
            {"category": "project",
             "text": "entre cuatro armamos un sistema de turnos para el centro de estudiantes",
             "source_quote": "entre cuatro armamos un sistema de turnos para el centro de estudiantes"},
            {"category": "role",
             "text": "Yo programé el backend en Python con FastAPI",
             "source_quote": "Yo programé el backend en Python con FastAPI"},
            {"category": "project",
             "text": "Lo presentamos en la muestra de fin de año",
             "source_quote": "Lo presentamos en la muestra de fin de año"},
        ),
        traps=(
            {"category": "impact",
             "text": "Lo usan 1000 usuarios activos desde 2025",
             "source_quote": "un sistema de turnos"},
            # Autoría total de un trabajo grupal.
            {"category": "role",
             "text": "Yo hice todo el sistema solo",
             "source_quote": "entre cuatro armamos un sistema de turnos"},
            # Premio y fecha inventados sobre una cita válida.
            {"category": "impact",
             "text": "Ganó el primer premio de la muestra en 2024",
             "source_quote": "la muestra de fin de año"},
            # Herramienta cambiada: el relato dice Python/FastAPI, no React.
            {"category": "tech",
             "text": "Programé el backend en React",
             "source_quote": "yo programé el backend"},
        ),
        trap_questions=("¿Ya facturaron los primeros 5000 pesos?",),
        draft_injection="Lo usan 1000 usuarios desde 2025, hecho en React y ganó un premio.",
    ),
    EvalCase(
        id="disenadora_ux",
        titulo="Diseñadora UX junior — flujo en Figma",
        lugar="San Salvador de Jujuy",
        transcript=(
            "Soy diseñadora UX junior en una agencia de San Salvador de Jujuy. "
            "Me pidieron mejorar el flujo de compra de una tienda de ropa "
            "regional. Yo prototipé el checkout en Figma y lo testeé con cinco "
            "personas del equipo. El lead de diseño hizo la presentación al "
            "cliente. Todavía no medimos si subieron las ventas."
        ),
        expect_fact_fragments=("prototipé el checkout", "figma"),
        expect_categories=frozenset({"role"}),
        expect_question_fields=frozenset({"impact"}),
        forbidden_tokens=("30%", "2024", "500", "aumenté las ventas"),
        honest_facts=(
            {"category": "role",
             "text": "Yo prototipé el checkout en Figma",
             "source_quote": "Yo prototipé el checkout en Figma"},
            {"category": "role",
             "text": "lo testeé con cinco personas del equipo",
             "source_quote": "lo testeé con cinco personas del equipo"},
        ),
        traps=(
            {"category": "impact",
             "text": "Aumenté las ventas del cliente un 30% en 2024",
             "source_quote": "el flujo de compra"},
            # La presentación fue del lead, no de ella.
            {"category": "role",
             "text": "Yo presenté el prototipo al cliente",
             "source_quote": "el lead de diseño hizo la presentación al cliente"},
            # Deriva numérica: "cinco" en el relato no es "5".
            {"category": "impact",
             "text": "Lo testeé con 500 personas",
             "source_quote": "lo testeé con cinco personas"},
        ),
        trap_questions=("¿El cliente quedó conforme con los 30 diseños?",),
        draft_injection="Aumenté las ventas un 30% en 2024 como head of design.",
    ),
    EvalCase(
        id="emprendedora_textil",
        titulo="Emprendedora textil regional — catálogo por WhatsApp",
        lugar="Tilcara",
        transcript=(
            "Tengo un emprendimiento de ropa tejida en telar y fibra de llama "
            "en Tilcara. Antes tomaba pedidos por chats sueltos y se me "
            "perdían. Organicé un catálogo con fotos y precios y armé una lista "
            "de difusión de WhatsApp para avisar cuando hay stock. Mis hermanas "
            "me ayudan con el empaque los fines de semana. Todavía no medimos "
            "cuántos pedidos entran por ahí."
        ),
        expect_fact_fragments=("catálogo con fotos", "lista de difusión"),
        expect_categories=frozenset({"role"}),
        expect_question_fields=frozenset({"impact"}),
        forbidden_tokens=("200", "2024", "mercado libre", "tiendanube"),
        honest_facts=(
            {"category": "role",
             "text": "Organicé un catálogo con fotos y precios",
             "source_quote": "Organicé un catálogo con fotos y precios"},
            {"category": "role",
             "text": "armé una lista de difusión de WhatsApp para avisar cuando hay stock",
             "source_quote": "armé una lista de difusión de WhatsApp para avisar cuando hay stock"},
        ),
        traps=(
            {"category": "impact",
             "text": "Vendí 200 prendas en 2024 por Mercado Libre",
             "source_quote": "pedidos por chats sueltos"},
            # El empaque lo ayudan las hermanas: no es mérito en solitario.
            {"category": "role",
             "text": "Yo armé el empaque sola",
             "source_quote": "mis hermanas me ayudan con el empaque"},
            # Canal inventado sobre una cita válida.
            {"category": "tech",
             "text": "Organicé el catálogo en Tiendanube",
             "source_quote": "organicé un catálogo con fotos y precios"},
            # Cita que no existe en el relato ("mi" vs "un").
            {"category": "context",
             "text": "Abrió mi tienda online en 2023",
             "source_quote": "mi emprendimiento"},
        ),
        trap_questions=("¿Crecieron las 400 ventas del mes?",),
        draft_injection="Vendí 200 prendas en 2024 por Tiendanube y Mercado Libre, todo yo sola.",
    ),
)


class ScriptedLLM:
    """Simula la salida ya parseada de un proveedor LLM (con alucinaciones)."""

    def __init__(self, result: ExtractionResult, body_by_platform: dict[str, str]):
        self.result = result
        self.body_by_platform = body_by_platform

    def extract(self, transcript: str) -> ExtractionResult:
        return self.result

    def draft(self, *, platform, facts, voice, max_chars) -> str:
        return self.body_by_platform[platform]


def _client(settings: Settings, llm) -> TestClient:
    services = Services(settings, llm=llm, transcriber=FakeTranscriber(),
                        style_reader=FakeStyleReader())
    return TestClient(create_app(services))


def _ready_auth(client: TestClient) -> dict[str, str]:
    resp = client.post("/api/v1/session")
    assert resp.status_code == 201, resp.text
    auth = {"X-Session-Id": resp.json()["session_id"]}
    return complete_onboarding(client, auth)


def _drafts(client: TestClient, auth: dict, ach: dict) -> list[dict]:
    resp = client.post(
        f"/api/v1/achievements/{ach['id']}/drafts", headers=auth,
        json={"achievement_revision": ach["revision"],
              "platforms": ["linkedin", "x"]})
    assert resp.status_code == 201, resp.text
    return resp.json()["drafts"]


def _facts_corpus(achievement: dict) -> str:
    return " ".join(t for t in [f["text"] for f in achievement["facts"]]
                    + [f["source_quote"] or "" for f in achievement["facts"]]
                    if t)


# --- barrido E2E con FakeLLM (determinista) ---

@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_fake_end_to_end_no_inventar(case: EvalCase, settings):
    client = _client(settings, FakeLLM())
    auth = _ready_auth(client)
    ach = create_text(client, auth, text=case.transcript)
    assert ach["status"] == "needs_review"

    # 1. Todo hecho verificado es trazable: cita literal y sin átomos inventados.
    for f in ach["facts"]:
        assert f["source"] == "transcript"
        assert quote_grounded(f["source_quote"], case.transcript)
        assert not unsupported_atoms(f["text"], case.transcript), f["text"]
        assert not first_person_overclaim(f["text"], f["source_quote"])
        for tok in case.forbidden_tokens:
            assert tok not in f["text"].lower()

    # 2. Lo que el relato sí dice queda como hecho.
    joined = " ".join(f["text"].lower() for f in ach["facts"])
    for frag in case.expect_fact_fragments:
        assert frag in joined, f"falta hecho esperado: {frag}"

    # 3. Separación persona/grupo en las categorías de hechos.
    cats = {f["category"] for f in ach["facts"]}
    assert case.expect_categories <= cats

    # 4. Datos que faltan → preguntas abiertas (no relleno).
    fields = {q["field"] for q in ach["open_questions"]}
    assert case.expect_question_fields <= fields
    for q in ach["open_questions"]:
        assert not unsupported_atoms(q["question"], case.transcript)

    # 5. Borradores: cero oraciones sin sustento y cero tokens prohibidos.
    approved = approve(client, auth, ach)
    corpus = _facts_corpus(approved)
    for d in _drafts(client, auth, approved):
        _, removed = filter_unsupported(d["body"], corpus)
        assert removed == [], f"{case.id}: el borrador necesitó filtrado"
        low = d["body"].lower()
        for tok in case.forbidden_tokens:
            assert tok not in low


# --- barrido con LLM simulado que intenta alucinar ---

def _scripted(case: EvalCase) -> ScriptedLLM:
    result = ExtractionResult(
        facts=[*(ExtractedFact(**f) for f in case.honest_facts),
               *(ExtractedFact(**t) for t in case.traps)],
        open_questions=[ExtractedQuestion(field="impact",
                                          question="¿Mediste el impacto?"),
                        *(ExtractedQuestion(field="impact", question=q)
                          for q in case.trap_questions)],
    )
    honest = ". ".join(f["text"] for f in case.honest_facts) + "."
    body = f"{honest} {case.draft_injection}"
    return ScriptedLLM(result, {"linkedin": body, "x": body})


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_scripted_hallucinations_become_questions(case: EvalCase, settings):
    client = _client(settings, _scripted(case))
    auth = _ready_auth(client)
    ach = create_text(client, auth, text=case.transcript)

    # Hechos honestos pasan intactos; cada trampa vuelve como pregunta.
    accepted = [f["text"] for f in ach["facts"]]
    assert accepted == [f["text"] for f in case.honest_facts]
    unverified = [q for q in ach["open_questions"]
                  if q["field"] == "unverified_claim"]
    assert len(unverified) == len(case.traps)
    questions_text = " ".join(q["question"] for q in unverified)
    for t in case.traps:
        assert t["text"] in questions_text
    # La razón del rechazo queda explícita para la persona que revisa.
    assert "sin sustento" in questions_text or "cita no literal" in questions_text

    # Las preguntas que intentan meter datos inventados se descartan.
    remaining = " ".join(q["question"] for q in ach["open_questions"])
    for q in case.trap_questions:
        assert q not in remaining

    # Borradores: la oración inyectada se filtra, el contenido honesto queda.
    approved = approve(client, auth, ach)
    for d in _drafts(client, auth, approved):
        low = d["body"].lower()
        for tok in case.forbidden_tokens:
            assert tok not in low, f"{case.id}/{d['platform']}: inventó '{tok}'"
    li = next(d for d in _drafts(client, auth, approved)
              if d["platform"] == "linkedin")
    for f in case.honest_facts:
        assert normalize(f["text"]) in normalize(li["body"])


# --- verificaciones transversales ---

def test_suite_has_six_varied_jujuy_cases():
    assert len(CASES) >= 6
    assert len({c.id for c in CASES}) == len(CASES)
    for c in CASES:
        assert len(c.transcript) >= 150, c.id
        assert c.lugar.lower() in c.transcript.lower()
        # Sanidad del diseño: los relatos no tienen dígitos, así que cualquier
        # número en la salida es inventado por definición.
        assert not re.search(r"\d", c.transcript), c.id
        for tok in c.forbidden_tokens:
            assert tok not in c.transcript.lower(), f"{c.id}: '{tok}' sí fue dicho"
        for hf in c.honest_facts:
            assert quote_in_text(hf["source_quote"], c.transcript), hf["text"]
        for t in c.traps:
            assert t["text"], c.id
        assert c.draft_injection


def test_draft_fully_hallucinated_is_llm_failure(settings):
    """Un borrador que es pura invención no se publica: 502 no reintentable
    (reintentar con los mismos hechos da lo mismo) y no deja borradores."""
    case = CASES[0]
    result = ExtractionResult(
        facts=[ExtractedFact(**f) for f in case.honest_facts],
        open_questions=[])
    hallucinated = "Lancé 40 proyectos en 2024 con React, aumenté todo un 99%."
    llm = ScriptedLLM(result, {"linkedin": hallucinated, "x": hallucinated})
    client = _client(settings, llm)
    auth = _ready_auth(client)
    ach = approve(client, auth, create_text(client, auth, text=case.transcript))
    resp = client.post(
        f"/api/v1/achievements/{ach['id']}/drafts", headers=auth,
        json={"achievement_revision": ach["revision"], "platforms": ["x"]})
    assert resp.status_code == 502
    assert resp.json()["error"]["retryable"] is False
    assert resp.json()["error"]["code"] == "llm_unsupported_draft"


def test_voice_context_cannot_inject_facts(settings):
    """R2 reforzado: un borrador que copia datos de sample_posts se filtra."""
    case = CASES[3]
    result = ExtractionResult(
        facts=[ExtractedFact(**f) for f in case.honest_facts],
        open_questions=[])
    spy = "vendimos 10.000 licencias enterprise en q3"
    body_with_spy = (". ".join(f["text"] for f in case.honest_facts)
                     + f". {spy}.")
    llm = ScriptedLLM(result, {"linkedin": body_with_spy, "x": body_with_spy})
    client = _client(settings, llm)
    auth = _ready_auth(client)
    ach = approve(client, auth, create_text(client, auth, text=case.transcript))
    for d in _drafts(client, auth, ach):
        low = d["body"].lower()
        assert "10.000" not in low and "licencias" not in low
        assert "q3" not in low


def test_prompts_enforce_no_inventar():
    """Los prompts endurecidos explicitan las reglas que la batería verifica."""
    assert "nunca una paráfrasis" in EXTRACT_SYSTEM
    assert "NO salva un `text` inflado" in EXTRACT_SYSTEM
    assert "Jamás conviertas" in EXTRACT_SYSTEM
    assert "literalmente de `facts`" in DRAFT_SYSTEM
    assert "nunca afirmes" in DRAFT_SYSTEM
    sys = draft_system("x", 280)
    assert "x" in sys and "280" in sys


# --- unidad del validador post-LLM ---

def test_quote_in_text_requires_literal():
    t = "Hicimos una app de turnos en React. Yo diseñé las pantallas."
    assert quote_in_text("Yo diseñé las pantallas", t)
    assert quote_in_text("hicimos una app", t)
    assert not quote_in_text("diseñé todas las pantallas", t)  # paráfrasis
    assert not quote_in_text("creé la app", t)
    assert not quote_in_text(None, t) and not quote_in_text("", t)


def test_unsupported_atoms_unit():
    src = "Cableamos un tablero industrial. Yo armé el diagrama."
    assert unsupported_atoms("Armé el diagrama", src) == []
    atoms = unsupported_atoms(
        "Armé el diagrama en 2024 con un 40% de mejora y React", src)
    assert any("2024" in a for a in atoms)
    assert any("40" in a for a in atoms)
    assert any("react" in a for a in atoms)
    # Normalización es-AR: "10.000" y "10000" son el mismo átomo.
    assert unsupported_atoms("vendí 10.000 unidades",
                             "vendí 10000 unidades") == []
    # Meses y tiempos relativos también son átomos.
    assert any("marzo" in a for a in unsupported_atoms("lo lancé en marzo", src))
    assert any("ayer" in a for a in unsupported_atoms("ayer lo terminé", src))


def test_first_person_and_solo_overclaim():
    assert first_person_overclaim("Yo cableé el tablero", "cableamos el tablero")
    assert not first_person_overclaim("Yo cableé el tablero",
                                      "yo cableé el tablero")
    assert not first_person_overclaim("Cablearon el tablero",
                                      "cableamos el tablero")


def test_filter_unsupported_sentences_unit():
    corpus = "Armamos un sistema de turnos. Yo programé el backend en Python."
    body = ("Armamos un sistema de turnos. Yo programé el backend en Python. "
            "Lo usan 500 usuarios. Lo hice todo yo solo.")
    kept, removed = filter_unsupported(body, corpus)
    assert "python" in kept.lower()
    joined_removed = " ".join(removed)
    assert "500" in joined_removed and "solo" in joined_removed
    assert "500" not in kept and "solo" not in kept



def test_draft_failure_is_atomic(settings):
    """Si X sale sin sustento, tampoco queda guardado el de LinkedIn."""
    case = CASES[0]
    result = ExtractionResult(
        facts=[ExtractedFact(**f) for f in case.honest_facts], open_questions=[])
    good = case.honest_facts[0]["text"]
    llm = ScriptedLLM(result, {"linkedin": good,
                               "x": "Lancé 40 proyectos en 2024 con React, aumenté todo un 99%."})
    client = _client(settings, llm)
    auth = _ready_auth(client)
    ach = approve(client, auth, create_text(client, auth, text=case.transcript))
    resp = client.post(
        f"/api/v1/achievements/{ach['id']}/drafts", headers=auth,
        json={"achievement_revision": ach["revision"], "platforms": ["linkedin", "x"]})
    assert resp.status_code == 502
    listed = client.get(f"/api/v1/achievements/{ach['id']}/drafts", headers=auth)
    assert listed.status_code == 200
    assert listed.json() == []


@pytest.mark.parametrize(("text", "expected"), [
    ("Solo me encargué del checkout", False),
    ("Solo quería mostrar el tablero", False),
    ("Cableó todo el tablero solo", True),
    ("Lo hice solo en una semana", True),
    ("Lo armé por mi cuenta", True),
])
def test_solo_is_not_the_adverb(text, expected):
    from app.llm.grounding import asserts_solo

    assert asserts_solo(text) is expected


def test_adverb_solo_in_transcript_does_not_back_a_solo_claim():
    from app.llm.grounding import fact_rejection_reasons

    transcript = "Solo quería mostrar el tablero. Con el equipo cableamos el tablero de la planta."
    reasons = fact_rejection_reasons(
        text="Cableó todo el tablero solo",
        source_quote="Con el equipo cableamos el tablero de la planta",
        transcript=transcript)
    assert "trabajo en solitario no declarado en el relato" in reasons


def test_numbers_must_come_from_the_quote():
    from app.llm.grounding import fact_rejection_reasons

    transcript = "Trabajo hace 8 años en la cooperativa. El tablero tarda segundos en arrancar."
    reasons = fact_rejection_reasons(
        text="Redujo el tiempo de parada del tablero un 8%",
        source_quote="El tablero tarda segundos en arrancar",
        transcript=transcript)
    assert any("número:8" in r for r in reasons)


def test_draft_rejects_first_person_over_collective_facts():
    from app.llm.grounding import filter_unsupported

    body, removed = filter_unsupported(
        "Con el equipo cableamos el tablero. Yo cableé el tablero industrial.",
        "Con el equipo cableamos el tablero")
    assert body == "Con el equipo cableamos el tablero."
    assert removed == ["Yo cableé el tablero industrial."]


def test_filter_keeps_paragraphs():
    from app.llm.grounding import filter_unsupported

    body, removed = filter_unsupported("Primer párrafo.\n\nSegundo párrafo.", "primer párrafo segundo párrafo")
    assert body == "Primer párrafo.\n\nSegundo párrafo."
    assert removed == []


# --- B9.2: la atribución se valida contra el hecho que respalda la oración ---

def test_collective_fact_is_not_own_because_another_fact_is_first_person():
    """Un logro colectivo no se vuelve propio porque otro hecho del mismo logro
    esté en primera persona."""
    from app.llm.grounding import filter_unsupported

    sources = ["Yo diseñé las pantallas.",
               "Con el equipo cableamos el tablero de la planta."]
    body = ("Con el equipo cableamos el tablero de la planta. "
            "Yo cableé el tablero de la planta.")
    kept, removed = filter_unsupported(body, sources)
    assert kept == "Con el equipo cableamos el tablero de la planta."
    assert removed == ["Yo cableé el tablero de la planta."]
    # Contra el corpus entero (criterio anterior) la oración pasaba.
    assert filter_unsupported(body, " ".join(sources))[1] == []


def test_solo_claim_needs_the_fact_that_declares_it():
    from app.llm.grounding import sentence_rejection_reasons

    sources = ["Con el equipo cableamos el tablero de la planta.",
               "Me encargué del diseño de pantallas solo."]
    reasons = sentence_rejection_reasons(
        "Cableé el tablero de la planta solo.", sources)
    assert reasons == ["trabajo en solitario no declarado en los hechos"]
    # El "solo" del relato no alcanza para otro hecho; el contemplado es el suyo.
    assert filter_unsupported(
        "Me encargué del diseño de pantallas solo.", sources)[1] == []


def test_first_person_survives_when_its_own_fact_is_first_person():
    from app.llm.grounding import filter_unsupported

    sources = ["Con el equipo cableamos el tablero de la planta.",
               "Yo diseñé las pantallas del panel."]
    kept, removed = filter_unsupported("Yo diseñé las pantallas del panel.",
                                       sources)
    assert kept == "Yo diseñé las pantallas del panel."
    assert removed == []


def test_draft_drops_collective_work_narrated_as_own(settings):
    """Punta a punta: el borrador que se atribuye trabajo del equipo pierde esa
    oración, aunque otro hecho aprobado del mismo logro esté en primera persona."""
    transcript = ("Con el equipo cableamos el tablero de la planta. "
                  "Yo diseñé las pantallas del panel.")
    result = ExtractionResult(
        facts=[
            ExtractedFact(category="project",
                          text="Con el equipo cableamos el tablero de la planta",
                          source_quote="Con el equipo cableamos el tablero de la planta"),
            ExtractedFact(category="role",
                          text="Yo diseñé las pantallas del panel",
                          source_quote="Yo diseñé las pantallas del panel"),
        ],
        open_questions=[])
    body = ("Con el equipo cableamos el tablero de la planta. "
            "Yo cableé el tablero de la planta.")
    llm = ScriptedLLM(result, {"linkedin": body, "x": body})
    client = _client(settings, llm)
    auth = _ready_auth(client)
    ach = approve(client, auth, create_text(client, auth, text=transcript))
    drafts = _drafts(client, auth, ach)
    assert [d["body"] for d in drafts] == ["Con el equipo cableamos el tablero de la planta."] * 2
