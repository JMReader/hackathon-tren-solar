"""Validación post-LLM del diferencial "no inventar" (R1 reforzado, issue #51).

Una cita literal no alcanza: el LLM puede alucinar de tres formas que el chequeo
de `source_quote` no ve —

- `fact.text` agrega datos que no están en el transcript (métricas, fechas,
  herramientas, títulos de rol) aunque la cita sea válida;
- convierte un logro colectivo en contribución propia, o afirma trabajo en
  solitario que el relato nunca declaró;
- redacta en el borrador afirmaciones que no están en los `facts` aprobados,
  o mete datos inventados dentro de una pregunta abierta.

La verificación es determinista: compara "átomos" duros (números, meses,
trimestres, tiempos relativos, herramientas/tecnologías y títulos de rol) y
marcas de atribución (primera persona, trabajo en solitario). Lo que no tiene
sustento se filtra del borrador o vuelve como pregunta abierta; nunca se
rellena.
"""
from __future__ import annotations

import re

# Herramientas/tecnologías reconocibles. Lo usan FakeLLM (categoría `tech`) y
# esta capa (átomo sin sustento si el texto lo nombra y la fuente no). Incluye
# oficios fuera del mundo dev porque la batería de evaluación cubre talento
# jujeño diverso (tableros, laboratorio, comercio, diseño).
TECH_VOCAB: tuple[str, ...] = (
    "react", "figma", "python", "typescript", "javascript", "next.js", "nextjs",
    "fastapi", "node", "nodejs", "django", "flask", "vue", "angular", "svelte",
    "tailwind", "postgres", "postgresql", "sqlite", "supabase", "firebase",
    "docker", "vercel", "expo", "flutter", "kotlin", "swift", "rails", "ruby",
    "java", "rust", "astro", "remix", "prisma", "mongodb", "redis", "graphql",
    "openai", "gemini", "whisper", "llm", "pandas",
    "excel", "powerpoint", "autocad", "wordpress", "shopify", "tiendanube",
    "mercado libre", "mercadopago", "whatsapp business", "whatsapp",
    "instagram", "facebook", "tiktok", "canva", "notion", "trello", "jira",
    "slack", "zoom", "salesforce", "hubspot", "mailchimp", "plc",
    "espectrofotómetro", "pedidosya",
)

# Marcas de primera persona (contribución propia). Compartida con FakeLLM.
FIRST_PERSON_MARKERS: tuple[str, ...] = (
    r"\byo\b", r"\bdiseñé\b", r"\barmé\b", r"\bcreé\b", r"\bprogramé\b",
    r"\blancé\b", r"\bescribí\b", r"\baprendí\b", r"\bdecidí\b", r"\bhice\b",
    r"\bmaqueté\b", r"\bconstruí\b", r"\btesteé\b", r"\bdeployé\b", r"\blideré\b",
    r"\borganicé\b", r"\bdocumenté\b", r"\bpresenté\b", r"\bme encargué\b",
    r"\bme tocó\b", r"\bmi rol\b", r"\bmi parte\b",
)

# Afirmar trabajo en solitario: exige respaldo explícito en la fuente.
# "solo" como adverbio ("solo me encargué", "solo quería") no cuenta: sólo vale
# cuando cierra la frase ("cableó el tablero solo.") o va pegado al verbo.
SOLO_MARKERS: tuple[str, ...] = (
    r"\bsol[oa](?=\s*(?:[.,;:!?)]|$|\s+y\b|\s+e\b))",
    r"\b(?:yo|lo hice|lo hizo|hice|hizo|trabajé|trabajó|armé|armó)\s+sol[oa]\b",
    r"\bpor mi (?:propia )?cuenta\b", r"\bsin ayuda\b",
)

MONTHS: tuple[str, ...] = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
    "septiembre", "setiembre", "octubre", "noviembre", "diciembre",
)
RELATIVE_TIME: tuple[str, ...] = (
    "hoy", "ayer", "anteayer", "esta semana", "este mes", "este año",
    "este finde", "el mes pasado", "la semana pasada", "el año pasado",
)
QUARTERS_RE = re.compile(
    r"\bq[1-4]\b|\b(?:primer|segundo|tercer|cuarto)\s+trimestre\b")

# Títulos/posiciones: nombrarlos exige que aparezcan en la fuente.
ROLE_TITLES: tuple[str, ...] = (
    "ceo", "cto", "cfo", "coo", "vp", "founder", "fundador", "fundadora",
    "lead", "líder", "lider", "manager", "gerente", "jefe", "jefa", "director",
    "directora", "coordinador", "coordinadora", "senior", "semi-senior", "ssr",
    "junior", "jr", "trainee", "intern", "head", "owner", "socio", "socia",
    "presidente", "presidenta", "mentor", "mentora", "consultor", "consultora",
    "freelance", "freelancer",
)

_NUM_RE = re.compile(r"\d+(?:[.,]\d+)*%?")
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


