"use client"

import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query"
import { useSyncExternalStore } from "react"
import { toast } from "@/components/ui/toast"
import { achievementsIndex, type AchievementEntry } from "@/lib/achievements-index"
import { addCurrentPortfolioItem, fetchCurrentPortfolio, updatePortfolio } from "@/portfolio/portfolio-api"
import { ApiRequestError, apiFetch } from "./client"
import type { Achievement, ApiError, AssistedShare, Draft, DraftLength, MediaAsset, Fact, GenerateDraftsResponse, Platform, Publication } from "./types"

const achievementKey = (id: string) => ["achievement", id] as const
/** Same key the portfolio editor uses, so both read one list. */
const listKey = (sessionId: string | undefined) => ["achievements", sessionId] as const
const draftKey = (id: string) => ["draft", id] as const

export function apiErrorMessage(error: unknown, fallback: string) {
  if (error instanceof ApiRequestError) {
    const detail = (error.body as ApiError | null)?.error
    if (detail?.message) return detail.message
  }
  return fallback
}

export function apiErrorCode(error: unknown) {
  return error instanceof ApiRequestError ? (error.body as ApiError | null)?.error?.code : undefined
}

function onConflictOrError(queryClient: QueryClient, key: readonly unknown[], error: unknown) {
  if (error instanceof ApiRequestError && error.status === 409) {
    void queryClient.invalidateQueries({ queryKey: key })
    toast.error("Esto cambió desde otra pestaña", { description: "Recargamos la última versión. Volvé a aplicar tu cambio." })
    return
  }
  toast.error("No se pudo guardar", { description: apiErrorMessage(error, "Revisá tu conexión e intentá de nuevo.") })
}

const EMPTY: AchievementEntry[] = []
const cache = new Map<string, { raw: string; entries: AchievementEntry[] }>()

/** Achievements this browser created in the current session, newest first. */
export function useAchievementEntries(sessionId: string | undefined) {
  return useSyncExternalStore(
    achievementsIndex.subscribe,
    () => {
      if (!sessionId) return EMPTY
      const entries = achievementsIndex.list(sessionId)
      const raw = JSON.stringify(entries)
      const hit = cache.get(sessionId)
      if (hit?.raw === raw) return hit.entries
      cache.set(sessionId, { raw, entries })
      return entries
    },
    () => EMPTY,
  )
}

export function useAchievement(id: string | undefined, sessionId: string | undefined) {
  return useQuery({
    queryKey: achievementKey(id ?? ""),
    enabled: Boolean(id && sessionId),
    queryFn: () => apiFetch<Achievement>(`/achievements/${id}`),
  })
}

export function useAchievementList(sessionId: string | undefined) {
  return useQuery({
    queryKey: listKey(sessionId),
    enabled: Boolean(sessionId),
    queryFn: () => apiFetch<Achievement[]>("/achievements"),
  })
}

/**
 * Draft ids per network for an achievement: the ones this browser generated, or the
 * latest ones the API keeps (GET /achievements/{id}/drafts) when logged in elsewhere.
 */
export function useDraftIds(achievementId: string | undefined, sessionId: string | undefined) {
  const local = useAchievementEntries(sessionId).find((e) => e.id === achievementId)?.drafts
  const remote = useQuery({
    queryKey: ["achievement-drafts", achievementId],
    enabled: Boolean(achievementId && sessionId && !local),
    queryFn: () => apiFetch<Draft[]>(`/achievements/${achievementId}/drafts`),
  })
  if (local) return { ids: local, isPending: false }
  const ids: Partial<Record<Platform, string>> = {}
  for (const d of remote.data ?? []) ids[d.platform] ??= d.id
  return { ids: Object.keys(ids).length ? ids : null, isPending: remote.isPending && Boolean(achievementId && sessionId) }
}

