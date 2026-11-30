"use client"

import {
  createClient,
  type Session,
  type SupabaseClient,
} from "@supabase/supabase-js"

const SUPABASE_URL = process.env.NEXT_PUBLIC_SUPABASE_URL
const SUPABASE_ANON_KEY = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY

/**
 * "supabase" sólo cuando están las env vars públicas y no se forzó
 * `NEXT_PUBLIC_AUTH_MODE=dev`. "dev" = sesiones anónimas locales (mocks/demo).
 */
export const AUTH_MODE: "supabase" | "dev" =
  process.env.NEXT_PUBLIC_AUTH_MODE === "dev" ||
  !SUPABASE_URL ||
  !SUPABASE_ANON_KEY
    ? "dev"
    : "supabase"

export const SUPABASE_ENV_MISSING = !SUPABASE_URL || !SUPABASE_ANON_KEY

export function isSupabaseAuth(): boolean {
  return AUTH_MODE === "supabase"
}

let client: SupabaseClient | null = null

export function getSupabase(): SupabaseClient | null {
  if (!isSupabaseAuth() || typeof window === "undefined") return null
  client ??= createClient(SUPABASE_URL!, SUPABASE_ANON_KEY!)
  return client
}

export async function getSession(): Promise<Session | null> {
  const supabase = getSupabase()
  if (!supabase) return null
  const { data } = await supabase.auth.getSession()
  return data.session
}

export async function getAccessToken(): Promise<string | null> {
  const session = await getSession()
  return session?.access_token ?? null
}

export async function signOut(): Promise<void> {
  await getSupabase()?.auth.signOut()
}
