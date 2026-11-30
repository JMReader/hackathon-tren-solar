// Local mock of /drafts/{id}/publications and /drafts/{id}/assisted-share,
// mirroring api/social/service.py so `next dev` without a backend exercises
// the full publish flow (LinkedIn connected) and the assisted-share fallback (X).
import { findOwnedDraft } from "./mock-achievements"
import { apiError, requireSession } from "./mock-store"
import type { AssistedShare, Platform, Publication } from "./types"

const MIN_KEY = 8
const MAX_KEY = 255

const LABEL: Record<Platform, string> = { linkedin: "LinkedIn", x: "X" }
const COMPOSERS: Record<Platform, { base: string; official: boolean; params?: Record<string, string> }> = {
  x: { base: "https://x.com/intent/post", official: true },
  linkedin: { base: "https://www.linkedin.com/feed/", official: false, params: { shareActive: "true" } },
}
const EXTERNAL_URL: Record<Platform, (postId: string) => string> = {
  linkedin: (p) => `https://www.linkedin.com/feed/update/urn:li:share:${p}/`,
  x: (p) => `https://x.com/i/web/status/${p}`,
}

interface StoredPublication {
  owner: string
  fingerprint: string
  value: Publication
}
interface Store {
  publications: Map<string, StoredPublication>
}
const g = globalThis as typeof globalThis & { __trenSolarPublications?: Store }
const store: Store = (g.__trenSolarPublications ??= { publications: new Map() })

const newId = (prefix: string) => `${prefix}_${crypto.randomUUID().replaceAll("-", "").slice(0, 12)}`

function publicationsFor(ownerId: string, draftId: string): StoredPublication[] {
  return [...store.publications.values()]
    .filter((p) => p.owner === ownerId && p.value.draft_id === draftId)
    .sort((a, b) => (b.value.published_at ?? "").localeCompare(a.value.published_at ?? ""))
}

export function listPublications(request: Request, draftId: string): Response {
  const s = requireSession(request)
  if (s instanceof Response) return s
  if (!findOwnedDraft(s.id, draftId)) return apiError(404, "not_found", "No existe ese borrador")
  return Response.json(publicationsFor(s.id, draftId).map((p) => p.value))
}

export async function publishDraft(request: Request, draftId: string): Promise<Response> {
  const s = requireSession(request)
  if (s instanceof Response) return s

  const key = request.headers.get("idempotency-key")
  if (!key) return apiError(400, "IDEMPOTENCY_KEY_REQUIRED", "Falta el encabezado Idempotency-Key.")
  if (key.length < MIN_KEY || key.length > MAX_KEY)
    return apiError(400, "INVALID_IDEMPOTENCY_KEY", "La clave de idempotencia no es válida.")

  const body = (await request.json().catch(() => null)) as {
    draft_revision?: number
    confirm_publish?: boolean
  } | null
  if (body?.confirm_publish !== true)
    return apiError(400, "CONFIRMATION_REQUIRED", "Confirmá el texto y la foto final antes de publicar.")

  const fingerprint = `${draftId}:${body.draft_revision}`
  for (const stored of store.publications.values()) {
    if (stored.owner === s.id && stored.value.idempotency_key === key) {
      if (stored.fingerprint !== fingerprint)
        return apiError(409, "IDEMPOTENCY_KEY_REUSED", "Esa clave de idempotencia ya se usó para otro envío.")
      return Response.json(stored.value, { headers: { "Idempotent-Replayed": "true" } })
    }
  }

  const draft = findOwnedDraft(s.id, draftId)
  if (!draft) return apiError(404, "DRAFT_NOT_FOUND", "No encontramos ese borrador.")
  if (draft.revision !== body.draft_revision)
    return apiError(409, "REVISION_CONFLICT", "El borrador cambió. Revisá la versión actual antes de publicar.")

  const label = LABEL[draft.platform]
  const connection = s.connections[draft.platform]
  if (!connection.can_publish_text)
    return apiError(
      409,
      connection.status === "access_unavailable" ? "ACCESS_UNAVAILABLE" : "CONNECTION_REQUIRED",
      connection.reason ?? `No se puede publicar en ${label}.`,
    )
  if (draft.photo_id && !connection.can_publish_image)
    return apiError(
      409,
      "IMAGE_UNAVAILABLE",
      `${label} no permite publicar la foto desde la app. Quitá la foto o publicala manualmente.`,
    )

  const latest = publicationsFor(s.id, draftId)[0]?.value
  if (latest) {
    if (latest.status === "publishing")
      return apiError(409, "PUBLICATION_IN_PROGRESS", `Ya se está publicando en ${label}.`, true)
    if (latest.status === "unknown")
      return apiError(409, "RECONCILIATION_REQUIRED", `No sabemos si el post llegó a ${label}. Verificá en la red antes de reintentar.`)
    if (latest.status === "succeeded")
      return apiError(409, "ALREADY_PUBLISHED", `Este borrador ya se publicó en ${label}.`)
    if (latest.status === "failed" && latest.error && !latest.error.retryable)
      return apiError(409, "NOT_RETRYABLE", latest.error.message)
  }

  const externalId = newId("post")
  const publication: Publication = {
    id: newId("pub"),
    draft_id: draft.id,
    draft_revision: draft.revision,
    platform: draft.platform,
    idempotency_key: key,
    status: "succeeded",
    external_post_id: externalId,
    external_url: EXTERNAL_URL[draft.platform](externalId),
    published_at: new Date().toISOString(),
    error: null,
  }
  store.publications.set(publication.id, { owner: s.id, fingerprint, value: publication })
  return Response.json(publication)
}

export function getAssistedShare(request: Request, draftId: string): Response {
  const s = requireSession(request)
  if (s instanceof Response) return s
  const draft = findOwnedDraft(s.id, draftId)
  if (!draft) return apiError(404, "not_found", "No existe ese borrador")

  const composer = COMPOSERS[draft.platform]
  const params = new URLSearchParams({ ...(composer.params ?? {}), text: draft.body })
  const share: AssistedShare = {
    draft_id: draft.id,
    draft_revision: draft.revision,
    platform: draft.platform,
    text: draft.body,
    photo_id: draft.photo_id,
    composer_url: `${composer.base}?${params.toString()}`,
    official: composer.official,
    attaches_photo: false,
    notice: `Se abre ${LABEL[draft.platform]} con el texto listo. Adjuntá la foto y tocá Publicar allí. Como la publicación ocurre fuera de la app, no podemos confirmar si se publicó.`,
  }
  return Response.json(share)
}
