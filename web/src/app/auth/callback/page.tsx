"use client"

import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { Suspense, useEffect, useState } from "react"
import { buttonStyles } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Spinner } from "@/components/ui/spinner"
import { apiFetch } from "@/lib/api/client"
import type { AuthorProfile } from "@/lib/api/types"
import { getSupabase } from "@/lib/auth/supabase"

function CallbackHandler() {
  const router = useRouter()
  const params = useSearchParams()
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const supabase = getSupabase()
    if (!supabase) {
      router.replace("/login")
      return
    }
    const code = params.get("code")
    const oauthError =
      params.get("error_description") ?? params.get("error") ?? null

    async function run(sb: NonNullable<ReturnType<typeof getSupabase>>) {
      if (oauthError) {
        setError(oauthError)
        return
      }
      if (code) {
        const { error: exchangeError } =
          await sb.auth.exchangeCodeForSession(code)
        if (exchangeError) {
          setError("No pudimos completar el ingreso. Probá de nuevo.")
          return
        }
      } else {
        // Flujo por hash (#access_token): detectSessionInUrl ya lo procesó.
        const { data } = await sb.auth.getSession()
        if (!data.session) {
          setError("No encontramos una sesión para confirmar.")
          return
        }
      }
      let next = "/onboarding"
      try {
        const profile = await apiFetch<AuthorProfile>("/session/profile")
        if (profile.onboarding_status === "complete") next = "/app"
      } catch {
        // El backend provisiona el perfil en el primer request; si falla, /onboarding reintenta.
      }
      router.replace(next)
    }
    void run(supabase)
  }, [params, router])

  return (
    <main className="flex min-h-dvh items-center justify-center bg-night px-5 py-12">
      {error ? (
        <Card className="w-full max-w-md">
          <CardHeader>
            <CardTitle className="font-display text-2xl tracking-display">
              No pudimos iniciar sesión
            </CardTitle>
            <CardDescription>{error}</CardDescription>
          </CardHeader>
          <CardContent>
            <Link href="/login" className={buttonStyles() + " w-full"}>
              Volver a intentar
            </Link>
          </CardContent>
        </Card>
      ) : (
        <div className="flex flex-col items-center gap-4">
          <Spinner className="size-8 text-inverse" />
          <p className="text-sm text-on-dark-muted">Entrando a tu espacio…</p>
        </div>
      )}
    </main>
  )
}

export default function AuthCallbackPage() {
  return (
    <Suspense>
      <CallbackHandler />
    </Suspense>
  )
}
