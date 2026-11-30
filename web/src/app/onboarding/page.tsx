import type { Metadata } from "next"
import { Onboarding } from "@/components/onboarding/onboarding"
import { RequireAuth } from "@/components/auth/require-auth"

export const metadata: Metadata = { title: "Tu perfil" }

export default function OnboardingPage() {
  return (
    <RequireAuth>
      <Onboarding />
    </RequireAuth>
  )
}
