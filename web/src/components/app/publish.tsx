"use client"

import { Check, ChevronLeft, Download, ExternalLink, LayoutTemplate, Mic, Pencil, Send, UserRound } from "lucide-react"
import Link from "next/link"
import { useParams, usePathname, useRouter } from "next/navigation"
import { useEffect, useState } from "react"
import { useQueryClient } from "@tanstack/react-query"
import {
  AlertDialog,
  AlertDialogBackdrop,
  AlertDialogClose,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog"
import { Badge } from "@/components/ui/badge"
import { Button, buttonStyles } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { CopyButton } from "@/components/ui/copy-button"
import { Field, FieldDescription, FieldError, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { SegmentedControl, SegmentedControlItem } from "@/components/ui/segmented-control"
import { Skeleton } from "@/components/ui/skeleton"
import { Switch } from "@/components/ui/switch"
import { Textarea } from "@/components/ui/textarea"
import { toast } from "@/components/ui/toast"
import {
  apiErrorCode,
  apiErrorMessage,
  useAchievement,
  useDraftIds,
  useAddToPortfolio,
  useApproveAndDraft,
  useAssistedShare,
  useDraft,
  useDraftPublications,
  usePublishDraft,
  useStoredPortfolio,
  useResolveNotPublished,
  useUpdateDraft,
} from "@/lib/api/achievements"
import { useConnectSocial, useSocialConnection } from "@/lib/api/hooks"
import type { Achievement, AuthorProfile, Draft, Platform } from "@/lib/api/types"
import { usePhotoUrl } from "@/lib/use-photo-url"
import { useIsClient } from "@/lib/use-is-client"
import { cn } from "@/lib/utils"
import { defaultAchievementTitle } from "@/portfolio/build-preview"
import { CvUploadField } from "@/portfolio/editor/cv-gate"
import type { PortfolioRecord } from "@/portfolio/portfolio-api"
import { getDeclinedAchievements, setAchievementDeclined } from "@/portfolio/storage"
import { formatOccurredOn } from "@/portfolio/theme"
import { PageSkeleton, useAppSession } from "./common"
import { AppPage, CreateSteps, PageTitle } from "./shell"

const NETWORK: Record<Platform, { name: string; mark: string; tone: string; handle: (p?: AuthorProfile) => string }> = {
  linkedin: { name: "LinkedIn", mark: "in", tone: "bg-[#0a66c2]", handle: (p) => p?.profession ?? "Tu profesión" },
  x: { name: "X", mark: "X", tone: "bg-[#111]", handle: () => "@tu_usuario" },
}
const PLATFORMS: Platform[] = ["linkedin", "x"]
const isPlatformParam = (value: string | null): value is Platform => value === "linkedin" || value === "x"

type PublishMutation = ReturnType<typeof usePublishDraft>
type ConnectionQuery = ReturnType<typeof useSocialConnection>
type PublicationsQuery = ReturnType<typeof useDraftPublications>

function publishErrorHandler(net: (typeof NETWORK)[Platform], connection: ConnectionQuery, publications: PublicationsQuery) {
  return (error: unknown) => {
    const code = apiErrorCode(error)
    if (code === "ALREADY_PUBLISHED") return void publications.refetch()
    if (code === "CONNECTION_REQUIRED" || code === "ACCESS_UNAVAILABLE") {
      void connection.refetch()
      toast.error(`Conectá tu cuenta de ${net.name}`, {
        description: apiErrorMessage(error, "Así el post sale con tu usuario."),
      })
      return
    }
    toast.error(`No se pudo publicar en ${net.name}`, {
      description: apiErrorMessage(error, "Revisá tu conexión e intentá de nuevo."),
    })
  }
}

/** Vuelta del OAuth: limpia social/result/reason/connected de la URL,
 *  refetchea conexiones y avisa el resultado con un toast. */
function useSocialReturn() {
  const router = useRouter()
  const pathname = usePathname()
  const queryClient = useQueryClient()
  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const failed = params.get("error") ?? params.get("connected_error")
    const platform = params.get("social") ?? params.get("connected") ?? (isPlatformParam(failed) ? failed : null)
    const result = params.get("result") ?? (params.get("connected") ? "connected" : failed ? "error" : null)
    if (!platform && !result) return
    const reason = params.get("reason") ?? (failed && !isPlatformParam(failed) ? failed : null)
    for (const key of ["social", "result", "reason", "connected", "error", "connected_error"]) params.delete(key)
    const qs = params.toString()
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false })
    void queryClient.invalidateQueries({ queryKey: ["connection"] })
    const name = isPlatformParam(platform) ? NETWORK[platform].name : null
    if (result === "connected" && name)
      toast.success(`Conectamos tu ${name}`, { description: "Ya podés publicar directo desde acá." })
    else if (result === "error")
      toast.error(name ? `No pudimos conectar ${name}` : "No pudimos conectar la red", {
        description: reason ? `Motivo: ${reason}.` : "Volvé a intentarlo.",
      })
  }, [router, pathname, queryClient])
}

