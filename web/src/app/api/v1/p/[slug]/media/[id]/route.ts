import { publicMediaId } from "@/lib/api/mock-portfolios"
import { apiError, blobFor } from "@/lib/api/mock-store"

type Params = { params: Promise<{ slug: string; id: string }> }

export async function GET(_request: Request, { params }: Params) {
  const { slug, id } = await params
  if (!publicMediaId(slug, id)) return apiError(404, "not_found", "No existe ese archivo")
  const blob = blobFor(id)
  if (!blob) return apiError(404, "not_found", "No existe ese archivo")
  return new Response(blob, { headers: { "Content-Type": blob.type || "application/octet-stream" } })
}
