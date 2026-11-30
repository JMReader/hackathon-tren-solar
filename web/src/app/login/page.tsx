import type { Metadata } from "next"
import Link from "next/link"
import { LoginForm } from "@/components/login/login-form"

// Mismo criterio que AUTH_MODE en lib/auth/supabase.ts; acá corre en el server.
const DEV_LOGIN =
  process.env.NEXT_PUBLIC_AUTH_MODE === "dev" ||
  !process.env.NEXT_PUBLIC_SUPABASE_URL ||
  !process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY

export const metadata: Metadata = { title: "Ingresar" }

export default function LoginPage() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-6 bg-cream px-5 py-12">
      <Link href="/" className="font-display text-3xl tracking-display text-ink">
        chambeAR
      </Link>
      <LoginForm />
      <p className="flex flex-wrap justify-center gap-x-4 gap-y-2 text-sm text-ink-muted">
        <Link href="/" className="hover:text-ink hover:underline">
          Volver al inicio
        </Link>
        {DEV_LOGIN && (
          <>
            <span aria-hidden>·</span>
            <Link href="/onboarding" className="hover:text-ink hover:underline">
              Probar sin cuenta
            </Link>
          </>
        )}
      </p>
    </main>
  )
}