function PublishPanel({ draft, publish, editing }: { draft: Draft; publish: PublishMutation; editing: boolean }) {
  const { sessionId } = useAppSession()
  const pathname = usePathname()
  const connection = useSocialConnection(draft.platform, sessionId)
  const connect = useConnectSocial(draft.platform, sessionId)
  const publications = useDraftPublications(draft.id, sessionId)
  const net = NETWORK[draft.platform]
  const state = connection.data?.status ?? "disconnected"
  const latest = publications.data?.[0]
  const succeeded = publications.data?.find((p) => p.status === "succeeded")
  const assisted = useAssistedShare(draft.id, sessionId, !succeeded)
  const inFlight = publish.isPending || latest?.status === "publishing"
  const failed = !succeeded && latest?.status === "failed"
  const uncertain = !succeeded && latest?.status === "unknown"
  const resolve = useResolveNotPublished(draft.id)

  const onPublish = () =>
    publish.mutate(undefined, { onError: publishErrorHandler(net, connection, publications) })

  return (
    <div className="flex flex-col gap-3 rounded-[18px] bg-fill-soft p-4">
      {succeeded ? (
        <div className="flex flex-wrap items-center gap-3">
          <Badge variant="accent">
            <Check aria-hidden /> Publicado
          </Badge>
          {succeeded.external_url ? (
            <a
              href={succeeded.external_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-[13px] font-medium text-accent-strong hover:underline"
            >
              Ver en {net.name} <ExternalLink aria-hidden className="size-3.5" />
            </a>
          ) : (
            <span className="text-[13px] text-ink-muted">Quedó en tu {net.name}.</span>
          )}
        </div>
      ) : state === "connected" ? (
        <>
          <p className="text-[13px] leading-relaxed text-ink-muted">
            {connection.data?.account_handle ? `Conectado como ${connection.data.account_handle}. ` : ""}
            {draft.photo_id && !connection.data?.can_publish_image
              ? `${net.name} puede rechazar la foto desde acá; si pasa, abrí el post asistido abajo.`
              : "Sale con el texto y la foto tal como están arriba."}
          </p>
          <div>
            <Button size="lg" disabled={editing || inFlight || uncertain} onClick={onPublish}>
              <Send aria-hidden /> {inFlight ? "Publicando…" : failed ? `Reintentar en ${net.name}` : `Publicar en ${net.name}`}
            </Button>
          </div>
        </>
      ) : state === "access_unavailable" ? (
        <p className="text-[13px] leading-relaxed text-ink-muted">
          {connection.data?.reason ?? `${net.name} no permite publicar desde la app.`} Usá el texto listo abajo.
        </p>
      ) : (
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="dark" size="lg" disabled={connect.isPending} onClick={() => connect.mutate(pathname)}>
            {connect.isPending ? "Abriendo…" : `Conectar ${net.name}`}
          </Button>
          <p className="text-xs text-ink-muted">Así el post sale con tu cuenta, sin copiar nada.</p>
        </div>
      )}
      {failed && (
        <p role="alert" className="text-xs leading-relaxed text-danger">
          {latest?.error?.message ?? "La última publicación falló. Podés reintentar."}
        </p>
      )}
      {uncertain && latest && (
        <div role="alert" className="flex flex-col gap-2">
          <p className="text-xs leading-relaxed text-ink-muted">
            No confirmamos si el último intento llegó a {net.name}. Mirá tu perfil: si el post está, ya quedó; si no está, avisanos y lo podés publicar de nuevo.
          </p>
          <Button variant="outline" size="sm" className="self-start" disabled={resolve.isPending} onClick={() => resolve.mutate(latest.id)}>
            {resolve.isPending ? "Actualizando…" : `No salió en ${net.name}`}
          </Button>
        </div>
      )}
      {assisted.data && !succeeded && (
        <a
          href={assisted.data.composer_url}
          target="_blank"
          rel="noreferrer"
          className="inline-flex min-h-11 items-center gap-1.5 self-start text-xs font-medium text-ink-muted hover:text-ink hover:underline"
        >
          Abrir {net.name} con el texto listo <ExternalLink aria-hidden className="size-3" />
        </a>
      )}
    </div>
  )
}

/** CTA principal: 1 clic para publicar en todas las redes conectadas que
 *  todavía no salieron, con confirmación clara y estado por red. Si falta
 *  conectar alguna, ofrece conectarla en 1 clic sin bloquear la otra. */
function PublishAll({
  drafts,
  publish,
  editing,
}: {
  drafts: Record<Platform, Draft>
  publish: Record<Platform, PublishMutation>
  editing: boolean
}) {
  const { sessionId } = useAppSession()
  const pathname = usePathname()
  const connLinkedin = useSocialConnection("linkedin", sessionId)
  const connX = useSocialConnection("x", sessionId)
  const pubsLinkedin = useDraftPublications(drafts.linkedin.id, sessionId)
  const pubsX = useDraftPublications(drafts.x.id, sessionId)
  const connectLinkedin = useConnectSocial("linkedin", sessionId)
  const connectX = useConnectSocial("x", sessionId)

  const nets = PLATFORMS.map((platform) => {
    const connection = platform === "linkedin" ? connLinkedin : connX
    const publications = platform === "linkedin" ? pubsLinkedin : pubsX
    const connect = platform === "linkedin" ? connectLinkedin : connectX
    const latest = publications.data?.[0]
    const succeeded = publications.data?.some((p) => p.status === "succeeded") ?? false
    return {
      platform,
      net: NETWORK[platform],
      connection,
      publications,
      connect,
      connected: connection.data?.can_publish_text === true,
      connectable: connection.data?.status !== "access_unavailable",
      succeeded,
      failed: !succeeded && latest?.status === "failed",
      inFlight: publish[platform].isPending || latest?.status === "publishing",
      uncertain: !succeeded && latest?.status === "unknown",
    }
  })
  const pending = nets.filter((n) => n.connected && !n.succeeded && !n.uncertain)
  const blocked = nets.filter((n) => !n.connected && !n.succeeded && n.connectable)
  const unavailable = nets.filter((n) => !n.connected && !n.succeeded && !n.connectable)
  const anyInFlight = nets.some((n) => n.inFlight)
  const connectionsReady = connLinkedin.data !== undefined && connX.data !== undefined
  if ((pending.length === 0 && blocked.length === 0 && unavailable.length === 0) || !connectionsReady) return null

  const fire = () =>
    pending.forEach((n) =>
      publish[n.platform].mutate(undefined, { onError: publishErrorHandler(n.net, n.connection, n.publications) }),
    )
  const ctaLabel =
    pending.length > 1 ? "Publicar en LinkedIn y X" : pending.length === 1 ? `Publicar en ${pending[0].net.name}` : null

  return (
    <Card className="gap-4 p-5">
      <div className="flex flex-wrap items-center gap-2">
        {nets.map((n) => (
          <Badge
            key={n.platform}
            variant={n.succeeded ? "accent" : n.failed ? "danger" : n.connected ? "default" : "neutral"}
          >
            {n.net.name}
            {n.inFlight
              ? " · publicando…"
              : n.succeeded
                ? " · publicado"
                : n.uncertain
                  ? " · sin confirmar"
                : n.failed
                  ? " · falló"
                  : n.connected
                    ? " · lista"
                    : n.connectable
                      ? " · sin conectar"
                      : " · no disponible"}
          </Badge>
        ))}
      </div>
      {editing && ctaLabel && (
        <p role="status" className="text-[13px] leading-relaxed text-ink">
          Guardá o descartá los cambios del post antes de publicar.
        </p>
      )}
      <p className="text-[13px] leading-relaxed text-ink-muted">
        Cada red confirma por su lado: si una falla, la otra no se traba. Si alguna no está conectada o no permite
        publicar desde la app, abajo podés copiar el texto y descargar la foto.
      </p>
      <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
        {ctaLabel && (
          <AlertDialog>
            <AlertDialogTrigger
              className={buttonStyles({ size: "lg" }) + " w-full sm:w-auto"}
              disabled={anyInFlight || editing}
            >
              <Send aria-hidden /> {ctaLabel}
            </AlertDialogTrigger>
            <AlertDialogBackdrop />
            <AlertDialogContent>
              <AlertDialogTitle>
                {pending.length > 1 ? "¿Publicar en LinkedIn y X?" : `¿Publicar en ${pending[0].net.name}?`}
              </AlertDialogTitle>
              <AlertDialogDescription>
                Sale con el texto y la foto tal como están. Si una red falla, la otra no se traba: abajo ves el
                estado de cada una con reintentar o copiar.
              </AlertDialogDescription>
              <div className="mt-5 flex justify-end gap-2">
                <AlertDialogClose>Cancelar</AlertDialogClose>
                <AlertDialogClose
                  value="confirm"
                  className={buttonStyles({ variant: "primary" })}
                  onClick={fire}
                >
                  {pending.length > 1 ? "Publicar en ambas" : "Publicar"}
                </AlertDialogClose>
              </div>
            </AlertDialogContent>
          </AlertDialog>
        )}
        {blocked.map((n) => (
          <Button
            key={n.platform}
            variant={ctaLabel ? "outline" : "dark"}
            size="lg"
            className="w-full sm:w-auto"
            disabled={n.connect.isPending}
            onClick={() => n.connect.mutate(pathname)}
          >
            {n.connect.isPending ? "Abriendo…" : `Conectar ${n.net.name}`}
          </Button>
        ))}
      </div>
    </Card>
  )
}

function DraftCard({
  draft,
  publish,
  onEditingChange,
  profile,
  photo,
  avatar,
  className,
}: {
  draft: Draft
  publish: PublishMutation
  onEditingChange?: (editing: boolean) => void
  profile?: AuthorProfile
  photo: string | null
  avatar: string | null
  className?: string
}) {
  const update = useUpdateDraft(draft.id)
  const [editing, setEditingState] = useState(false)
  const setEditing = (value: boolean) => {
    setEditingState(value)
    onEditingChange?.(value)
  }
  const [text, setText] = useState(draft.body)
  const net = NETWORK[draft.platform]
  const length = editing ? text.length : draft.char_count
  const over = length - draft.max_chars

  return (
    <Card className={cn("gap-4 p-5", className)}>
      <div className="flex items-center gap-2.5">
        <span className={cn("flex size-7 items-center justify-center rounded-lg text-xs font-bold text-white", net.tone)}>{net.mark}</span>
        <span className="text-sm font-medium text-ink">{net.name}</span>
        <Badge variant="neutral" className="ml-auto">
          {draft.platform === "x" ? "Hasta 280" : "Post largo"}
        </Badge>
      </div>

      <div className="flex items-center gap-3">
        <span className="flex size-10 shrink-0 items-center justify-center overflow-hidden rounded-full bg-sunken text-ink-muted">
          {avatar ? (
            // eslint-disable-next-line @next/next/no-img-element -- local preview
            <img src={avatar} alt="" className="size-full object-cover" />
          ) : (
            <UserRound aria-hidden className="size-5" />
          )}
        </span>
        <span className="min-w-0">
          <span className="block text-sm font-medium text-ink">Vos</span>
          <span className="block truncate text-xs text-ink-muted">{net.handle(profile)}</span>
        </span>
      </div>

      {editing ? (
        <div className="flex flex-col gap-2">
          <Textarea
            aria-label={`Editar post de ${net.name}`}
            value={text}
            rows={draft.platform === "x" ? 6 : 10}
            autoFocus
            aria-invalid={over > 0}
            onChange={(e) => setText(e.target.value)}
          />
          <div className="flex items-center justify-between gap-3 text-xs">
            <span className="text-ink-muted">Se guarda solo en {net.name}.</span>
            <span className={cn("tabular-nums", over > 0 ? "font-medium text-accent-strong" : "text-ink-muted")}>
              {length} / {draft.max_chars}
              {over > 0 && ` · sobran ${over}`}
            </span>
          </div>
          <div className="flex justify-end gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setText(draft.body)
                setEditing(false)
              }}
            >
              Deshacer
            </Button>
            <Button
              variant="dark"
              size="sm"
              disabled={over > 0 || text.trim().length === 0 || update.isPending}
              onClick={() =>
                update.mutateAsync(text).then(
                  () => setEditing(false),
                  () => undefined,
                )
              }
            >
              {update.isPending ? "Guardando…" : "Guardar"}
            </Button>
          </div>
        </div>
      ) : (
        <p className="text-[15px] leading-relaxed whitespace-pre-line text-ink">{draft.body}</p>
      )}

      {photo && (
        // eslint-disable-next-line @next/next/no-img-element -- local preview
        <img src={photo} alt="Foto del proyecto" className="max-h-48 w-full rounded-2xl object-cover sm:max-h-64" />
      )}

      <PublishPanel draft={draft} publish={publish} editing={editing} />

      <div className="mt-auto flex flex-wrap items-center gap-2 border-t border-divider pt-4">
        <span className="text-xs text-ink-muted tabular-nums">
          {draft.char_count} / {draft.max_chars}
        </span>
        <span className="ml-auto flex flex-wrap gap-2">
          {!editing && (
            <Button variant="ghost" size="sm" onClick={() => setEditing(true)}>
              <Pencil aria-hidden /> Editar
            </Button>
          )}
          {photo && (
            <a href={photo} download={`foto-${draft.platform}.jpg`} className={buttonStyles({ variant: "outline", size: "sm" })}>
              <Download aria-hidden /> Foto
            </a>
          )}
          <CopyButton
            value={draft.body}
            variant="primary"
            label="Copiar texto"
            copiedLabel="Copiado"
            disabled={editing}
            aria-label={`Copiar texto para ${net.name}`}
          />
        </span>
      </div>
    </Card>
  )
}