def normalize(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def _has_any(patterns: tuple[str, ...], text: str) -> bool:
    low = normalize(text)
    return any(re.search(p, low) for p in patterns)


def quote_in_text(quote: str | None, text: str) -> bool:
    """La cita existe literalmente en el texto (normalizando espacios y caso)."""
    if not quote:
        return False
    return normalize(quote) in normalize(text)


def _norm_num(tok: str) -> str:
    """'10.000' (es-AR) y '10000' son el mismo átomo; '2,5' y '2.5' también."""
    tok = tok.rstrip("%")
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", tok):
        return re.sub(r"[.,]", "", tok)
    return tok.replace(",", ".")


def numeric_tokens(text: str) -> set[str]:
    return {_norm_num(m.group(0)) for m in _NUM_RE.finditer(normalize(text))}


def _vocab_tokens(vocab: tuple[str, ...], text: str) -> set[str]:
    low = normalize(text)
    return {t for t in vocab
            if re.search(rf"(?<![\w.]){re.escape(t)}(?![\w])", low)}


def tech_tokens(text: str) -> set[str]:
    return _vocab_tokens(TECH_VOCAB, text)


def role_title_tokens(text: str) -> set[str]:
    return _vocab_tokens(ROLE_TITLES, text)


def temporal_tokens(text: str) -> set[str]:
    found = _vocab_tokens(MONTHS + RELATIVE_TIME, text)
    found.update(m.group(0) for m in QUARTERS_RE.finditer(normalize(text)))
    return found


def unsupported_atoms(text: str, source: str) -> list[str]:
    """Átomos duros presentes en `text` y ausentes de `source` (orden estable)."""
    missing: list[str] = []
    for label, tokens in (
        ("número", numeric_tokens(text) - numeric_tokens(source)),
        ("fecha", temporal_tokens(text) - temporal_tokens(source)),
        ("herramienta", tech_tokens(text) - tech_tokens(source)),
        ("rol", role_title_tokens(text) - role_title_tokens(source)),
    ):
        missing.extend(f"{label}:{t}" for t in sorted(tokens))
    return missing


def asserts_first_person(text: str) -> bool:
    return _has_any(FIRST_PERSON_MARKERS, text)


def asserts_solo(text: str) -> bool:
    return _has_any(SOLO_MARKERS, text)


def first_person_overclaim(text: str, source_quote: str | None) -> bool:
    """El hecho se narra en primera persona pero la cita no lo declara así
    (ej. texto "yo cableé el tablero" sobre cita "cableamos el tablero")."""
    return (bool(source_quote) and asserts_first_person(text)
            and not asserts_first_person(source_quote))


def solo_overclaim(text: str, source: str) -> bool:
    """Afirma trabajo en solitario que la fuente no declara."""
    return asserts_solo(text) and not asserts_solo(source)


def fact_rejection_reasons(*, text: str, source_quote: str | None,
                           transcript: str) -> list[str]:
    """Motivos por los que un hecho extraído NO puede entrar como verificado."""
    if not quote_in_text(source_quote, transcript):
        return ["cita no literal del transcript"]
    # Los números se respaldan con la cita del hecho, no con todo el relato:
    # un "8" de otra parte del audio no valida una métrica inventada.
    reasons = [f"dato sin sustento ({atom})"
               for atom in unsupported_atoms(text, transcript)
               if not atom.startswith("número:")]
    reasons += [f"dato sin sustento ({atom})"
                for atom in unsupported_atoms(text, source_quote or "")
                if atom.startswith("número:")]
    if first_person_overclaim(text, source_quote):
        reasons.append("atribución en primera persona sin respaldo de la cita")
    if solo_overclaim(text, transcript):
        reasons.append("trabajo en solitario no declarado en el relato")
    return reasons


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT_SPLIT.split(text.strip()) if s.strip()]


def sentence_rejection_reasons(sentence: str, source: str) -> list[str]:
    reasons = [f"dato sin sustento ({atom})"
               for atom in unsupported_atoms(sentence, source)]
    if solo_overclaim(sentence, source):
        reasons.append("trabajo en solitario no declarado en los hechos")
    if asserts_first_person(sentence) and not asserts_first_person(source):
        reasons.append("atribución en primera persona sin respaldo en los hechos")
    return reasons


def filter_unsupported(body: str, source: str) -> tuple[str, list[str]]:
    """Quita del borrador las oraciones con afirmaciones sin sustento.

    Devuelve (texto filtrado, oraciones descartadas). Lo que se queda es sólo
    lo que los `facts` aprobados respaldan; si el filtrado deja el cuerpo vacío,
    el llamador debe tratarlo como fallo del proveedor (borrador inventado).
    """
    paragraphs: list[str] = []
    removed: list[str] = []
    for paragraph in re.split(r"\n\s*\n", body.strip()):
        kept: list[str] = []
        for sentence in split_sentences(paragraph):
            if sentence_rejection_reasons(sentence, source):
                removed.append(sentence)
            else:
                kept.append(sentence)
        if kept:
            paragraphs.append(" ".join(kept))
    return "\n\n".join(paragraphs), removed
