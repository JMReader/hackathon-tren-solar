import { publicCvId } from "@/lib/api/mock-portfolios"
import { apiError, blobFor } from "@/lib/api/mock-store"

type Params = { params: Promise<{ slug: string }> }

export async function GET(_request: Request, { params }: Params) {
  const { slug } = await params
  const cvId = publicCvId(slug)
  const blob = cvId ? blobFor(cvId) : null
  if (!cvId || !blob) return apiError(404, "not_found", "No existe ese CV")
  return new Response(blob, {
    headers: {
      "Content-Type": "application/pdf",
      "Content-Disposition": `attachment; filename="${slug}-cv.pdf"`,
    },
  })
}