export function useDeleteAchievement(id: string, sessionId: string | undefined) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<void>(`/achievements/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: achievementKey(id) })
      void queryClient.invalidateQueries({ queryKey: listKey(sessionId) })
      void queryClient.invalidateQueries({ queryKey: ["portfolio-summary"] })
      void queryClient.invalidateQueries({ queryKey: ["portfolio-draft"] })
    },
    onError: (error) => toast.error("No se pudo borrar", { description: apiErrorMessage(error, "Intentá de nuevo.") }),
  })
}

export function useStoredPortfolio(sessionId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["portfolio-summary", sessionId],
    enabled: Boolean(sessionId) && enabled,
    queryFn: () => fetchCurrentPortfolio().catch(() => null),
  })
}

/** The person chose to add this approved achievement to their portfolio.
 *  The add endpoint only takes the id, so an edited title/date lands via PATCH afterwards. */
export function useAddToPortfolio(achievementId: string, sessionId: string | undefined) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (meta: { title: string; occurred_on: string } = { title: "", occurred_on: "" }) => {
      const portfolio = await addCurrentPortfolioItem(achievementId)
      const item = portfolio.items.find((i) => i.achievement_id === achievementId)
      if (!item) return portfolio
      const next = { ...item, title: meta.title.trim() || item.title, occurred_on: meta.occurred_on || null }
      if (next.title === item.title && next.occurred_on === item.occurred_on) return portfolio
      return updatePortfolio(portfolio.id, {
        revision: portfolio.revision,
        items: portfolio.items.map((i) => (i.achievement_id === achievementId ? next : i)),
      })
    },
    onSuccess: (portfolio) => {
      queryClient.setQueryData(["portfolio-summary", sessionId], portfolio)
      void queryClient.invalidateQueries({ queryKey: ["portfolio-draft"] })
    },
    onError: (error) => {
      const code = apiErrorCode(error)
      toast.error("No se pudo sumar al portfolio", {
        description:
          code === "portfolio_full"
            ? "Tu portfolio ya tiene 12 logros. Quitá uno para sumar otro."
            : code === "cv_required"
              ? "Primero subí tu CV."
              : apiErrorMessage(error, "Revisá tu conexión e intentá de nuevo."),
      })
    },
  })
}

async function uploadAttachment(file: File) {
  if (file.type === "video/mp4") {
    const start = await apiFetch<{ upload_url: string | null; photo_id: string | null }>("/media/video/start", {
      method: "POST", json: { size_bytes: file.size },
    })
    if (start.upload_url) {
      const response = await fetch(start.upload_url, {
        method: "PUT", body: file, credentials: "omit", headers: { "Content-Type": file.type },
      })
      if (!response.ok) throw new ApiRequestError(response.status, { error: { message: "No pudimos subir el video. Volvé a intentarlo." } })
      return apiFetch<MediaAsset>("/media/video/complete", { method: "POST", json: { photo_id: start.photo_id } })
    }
  }
  const formData = new FormData()
  formData.append("file", file)
  return apiFetch<MediaAsset>("/media", { method: "POST", formData })
}

export type CreateAchievementInput =
  | { kind: "audio"; audio: Blob; files: File[] }
  | { kind: "text"; text: string; files: File[] }

export function useCreateAchievement(sessionId: string | undefined) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (input: CreateAchievementInput) => {
      const form = new FormData()
      form.append("input_type", input.kind)
      const assets = await Promise.all(input.files.map(uploadAttachment))
      for (const asset of assets) form.append("media_ids", asset.photo_id)
      if (input.kind === "audio") {
        const ext = input.audio.type.includes("mp4") ? "m4a" : input.audio.type.includes("ogg") ? "ogg" : "webm"
        form.append("audio", input.audio, `logro.${ext}`)
      } else form.append("text", input.text)
      return apiFetch<Achievement>("/achievements", { method: "POST", formData: form })
    },
    onSuccess: (achievement) => {
      queryClient.setQueryData(achievementKey(achievement.id), achievement)
      void queryClient.invalidateQueries({ queryKey: listKey(sessionId) })
      if (sessionId) achievementsIndex.add(sessionId, achievement.id)
    },
  })
}

export function useUpdateFacts(id: string) {
  const queryClient = useQueryClient()
  return useMutation({
    scope: { id: `achievement-${id}` },
    mutationFn: (facts: Fact[]) => {
      const current = queryClient.getQueryData<Achievement>(achievementKey(id))
      return apiFetch<Achievement>(`/achievements/${id}`, {
        method: "PATCH",
        json: { revision: current?.revision ?? 1, facts },
      })
    },
    onSuccess: (a) => {
      queryClient.setQueryData(achievementKey(id), a)
      void queryClient.invalidateQueries({ queryKey: ["achievements"] })
    },
    onError: (error) => onConflictOrError(queryClient, achievementKey(id), error),
  })
}

/** Approve the current revision and generate one draft per network (R3: drafts need approval). */
export function useApproveAndDraft(id: string, sessionId: string | undefined) {
  const queryClient = useQueryClient()
  return useMutation({
    scope: { id: `achievement-${id}` },
    mutationFn: async (length: DraftLength) => {
      const current = queryClient.getQueryData<Achievement>(achievementKey(id))
      const approved = await apiFetch<Achievement>(`/achievements/${id}/approve`, {
        method: "POST",
        json: { revision: current?.revision ?? 1 },
      })
      queryClient.setQueryData(achievementKey(id), approved)
      return apiFetch<GenerateDraftsResponse>(`/achievements/${id}/drafts`, {
        method: "POST",
        json: { achievement_revision: approved.revision, length, platforms: ["linkedin", "x"] },
      })
    },
    onSuccess: ({ drafts }) => {
      const ids: Partial<Record<Platform, string>> = {}
      for (const d of drafts) {
        queryClient.setQueryData(draftKey(d.id), d)
        ids[d.platform] = d.id
      }
      if (sessionId) achievementsIndex.setDrafts(sessionId, id, ids)
      void queryClient.invalidateQueries({ queryKey: listKey(sessionId) })
    },
    onError: (error) => {
      if (error instanceof ApiRequestError && error.status === 502) {
        toast.error("No pudimos escribir los posts", {
          description:
            apiErrorCode(error) === "llm_unsupported_draft"
              ? "El texto que salió no se apoyaba en tus hechos. Revisá o sumá hechos y volvé a probar."
              : "El generador no respondió. Probá de nuevo en un momento.",
        })
        return
      }
      onConflictOrError(queryClient, achievementKey(id), error)
    },
  })
}

export function useDraft(id: string | undefined, sessionId: string | undefined) {
  return useQuery({
    queryKey: draftKey(id ?? ""),
    enabled: Boolean(id && sessionId),
    queryFn: () => apiFetch<Draft>(`/drafts/${id}`),
  })
}

export function useUpdateDraft(id: string) {
  const queryClient = useQueryClient()
  return useMutation({
    scope: { id: `draft-${id}` },
    mutationFn: (body: string) => {
      const current = queryClient.getQueryData<Draft>(draftKey(id))
      return apiFetch<Draft>(`/drafts/${id}`, { method: "PATCH", json: { revision: current?.revision ?? 1, body } })
    },
    onSuccess: (d) => queryClient.setQueryData(draftKey(id), d),
    onError: (error) => onConflictOrError(queryClient, draftKey(id), error),
  })
}

const publicationsKey = (draftId: string) => ["publications", draftId] as const

/** Publications already attempted for a draft, newest first (persisted server-side). */
export function useDraftPublications(draftId: string | undefined, sessionId: string | undefined) {
  return useQuery({
    queryKey: publicationsKey(draftId ?? ""),
    enabled: Boolean(draftId && sessionId),
    queryFn: () => apiFetch<Publication[]>(`/drafts/${draftId}/publications`),
    refetchInterval: (query) =>
      query.state.data?.some((p) => p.status === "publishing" || p.status === "unknown") ? 4000 : false,
  })
}

/** El envío quedó en duda (unknown) y la persona verificó que no salió: libera el borrador para reintentar. */
export function useResolveNotPublished(draftId: string | undefined) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (publicationId: string) =>
      apiFetch<Publication>(`/publications/${publicationId}/resolution`, { method: "POST", json: { outcome: "not_published" } }),
    onSettled: () => {
      if (draftId) void queryClient.invalidateQueries({ queryKey: publicationsKey(draftId) })
    },
    onError: (error) => toast.error("No pudimos actualizar el estado", { description: apiErrorMessage(error, "Probá de nuevo en un momento.") }),
  })
}

export function usePublishDraft(draft: Draft | undefined) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => {
      if (!draft) throw new Error("Borrador todavía no cargado")
      return apiFetch<Publication>(`/drafts/${draft.id}/publications`, {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        json: { draft_revision: draft.revision, confirm_publish: true },
      })
    },
    onSuccess: (publication) => {
      if (!draft) return
      queryClient.setQueryData(publicationsKey(draft.id), (old: Publication[] | undefined) => [
        publication,
        ...(old ?? []),
      ])
      void queryClient.invalidateQueries({ queryKey: publicationsKey(draft.id) })
    },
    onError: () => {
      if (draft) void queryClient.invalidateQueries({ queryKey: publicationsKey(draft.id) })
    },
  })
}

export function useAssistedShare(draftId: string | undefined, sessionId: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ["assisted-share", draftId ?? ""],
    enabled: Boolean(draftId && sessionId && enabled),
    queryFn: () => apiFetch<AssistedShare>(`/drafts/${draftId}/assisted-share`),
    staleTime: 60_000,
  })
}
