import { Onboarding } from "@/components/onboarding/onboarding"
import { RequireAuth } from "@/components/auth/require-auth"

export default function OnboardingPage() {
  return (
    <RequireAuth>
      <Onboarding />
    </RequireAuth>
  )
}