function Drafts({ ids, profile, photo }: { ids: Partial<Record<Platform, string>>; profile?: AuthorProfile; photo: string | null }) {
  const { sessionId } = useAppSession()
  const linkedin = useDraft(ids.linkedin, sessionId)
  const x = useDraft(ids.x, sessionId)
  const publishLinkedin = usePublishDraft(linkedin.data)
  const publishX = usePublishDraft(x.data)
  const [active, setActive] = useState<Platform>("linkedin")
  const avatar = usePhotoUrl(profile?.photo_id)
  const drafts = [linkedin, x]
  const publish: Record<Platform, PublishMutation> = { linkedin: publishLinkedin, x: publishX }
  const [editing, setEditing] = useState<Record<Platform, boolean>>({ linkedin: false, x: false })

  return (
    <div className="mt-6 flex flex-col gap-4 lg:mt-8">
      {linkedin.data && x.data && (
        <PublishAll drafts={{ linkedin: linkedin.data, x: x.data }} publish={publish} editing={editing.linkedin || editing.x} />
      )}
      <SegmentedControl
        value={active}
        onValueChange={(v) => setActive((v as Platform) ?? "linkedin")}
        aria-label="Red"
        className="self-stretch lg:hidden [&>*]:flex-1"
      >
        <SegmentedControlItem value="linkedin">LinkedIn</SegmentedControlItem>
        <SegmentedControlItem value="x">X</SegmentedControlItem>
      </SegmentedControl>
      <div className="grid gap-5 lg:grid-cols-2">
        {drafts.map((q, i) => {
          const platform: Platform = i === 0 ? "linkedin" : "x"
          const hidden = active !== platform && "max-lg:hidden"
          if (q.isPending) return <Skeleton key={platform} className={cn("h-96 rounded-[22px]", hidden)} />
          if (!q.data)
            return (
              <Card key={platform} variant="muted" className={cn("p-5 text-[13px] text-ink-muted", hidden)}>
                No pudimos cargar el post de {NETWORK[platform].name}.
              </Card>
            )
          return (
            <DraftCard
              key={q.data.id}
              draft={q.data}
              publish={publish[platform]}
              onEditingChange={(value) => setEditing((prev) => (prev[platform] === value ? prev : { ...prev, [platform]: value }))}
              profile={profile}
              photo={photo}
              avatar={avatar}
              className={hidden || undefined}
            />
          )
        })}
      </div>
    </div>
  )
}

