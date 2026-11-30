import type { Metadata } from "next"
import { Offers, OffersComingSoon } from "@/components/app/offers"
import { ENABLE_OFFERS } from "@/lib/features"

export const metadata: Metadata = { title: "Ofertas" }

export default function OffersPage() {
  return ENABLE_OFFERS ? <Offers /> : <OffersComingSoon />
}
