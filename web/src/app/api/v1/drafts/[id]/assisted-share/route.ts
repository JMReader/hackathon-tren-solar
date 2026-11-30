import { getAssistedShare } from "@/lib/api/mock-publications"

type Params = { params: Promise<{ id: string }> }

export async function GET(request: Request, { params }: Params) {
  return getAssistedShare(request, (await params).id)
}