function PortfolioCard({
  achievement,
  profile,
  portfolio,
  sessionId,
}: {
  achievement: Achievement
  profile: AuthorProfile | undefined
  portfolio: PortfolioRecord | null | undefined
  sessionId: string | undefined
}) {
  const isClient = useIsClient()
  const addToPortfolio = useAddToPortfolio(achievement.id, sessionId)
  const item = portfolio?.items.find((i) => i.achievement_id === achievement.id)
  const needsRepublish = portfolio?.status === "published" && portfolio.published_revision !== portfolio.revision
  const publicHref = portfolio?.status === "published" ? (portfolio.public_url ?? (portfolio.slug ? `/p/${portfolio.slug}` : null)) : null
  const hasCv = Boolean(profile?.cv_document) || Boolean(portfolio?.has_cv)

  const [declinedIds, setDeclinedIds] = useState<string[] | null>(null)
  const declined = (declinedIds ?? (isClient ? getDeclinedAchievements() : [])).includes(achievement.id)
  const on = !declined
  const setOn = (next: boolean) => {
    setAchievementDeclined(achievement.id, !next)
    setDeclinedIds(getDeclinedAchievements())
  }

  const [title, setTitle] = useState(() => achievement.suggested_title?.trim() || defaultAchievementTitle(achievement))
  const [month, setMonth] = useState(() => achievement.occurred_on?.slice(0, 7) ?? "")
  const titleTrim = title.trim()
  const titleValid = titleTrim.length >= 3 && titleTrim.length <= 80

  return (
    <Card className="mt-6 gap-4 p-5">
      <div className="flex items-center gap-2.5">
        <span className="flex size-7 items-center justify-center rounded-lg bg-ink text-paper">
          <LayoutTemplate aria-hidden className="size-4" />
        </span>
        <span className="text-sm font-medium text-ink">Tu portfolio</span>
        <span className="ml-auto">
          {item ? (
            <Badge variant="accent">
              <Check aria-hidden /> Sumado
            </Badge>
          ) : (
            <Badge variant="neutral">Tercera salida</Badge>
          )}
        </span>
      </div>

      {item ? (
        <>
          <p className="text-[15px] leading-relaxed text-ink">
            “{item.title}”
            {item.occurred_on && <span className="text-ink-muted"> · {formatOccurredOn(item.occurred_on)}</span>}
          </p>
          <p className="text-[13px] leading-relaxed text-ink-muted">
            {needsRepublish
              ? "Sumado — publicá de nuevo para actualizar tu link."
              : publicHref
                ? "Sumado. Ya está en tu página pública."
                : "Sumado al borrador."}
          </p>
          <div className="flex flex-wrap gap-2">
            <Link href="/app/portfolio" className={buttonStyles({ variant: "outline", size: "sm" })}>
              {needsRepublish ? "Actualizar página" : "Ver portfolio"}
            </Link>
            {publicHref && !needsRepublish && (
              <Link href={publicHref} target="_blank" className={buttonStyles({ variant: "ghost", size: "sm" })}>
                Abrir tu página <ExternalLink aria-hidden />
              </Link>
            )}
          </div>
        </>
      ) : !hasCv ? (
        <>
          <p className="text-[13px] leading-relaxed text-ink">
            Subí tu CV para tener portfolio: queda privado y sólo lo baja quien vos quieras.
          </p>
          {sessionId && <CvUploadField sessionId={sessionId} label="Tu CV" />}
          <p className="text-xs leading-relaxed text-ink-muted">Los posts de LinkedIn y X ya están listos arriba: no necesitan CV.</p>
        </>
      ) : (
        <>
          <label className="flex cursor-pointer items-center gap-3 text-sm font-medium text-ink">
            <Switch checked={on} disabled={addToPortfolio.isPending} onCheckedChange={(next) => setOn(Boolean(next))} />
            Sumar a mi portfolio
          </label>
          {on ? (
            <>
              <div className="grid gap-4 sm:grid-cols-[1fr_180px]">
                <Field invalid={!titleValid}>
                  <FieldLabel>Título</FieldLabel>
                  <Input value={title} onValueChange={(value) => setTitle(value)} maxLength={80} disabled={addToPortfolio.isPending} />
                  {!titleValid && <FieldError>El título necesita entre 3 y 80 caracteres.</FieldError>}
                </Field>
                <Field>
                  <FieldLabel>Cuándo fue</FieldLabel>
                  <Input type="month" value={month} placeholder="AAAA-MM" onValueChange={(value) => setMonth(value)} disabled={addToPortfolio.isPending} />
                  <FieldDescription>Mes y año, opcional.</FieldDescription>
                </Field>
              </div>
              <p className="text-[13px] leading-relaxed text-ink-muted">
                Van los mismos hechos que aprobaste.{" "}
                {portfolio?.status === "published"
                  ? "Tu página pública no cambia hasta que la actualices."
                  : "Nadie lo ve hasta que publiques tu portfolio."}
              </p>
              <div className="flex justify-end">
                <Button
                  variant="dark"
                  size="sm"
                  disabled={!titleValid || addToPortfolio.isPending}
                  onClick={() => void addToPortfolio.mutateAsync({ title: titleTrim, occurred_on: month }).catch(() => null)}
                >
                  {addToPortfolio.isPending ? "Sumando…" : "Sumarlo"}
                </Button>
              </div>
            </>
          ) : (
            <p className="text-[13px] leading-relaxed text-ink-muted">Este logro no va a tu portfolio.</p>
          )}
        </>
      )}
    </Card>
  )
}

