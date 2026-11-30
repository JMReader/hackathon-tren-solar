import { ApiRequestError, apiFetch } from "@/lib/api/client"

export type PortfolioItem = {
  achievement_id: string
  title: string
  occurred_on: string | null
  show_photo: boolean
}

export type PortfolioRecord = {
  id: string
  status: "draft" | "published" | "revoked"
  revision: number
  display_name: string
  headline: string | null
  items: PortfolioItem[]
  template_id: string
  palette_id: string
  cv_downloadable: boolean
  has_cv: boolean
  slug: string | null
  public_url: string | null
  published_revision: number | null
  published_at: string | null
}

export type CreatePortfolioBody = {
  display_name: string
  headline?: string | null
  items: PortfolioItem[]
  template_id: string
  palette_id: string
  cv_downloadable?: boolean
}

export type UpdatePortfolioBody = {
  revision: number
  display_name?: string
  headline?: string | null
  items?: PortfolioItem[]
  template_id?: string
  palette_id?: string
  cv_downloadable?: boolean
}

export function fetchPortfolio(id: string) {
  return apiFetch<PortfolioRecord>(`/portfolios/${id}`)
}

/** Portfolio de la sesión, o null si todavía no tiene. */
export async function fetchCurrentPortfolio(): Promise<PortfolioRecord | null> {
  try {
    return await apiFetch<PortfolioRecord>("/portfolios/current")
  } catch (error) {
    if (error instanceof ApiRequestError && error.status === 404) return null
    throw error
  }
}

export function addCurrentPortfolioItem(achievementId: string) {
  return apiFetch<PortfolioRecord>("/portfolios/current/items", { method: "POST", json: { achievement_id: achievementId } })
}

export function createPortfolio(body: CreatePortfolioBody) {
  return apiFetch<PortfolioRecord>("/portfolios", { method: "POST", json: body })
}

export function updatePortfolio(id: string, body: UpdatePortfolioBody) {
  return apiFetch<PortfolioRecord>(`/portfolios/${id}`, { method: "PATCH", json: body })
}

export function publishPortfolio(id: string, revision: number) {
  return apiFetch<PortfolioRecord>(`/portfolios/${id}/publish`, {
    method: "POST",
    json: { revision, confirm_public: true },
  })
}

// --- CV en formato ATS (issue #40) ---

export type CvAtsStatus = "no_cv" | "unreadable" | "ready"

export type CvAtsSection = { title: string; paragraphs: string[] }

export type CvAtsDocument = {
  name: string
  headline: string | null
  sections: CvAtsSection[]
}

export type CvAtsPreview = {
  status: CvAtsStatus
  approved: boolean
  approved_at: string | null
  stale: boolean
  message: string | null
  cv: CvAtsDocument | null
  pdf_url: string | null
}

/** Vista previa del CV ATS de la sesión, o null si todavía no hay portfolio. */
export async function fetchCvAtsPreview(): Promise<CvAtsPreview | null> {
  try {
    return await apiFetch<CvAtsPreview>("/portfolios/current/cv-ats")
  } catch (error) {
    if (error instanceof ApiRequestError && error.status === 404) return null
    throw error
  }
}

/** Congela el CV ATS actual como aprobado y habilita su descarga pública. */
export function approveCvAts() {
  return apiFetch<CvAtsPreview>("/portfolios/current/cv-ats/approve", { method: "POST" })
}