"use client"

import { Download, ImagePlus, X } from "lucide-react"
import { useCallback, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { apiBlob } from "@/lib/api/client"
import { fileToPreviewDataUrl } from "@/lib/photo-preview"
import { Button, buttonStyles } from "@/components/ui/button"

const MB = 1024 * 1024

async function prepare(file: File) {
  if (!file.size) throw Error("Hay un archivo vacío.")
  if (file.type === "video/mp4") {
    if (file.size > 25 * MB) throw Error("El video supera los 25 MB.")
    return file
  }
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type))
    throw Error("Elegí imágenes JPG, PNG, WebP o un video MP4.")
  if (file.size > 10 * MB) throw Error("Cada imagen puede pesar hasta 10 MB.")
  if (file.size <= 4 * MB && file.type !== "image/webp") {
    const bitmap = await createImageBitmap(file)
    bitmap.close()
    return file
  }
  const url = await fileToPreviewDataUrl(file, 2048)
  const blob = await (await fetch(url)).blob()
  if (blob.size > 4 * MB) throw Error("No pudimos reducir la imagen. Probá con otra más chica.")
  return new File([blob], file.name.replace(/\.[^.]+$/, "") + ".jpg", { type: "image/jpeg" })
}

function Preview({ file, index, download }: { file: Blob; index: number; download?: boolean }) {
  const attach = useCallback((node: HTMLImageElement | HTMLVideoElement | HTMLAnchorElement | null) => {
    if (!node) return
    const src = URL.createObjectURL(file)
    if (node instanceof HTMLAnchorElement) node.href = src
    else node.src = src
    return () => URL.revokeObjectURL(src)
  }, [file])
  const video = file.type.startsWith("video/")
  const ext = video ? "mp4" : file.type.split("/")[1] || "jpg"
  const label = video ? "Video" : `Foto ${index + 1}`
  return (
    <div className="min-w-0 space-y-2">
      {video ? (
        <video controls playsInline preload="metadata" ref={attach} aria-label={label} className="max-h-72 w-full rounded-2xl bg-night" />
      ) : (
        // eslint-disable-next-line @next/next/no-img-element -- private blob
        <img ref={attach} alt={label} className="max-h-64 w-full rounded-2xl bg-fill-soft object-contain" />
      )}
      {download && (
        <a ref={attach} download={`chambear-${index + 1}.${ext}`} className={buttonStyles({ variant: "outline", size: "sm" })}>
          <Download aria-hidden /> {label}
        </a>
      )}
    </div>
  )
}

function StoredMedia({ id, index, download }: { id: string; index: number; download: boolean }) {
  const media = useQuery({ queryKey: ["post-media", id], queryFn: () => apiBlob(`/media/${id}`), staleTime: Infinity, retry: 1 })
  if (media.isError) return <Button variant="outline" onClick={() => void media.refetch()}>Recargar adjunto {index + 1}</Button>
  if (!media.data) return <span role="status">Cargando adjunto…</span>
  return <Preview file={media.data} index={index} download={download} />
}

export function PostMedia({ post, download = false }: { post: { media_ids?: string[]; photo_id: string | null }; download?: boolean }) {
  const ids = post.media_ids?.length ? post.media_ids : post.photo_id ? [post.photo_id] : []
  if (!ids.length) return null
  return (
    <div className={ids.length > 1 ? "grid grid-cols-2 gap-3" : "min-w-0"}>
      {ids.map((id, index) => <StoredMedia key={id} id={id} index={index} download={download} />)}
    </div>
  )
}

export function MediaPicker({ files, onChange, busy, setBusy }: {
  files: File[]
  onChange: (files: File[]) => void
  busy: boolean
  setBusy: (busy: boolean) => void
}) {
  const [error, setError] = useState("")
  const video = files[0]?.type === "video/mp4"
  async function add(batch: File[]) {
    if (busy || !batch.length) return
    setError("")
    if (files.length + batch.length > 4) return setError("Podés elegir hasta cuatro fotos.")
    if (files.length + batch.length > 1 && (video || batch.some(f => f.type.startsWith("video/"))))
      return setError("El video va solo. Quitá las fotos para subir un MP4.")
    setBusy(true)
    try {
      const next = [...files]
      for (const file of batch) next.push(await prepare(file))
      onChange(next)
    } catch (e) {
      setError(e instanceof Error && !(e instanceof DOMException) ? e.message : "No pudimos leer el archivo.")
    } finally {
      setBusy(false)
    }
  }
  return (
    <fieldset disabled={busy} className="min-w-0 space-y-3">
      <legend className="mb-2 text-sm font-medium">Fotos o video · opcional</legend>
      <p className="text-xs leading-relaxed text-ink-muted">Hasta 4 fotos JPG, PNG o WebP de 10 MB cada una o un video MP4 de hasta 25 MB. Se usan en ambas redes.</p>
      {files.length > 0 && (
        <div className={files.length > 1 ? "grid grid-cols-2 gap-3" : ""}>
          {files.map((file, index) => (
            <div key={index} className="min-w-0">
              <Preview index={index} file={file} />
              <Button size="sm" variant="ghost" aria-label={`Quitar ${file.name}`} onClick={() => {
                setError("")
                onChange(files.filter((_, i) => i !== index))
              }}><X aria-hidden /> Quitar</Button>
            </div>
          ))}
        </div>
      )}
      {!video && files.length < 4 && (
        <label onDragOver={e => e.preventDefault()} onDrop={e => {
          e.preventDefault()
          void add(Array.from(e.dataTransfer.files))
        }} className="flex cursor-pointer flex-col items-center gap-2 rounded-2xl border border-dashed border-ink-muted bg-white px-4 py-6 text-sm font-medium focus-within:ring-2 focus-within:ring-accent-strong">
          <ImagePlus aria-hidden />
          {busy ? "Preparando…" : files.length ? "Agregar fotos" : "Elegir fotos o video"}
          <input type="file" multiple accept={`image/jpeg,image/png,image/webp${files.length ? "" : ",video/mp4"}`} className="sr-only" onChange={e => {
            void add(Array.from(e.target.files ?? []))
            e.target.value = ""
          }} />
        </label>
      )}
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
    </fieldset>
  )
}
