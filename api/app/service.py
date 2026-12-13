from __future__ import annotations

import re
from datetime import datetime, timezone

from .db import Store
from .errors import ApiError, bad_request, invalid_state, not_found, revision_conflict
from .ids import new_id
from .llm.grounding import (
    fact_rejection_reasons,
    filter_unsupported,
    quote_in_text,
    unsupported_atoms,
)
from .llm.port import LLMError, LLMPort
from .media_store import MediaStore
from .models import (
    Achievement,
    ApproveAchievementRequest,
    Draft,
    ErrorDetail,
    Fact,
    GenerateDraftsRequest,
    GenerateDraftsResponse,
    MAX_CHARS,
    MediaAsset,
    OpenQuestion,
    PublishableDraft,
    UpdateAchievementRequest,
    UpdateDraftRequest,
    VoiceContext,
)
from .stt.port import STTError, TranscriberPort


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def quote_grounded(quote: str | None, transcript: str) -> bool:
    """R1: la cita debe existir literalmente en el transcript."""
    return quote_in_text(quote, transcript)


def _clean_title(raw: str | None) -> str | None:
    """Título sugerido por la extracción: recortado a 80 chars, nunca rellenado."""
    if not raw or not raw.strip():
        return None
    return fit_to_limit(raw.strip(), 80)


def _clean_occurred_on(raw: str | None) -> str | None:
    """YYYY-MM si la extracción trajo fecha válida (día se descarta); si no, None."""
    if not raw:
        return None
    m = re.match(r"^(\d{4})-(0?[1-9]|1[0-2])(?:-\d{2})?$", raw.strip())
    return f"{m.group(1)}-{int(m.group(2)):02d}" if m else None


def fit_to_limit(body: str, max_chars: int) -> str:
    """Compresión determinista: recorta oraciones desde el final; si una sola
    oración excede, trunca en el último espacio y agrega '…' (R5)."""
    body = body.strip()
    if len(body) <= max_chars:
        return body
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", body) if s.strip()]
    while len(sentences) > 1 and len(" ".join(sentences)) > max_chars:
        sentences.pop()
    body = " ".join(sentences)
    if len(body) > max_chars:
        cut = body[: max_chars - 1]
        cut = cut[: cut.rfind(" ")] if " " in cut else cut
        body = cut.rstrip(" .,;:") + "…"
    return body


