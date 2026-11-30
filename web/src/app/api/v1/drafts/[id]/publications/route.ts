import { listPublications, publishDraft } from "@/lib/api/mock-publications"

type Params = { params: Promise<{ id: string }> }

export async function GET(request: Request, { params }: Params) {
  return listPublications(request, (await params).id)
}

export async function POST(request: Request, { params }: Params) {
  return publishDraft(request, (await params).id)
}
