"use client"

import { useQueryClient } from "@tanstack/react-query"
import { useRouter } from "next/navigation"
import { useEffect, useState, type ReactNode } from "react"
import { Spinner } from "@/components/ui/spinner"
import { signOut as forgetLocal } from "@/lib/api/client"
import { getSupabase, isSupabaseAuth } from "@/lib/auth/supabase"

/**
 * Guarda de rutas privadas (/app, /onboarding): con Supabase Auth exige sesión
 * y redirige a /login si no hay. En modo dev pasa directo (sesión anónima).
 * La sesión vive en localStorage, así que la comprobación es client-side.
 */
export function RequireAuth({ children }: { children: ReactNode }) {
  const router = useRouter()
  const queryClient = useQueryClient()
  const [ready, setReady] = useState(() => !isSupabaseAuth())

  useEffect(() => {
    const supabase = getSupabase()
    if (!supabase) return
    let active = true
    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((_event, session) => {
      if (!active) return
      if (session) {
        setReady(true)
        return
      }
      // Otra cuenta en la misma pestaña no debe ver los datos cacheados de la anterior.
      forgetLocal()
      queryClient.clear()
      router.replace("/login")
    })
    return () => {
      active = false
      subscription.unsubscribe()
    }
  }, [router, queryClient])

  if (!ready) {
    return (
      <main className="flex min-h-dvh flex-1 flex-col items-center justify-center gap-4 bg-night px-6">
        <Spinner className="size-8 text-inverse" />
        <p className="text-sm text-on-dark-muted">Cargando tu espacio…</p>
      </main>
    )
  }
  return children
}