export function PublishAchievement() {
  const { id } = useParams<{ id: string }>()
  const { sessionId, profile, isLoading } = useAppSession()
  const achievement = useAchievement(id, sessionId)
  const drafts = useDraftIds(id, sessionId)
  const generate = useApproveAndDraft(id, sessionId)
  const portfolio = useStoredPortfolio(sessionId)
  const photo = usePhotoUrl(achievement.data?.photo_id)
  useSocialReturn()

  return (
    <AppPage>
      <CreateSteps current={3} />
      <PageTitle title="Tus posts, listos" lead="Un audio, tres salidas: editá lo que quieras, publicalo con tu cuenta y sumalo a tu portfolio." />

      {isLoading || achievement.isPending ? (
        <div className="mt-8">
          <PageSkeleton />
        </div>
      ) : !achievement.data ? (
        <Card variant="muted" className="mt-8 items-start gap-3 p-5">
          <p className="text-sm text-ink">No encontramos este logro.</p>
          <Link href="/app/crear" className={buttonStyles({ variant: "dark", size: "sm" })}>
            Contar un logro
          </Link>
        </Card>
      ) : drafts.isPending ? (
        <div className="mt-8">
          <PageSkeleton />
        </div>
      ) : drafts.ids ? (
        <Drafts ids={drafts.ids} profile={profile} photo={photo} />
      ) : achievement.data.status !== "approved" ? (
        <Card variant="muted" className="mt-8 items-start gap-3 p-5">
          <p className="text-sm text-ink">Primero revisá y aprobá los hechos.</p>
          <Link href={`/app/crear/${id}/revisar`} className={buttonStyles({ variant: "dark", size: "sm" })}>
            Revisar logro
          </Link>
        </Card>
      ) : (
        <Card variant="muted" className="mt-8 items-start gap-3 p-5">
          <p className="text-sm text-ink">Este logro está aprobado pero todavía no tiene posts en este navegador.</p>
          <Button variant="dark" size="sm" disabled={generate.isPending} onClick={() => void generate.mutateAsync().catch(() => null)}>
            {generate.isPending ? "Armando…" : "Armar posts"}
          </Button>
        </Card>
      )}

      {achievement.data?.status === "approved" && drafts.ids && !portfolio.isPending && (
        <PortfolioCard achievement={achievement.data} profile={profile} portfolio={portfolio.data} sessionId={sessionId} />
      )}

      <div className="mt-8 flex flex-wrap items-center gap-2 border-t border-hairline pt-5 pb-2 lg:mt-auto lg:py-6">
        <Link href={`/app/crear/${id}/revisar`} className={buttonStyles({ variant: "ghost" })}>
          <ChevronLeft aria-hidden /> Volver a revisar
        </Link>
        <span className="ml-auto hidden text-xs text-ink-muted xl:inline">Editar un post no cambia el otro.</span>
        <Link href="/app/crear" className={buttonStyles({ variant: "outline" })}>
          <Mic aria-hidden /> Contar otro logro
        </Link>
      </div>
    </AppPage>
  )
}