class CoreService:
    """Servicios de dominio del issue #3, compartidos por HTTP, CLI y MCP.

    Todos los recursos pertenecen a una sesión anónima: `session_id` viaja en
    cada operación y una sesión ajena ve 404 (aislamiento por sesión).
    """

    def __init__(self, store: Store, media: MediaStore, llm: LLMPort,
                 transcriber: TranscriberPort | None = None):
        self.store = store
        self.media = media
        self.llm = llm
        self.transcriber = transcriber

    # --- media ---

    def upload_media(self, session_id: str, data: bytes, filename: str | None,
                     content_type: str | None, alt_text: str | None) -> MediaAsset:
        return self.media.save_attachment(data, filename, content_type, alt_text, session_id)

    # --- achievements ---

    def _check_ready(self, session_id: str) -> None:
        """403 si el onboarding no está completo (HTTP siempre pasa por acá)."""
        found = self.store.get_profile(session_id)
        ready = found[0].ready_for_achievement if found else False
        if not ready:
            raise ApiError(
                403, "onboarding_incomplete",
                "Onboarding incompleto: se necesita profesión, foto y una fuente de "
                "estilo (writing_sample o posts importados). Completá /session/profile/complete.")

    def create_achievement(
        self,
        *,
        session_id: str,
        input_type: str,
        bypass_onboarding_gate: bool = False,
        text: str | None = None,
        photo_id: str | None = None,
        media_ids: list[str] | None = None,
        source_metadata: dict | None = None,
        audio: tuple[bytes, str | None, str | None] | None = None,
        photo: tuple[bytes, str | None, str | None] | None = None,
    ) -> Achievement:
        if not bypass_onboarding_gate:
            self._check_ready(session_id)
        if photo is not None:
            if media_ids is not None or photo_id:
                raise bad_request("Usá el archivo o los adjuntos ya subidos.", "invalid_media")
            photo_id = self.media.save_attachment(*photo, alt_text=None,
                                                   session_id=session_id).photo_id
        photo_id, media_ids = self.media.attachments(session_id, photo_id, media_ids)

        audio_path: str | None = None
        transcript = (text or "").strip()
        error: ErrorDetail | None = None

        if audio is not None:
            audio_path = self.media.save_audio(*audio)
            if self.transcriber is None:
                error = ErrorDetail(code="stt_unavailable",
                                    message="No hay transcriptor configurado.",
                                    retryable=True)
            else:
                try:
                    transcript = self.transcriber.transcribe(
                        self.media.audio_local_path(audio_path), audio[2])
                    if text:
                        transcript = f"{transcript.strip()} {text.strip()}"
                except STTError as e:
                    error = ErrorDetail(code=e.code, message=str(e), retryable=True)
        if not transcript:
            if error is None:
                raise bad_request("Se necesita `text` (>=10 chars) o `audio`.",
                                  code="missing_input")

        facts: list[Fact] = []
        questions: list[OpenQuestion] = []
        suggested_title: str | None = None
        occurred_on: str | None = None
        if error is None:
            try:
                result = self.llm.extract(transcript)
            except LLMError as e:
                error = ErrorDetail(code=e.code, message=str(e), retryable=True)
            else:
                suggested_title = _clean_title(result.suggested_title)
                occurred_on = _clean_occurred_on(result.occurred_on)
                fact_source = "mcp" if input_type == "mcp" else "transcript"
                n = 0
                for f in result.facts:
                    reasons = fact_rejection_reasons(
                        text=f.text, source_quote=f.source_quote,
                        transcript=transcript)
                    if not reasons:
                        n += 1
                        facts.append(Fact(id=f"fact_{n}", category=f.category,
                                          text=f.text, source_quote=f.source_quote,
                                          source=fact_source))
                    else:
                        # R1: afirmación sin respaldo textual → pregunta, nunca hecho.
                        questions.append(OpenQuestion(
                            id=f"q_{len(questions) + 1}", field="unverified_claim",
                            question=(f"Afirmación sin respaldo en el texto: '{f.text}' "
                                      f"({'; '.join(reasons)}). ¿Confirmar?"),
                        ))
                for q in result.open_questions:
                    if unsupported_atoms(q.question, transcript):
                        # La pregunta introduce datos que el relato no menciona:
                        # también es invención, se descarta.
                        continue
                    questions.append(OpenQuestion(
                        id=f"q_{len(questions) + 1}", field=q.field, question=q.question))

        status = "failed" if error else "needs_review"
        achievement = Achievement(
            id=new_id("ach"), input_type=input_type, status=status, revision=1,
            photo_id=photo_id, media_ids=media_ids, transcript=transcript, facts=facts,
            open_questions=questions, suggested_title=suggested_title,
            occurred_on=occurred_on, error=error,
        )
        self.store.save_achievement(achievement, session_id, source_metadata,
                                    audio_path, _now())
        return achievement

    def get_achievement(self, session_id: str, achievement_id: str) -> Achievement:
        owner = self.store.achievement_session(achievement_id)
        a = self.store.get_achievement(achievement_id)
        if a is None or owner != session_id:
            raise not_found("achievement", achievement_id)
        return a

    def list_achievements(self, session_id: str) -> list[Achievement]:
        return self.store.list_achievements(session_id)

    def update_achievement(self, session_id: str, achievement_id: str,
                           req: UpdateAchievementRequest) -> Achievement:
        a = self.get_achievement(session_id, achievement_id)
        if req.revision != a.revision:
            raise revision_conflict("achievement", req.revision, a.revision)

        if req.model_fields_set & {"photo_id", "media_ids"}:
            a.photo_id, a.media_ids = self.media.attachments(session_id, req.photo_id, req.media_ids)

        stored = {f.id: f for f in a.facts}
        facts: list[Fact] = []
        for f in req.facts:
            prev = stored.get(f.id)
            if prev and prev.source != "user" and prev.text == f.text:
                # Sin cambios de texto: conserva trazabilidad original.
                facts.append(Fact(id=f.id, category=f.category or prev.category,
                                  text=f.text, source_quote=prev.source_quote,
                                  source=prev.source))
            else:
                facts.append(Fact(id=f.id, category=f.category, text=f.text,
                                  source_quote=None, source="user"))
        a.facts = facts
        a.revision += 1
        if a.status in ("approved", "failed"):
            a.status = "needs_review"  # R4: editar un aprobado reabre revisión; R6: recuperación manual
            a.error = None
        self.store.save_achievement(a, session_id,
                                    self.store.achievement_source_metadata(a.id),
                                    self.store.achievement_audio_path(a.id), _now())
        return a

    def approve_achievement(self, session_id: str, achievement_id: str,
                            req: ApproveAchievementRequest) -> Achievement:
        a = self.get_achievement(session_id, achievement_id)
        if req.revision != a.revision:
            raise revision_conflict("achievement", req.revision, a.revision)
        if a.status == "approved":
            return a
        if a.status != "needs_review":
            raise invalid_state(
                f"El logro está en estado '{a.status}'; sólo se puede aprobar 'needs_review'.")
        a.status = "approved"
        self.store.save_achievement(a, session_id,
                                    self.store.achievement_source_metadata(a.id),
                                    self.store.achievement_audio_path(a.id), _now())
        return a

    # --- drafts ---

    def generate_drafts(self, session_id: str, achievement_id: str,
                        req: GenerateDraftsRequest) -> GenerateDraftsResponse:
        a = self.get_achievement(session_id, achievement_id)
        if req.achievement_revision != a.revision:
            raise revision_conflict("achievement", req.achievement_revision, a.revision)
        if a.status != "approved":
            raise invalid_state(
                f"El logro está en estado '{a.status}'; generar borradores exige 'approved' (R3).")

        voice = req.voice_context
        if voice is None:
            found = self.store.get_profile(session_id)
            if found and found[0].onboarding_status == "complete":
                voice = found[0].voice_context  # snapshot congelado del perfil

        # Una fuente por hecho: la primera persona y el "solo" se validan contra
        # el hecho que respalda cada oración, no contra el total de hechos.
        sources = [f"{f.text} {f.source_quote or ''}".strip() for f in a.facts]
        # Primero se generan y validan todos; se guardan sólo si salieron todos,
        # así un 502 no deja borradores sueltos de una red.
        bodies: list[tuple[str, str, int]] = []
        for platform in dict.fromkeys(req.platforms):
            max_chars = MAX_CHARS[platform]
            target = {
                "short": {"linkedin": 500, "x": 140},
                "medium": {"linkedin": 1200, "x": 220},
            }.get(req.length, MAX_CHARS)[platform]
            try:
                body = self.llm.draft(platform=platform, facts=a.facts,
                                      voice=voice, max_chars=target,
                                      **({"length": req.length} if req.length else {}))
            except LLMError as e:
                raise ApiError(502, e.code, str(e), retryable=True) from e
            body, dropped = filter_unsupported(body, sources)
            if not body.strip():
                raise ApiError(502, "llm_unsupported_draft",
                               "El borrador no tenía sustento en los hechos "
                               "aprobados. Revisá o agregá hechos y volvé a "
                               "generar.", retryable=False)
            bodies.append((platform, fit_to_limit(body, target), max_chars))

        drafts: list[Draft] = []
        for platform, body, max_chars in bodies:
            prefix = "drf_li" if platform == "linkedin" else "drf_x"
            draft = Draft(
                id=new_id(prefix), achievement_id=a.id,
                achievement_revision=a.revision, platform=platform, revision=1,
                status="ready_to_publish", photo_id=a.photo_id, media_ids=a.media_ids, body=body,
                char_count=len(body), max_chars=max_chars,
                used_fact_ids=[f.id for f in a.facts],
            )
            self.store.save_draft(draft, session_id, _now())
            drafts.append(draft)
        return GenerateDraftsResponse(
            achievement_id=a.id, achievement_revision=a.revision, drafts=drafts)

    def list_drafts(self, session_id: str, achievement_id: str) -> list[Draft]:
        self.get_achievement(session_id, achievement_id)
        return self.store.list_drafts(achievement_id)

    def delete_achievement(self, session_id: str, achievement_id: str) -> None:
        self.get_achievement(session_id, achievement_id)
        self.store.delete_achievement(achievement_id, session_id)

    def get_draft(self, session_id: str, draft_id: str) -> Draft:
        owner = self.store.draft_session(draft_id)
        d = self.store.get_draft(draft_id)
        if d is None or owner != session_id:
            raise not_found("draft", draft_id)
        return d

    def update_draft(self, session_id: str, draft_id: str,
                     req: UpdateDraftRequest) -> Draft:
        d = self.get_draft(session_id, draft_id)
        if req.revision != d.revision:
            raise revision_conflict("draft", req.revision, d.revision)
        if len(req.body) > d.max_chars:
            raise bad_request(
                f"El texto excede {d.max_chars} caracteres para {d.platform} "
                f"({len(req.body)}).", code="body_too_long")
        if req.model_fields_set & {"photo_id", "media_ids"}:
            d.photo_id, d.media_ids = self.media.attachments(session_id, req.photo_id, req.media_ids)
        d.body = req.body
        d.char_count = len(req.body)
        d.revision += 1
        self.store.save_draft(d, session_id, _now())
        return d

    # --- handoff #3 -> #5 (R7) ---

    def get_publishable_draft(self, draft_id: str,
                              expected_revision: int) -> PublishableDraft:
        """Contrato interno para api/social: función Python, sin sesión (server-to-server)."""
        d = self.store.get_draft(draft_id)
        if d is None:
            raise not_found("draft", draft_id)
        if expected_revision != d.revision:
            raise revision_conflict("draft", expected_revision, d.revision)
        owner = self.store.draft_session(d.id)
        if owner is None:
            raise not_found("draft", d.id)
        return self.publication_payload(owner, d, include_files=True)

    def publication_payload(self, owner: str, d: Draft, *, include_files: bool) -> PublishableDraft:
        media = []
        for asset, ref in self.media.resolve_assets(owner, d.media_ids):
            media.append({
                "photo_id": asset.photo_id,
                "mime_type": asset.mime_type,
                "local_path": (self.media.materialize(ref) or "") if include_files else "",
                "alt_text": asset.alt_text,
            })
        return PublishableDraft(
            draft_id=d.id, draft_revision=d.revision, platform=d.platform,
            body=d.body, media=media[0] if media else None, extra_media=media[1:],
        )
