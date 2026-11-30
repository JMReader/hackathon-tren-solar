"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Check, FileDown, FileWarning } from "lucide-react"
import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { toast } from "@/components/ui/toast"
import { apiFetchBlob } from "@/lib/api/client"
import { useSessionId } from "@/lib/api/hooks"
import { cn } from "@/lib/utils"
import { approveCvAts, fetchCvAtsPreview, type CvAtsDocument, type CvAtsPreview } from "../portfolio-api"

type Tone = "dark" | "light"

function statusLine(preview: CvAtsPreview): string {
  if (!preview.approved)
    return "Así lo va a leer un sistema de selección (ATS). Revisalo y, si está bien, aprobálo para ofrecerlo en tu página."
  if (preview.stale)
    return "Cambiaron datos desde que lo aprobaste: tu página sigue ofreciendo la versión aprobada. Volvé a aprobar para actualizarla."
  return "Aprobado. En tu página aparece como «Descargar CV (ATS)»."
}

function DocumentPreview({ cv, dark }: { cv: CvAtsDocument; dark: boolean }) {
  return (
    <div
      className={cn(
        "flex max-h-72 flex-col gap-4 overflow-y-auto rounded-xl px-4 py-4 [scrollbar-width:thin]",
        dark ? "bg-night text-inverse" : "border border-hairline bg-paper text-ink",
      )}
    >
      <div>
        <p className="font-display text-lg leading-tight tracking-display">{cv.name}</p>
        {cv.headline && <p className={cn("mt-0.5 text-[13px]", dark ? "text-on-dark-muted" : "text-ink-muted")}>{cv.headline}</p>}
      </div>
      {cv.sections.map((section, i) => (
        <div key={`${section.title}-${i}`}>
          <p className="border-b border-current/20 pb-1 text-[13px] font-semibold">{section.title}</p>
          {section.paragraphs.map((paragraph, j) => (
            <p key={j} className={cn("mt-1 text-[13px] leading-snug", dark ? "text-on-dark" : "text-ink-muted")}>
              {paragraph}
            </p>
          ))}
        </div>
      ))}
    </div>
  )
}

/** Bloque "CV en formato ATS": vista previa del contenido + aprobación para descarga pública. */
export function CvAtsPanel({ tone = "light" }: { tone?: Tone }) {
  const dark = tone === "dark"
  const sessionId = useSessionId().data
  const queryClient = useQueryClient()
  const [downloading, setDownloading] = useState(false)

  const preview = useQuery({
    queryKey: ["cv-ats", sessionId],
    enabled: Boolean(sessionId),
    queryFn: fetchCvAtsPreview,
  })

  const approve = useMutation({
    mutationFn: approveCvAts,
    onSuccess: (data) => {
      queryClient.setQueryData(["cv-ats", sessionId], data)
      // Aprobar también activa cv_downloadable: el editor se entera recargando el portfolio.
      void queryClient.invalidateQueries({ queryKey: ["portfolio-draft"] })
      toast.success("CV ATS aprobado", {
        description: "Se ofrece como descarga en tu página publicada.",
      })
    },
    onError: () =>
      toast.error("No se pudo aprobar el CV", {
        description: "Revisá la vista previa e intentá de nuevo.",
      }),
  })

  async function downloadDraft() {
    setDownloading(true)
    try {
      const blob = await apiFetchBlob("/portfolios/current/cv-ats/pdf")
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement("a")
      anchor.href = url
      anchor.download = "cv-ats-borrador.pdf"
      anchor.click()
      setTimeout(() => URL.revokeObjectURL(url), 10_000)
    } catch {
      toast.error("No se pudo descargar el borrador")
    } finally {
      setDownloading(false)
    }
  }

  const muted = dark ? "text-on-dark-muted" : "text-ink-muted"
  const data = preview.data

  return (
    <div className="flex flex-col gap-3">
      {preview.isPending && (
        <p className={cn("flex items-center gap-2 text-sm", muted)}>
          <Spinner className="size-4" /> Armando tu CV en formato ATS…
        </p>
      )}

      {preview.isError && (
        <p className={cn("text-sm", muted)}>No pudimos cargar la vista previa del CV ATS. Recargá la página.</p>
      )}

      {data?.status === "no_cv" && (
        <p className={cn("text-sm leading-relaxed", muted)}>Subí tu CV para generar la versión ATS.</p>
      )}

      {data?.status === "unreadable" && (
        <div className={cn("flex items-start gap-3 rounded-xl px-4 py-3 text-sm leading-relaxed", dark ? "bg-slate text-on-dark" : "bg-danger-soft text-ink")}>
          <FileWarning aria-hidden className="mt-0.5 size-4 shrink-0 text-danger" />
          <div>
            <p>{data.message ?? "No pudimos leer el texto de tu CV."}</p>
            {data.approved && <p className={cn("mt-1 text-[13px]", muted)}>Tu página sigue ofreciendo la versión que aprobaste antes.</p>}
          </div>
        </div>
      )}

      {data?.status === "ready" && data.cv && (
        <>
          <DocumentPreview cv={data.cv} dark={dark} />
          <p className={cn("text-[13px] leading-relaxed", muted)}>{statusLine(data)}</p>
          <div className="flex flex-wrap items-center gap-2">
            {(!data.approved || data.stale) && (
              <Button size="lg" disabled={approve.isPending} onClick={() => approve.mutate()}>
                <Check aria-hidden />
                {approve.isPending ? "Aprobando…" : data.stale ? "Aprobar la versión actual" : "Aprobar para descarga pública"}
              </Button>
            )}
            {data.approved && !data.stale && (
              <span className={cn("inline-flex h-11 items-center gap-2 rounded-full px-4 text-sm font-medium", dark ? "bg-slate text-inverse" : "bg-sunken text-ink")}>
                <Check aria-hidden className="size-4" /> Aprobado
              </span>
            )}
            <Button variant={dark ? "dark" : "secondary"} disabled={downloading} onClick={() => void downloadDraft()}>
              <FileDown aria-hidden />
              {downloading ? "Descargando…" : "Borrador en PDF"}
            </Button>
          </div>
          <p className={cn("text-[13px]", muted)}>Tu PDF original sigue privado; sólo se ofrece esta versión.</p>
        </>
      )}
    </div>
  )
}
