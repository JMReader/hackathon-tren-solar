"use client"

import { useRouter } from "next/navigation"
import { useState, type FormEvent } from "react"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Field, FieldControl, FieldError, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Separator } from "@/components/ui/separator"
import { ApiRequestError, apiFetch, setAccountName, setSessionId } from "@/lib/api/client"
import {
  SUPABASE_ENV_MISSING,
  getSupabase,
  isSupabaseAuth,
} from "@/lib/auth/supabase"

function GoogleLogo() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden className="size-5">
      <path
        fill="#4285F4"
        d="M23.5 12.27c0-.85-.08-1.66-.22-2.45H12v4.64h6.45a5.52 5.52 0 0 1-2.4 3.62v3h3.88c2.27-2.09 3.57-5.17 3.57-8.81Z"
      />
      <path
        fill="#34A853"
        d="M12 24c3.24 0 5.96-1.07 7.94-2.91l-3.88-3c-1.07.72-2.45 1.15-4.06 1.15-3.12 0-5.77-2.11-6.71-4.95H1.28v3.1A12 12 0 0 0 12 24Z"
      />
      <path
        fill="#FBBC05"
        d="M5.29 14.29a7.2 7.2 0 0 1 0-4.58v-3.1H1.28a12 12 0 0 0 0 10.78l4.01-3.1Z"
      />
      <path
        fill="#EA4335"
        d="M12 4.77c1.76 0 3.34.61 4.59 1.8l3.44-3.44A11.98 11.98 0 0 0 12 0 12 12 0 0 0 1.28 6.61l4.01 3.1C6.23 6.88 8.88 4.77 12 4.77Z"
      />
    </svg>
  )
}

function callbackUrl() {
  return `${window.location.origin}/auth/callback`
}

export function LoginForm() {
  if (!isSupabaseAuth()) return <DevLogin />
  return <SupabaseLogin />
}

function SupabaseLogin() {
  const [email, setEmail] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState<"google" | "email" | null>(null)
  const [sentTo, setSentTo] = useState<string | null>(null)

  async function onGoogle() {
    const supabase = getSupabase()
    if (!supabase) return
    setError(null)
    setLoading("google")
    const { error: oauthError } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: callbackUrl() },
    })
    if (oauthError) {
      setError("No pudimos abrir el ingreso con Google. Probá de nuevo.")
      setLoading(null)
    }
    // Si salió bien, el browser ya va para Google: dejamos el spinner.
  }

  async function onMagicLink(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const supabase = getSupabase()
    if (!supabase) return
    setError(null)
    setLoading("email")
    const { error: otpError } = await supabase.auth.signInWithOtp({
      email: email.trim(),
      options: { emailRedirectTo: callbackUrl() },
    })
    setLoading(null)
    if (otpError) {
      setError("No pudimos enviar el link. Revisá el correo e intentá de nuevo.")
      return
    }
    setSentTo(email.trim())
  }

  if (sentTo) {
    return (
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle className="font-display text-2xl tracking-display">
            Revisá tu correo
          </CardTitle>
          <CardDescription>
            Te mandamos un link de ingreso a{" "}
            <strong className="font-medium text-ink">{sentTo}</strong>. Abrilo en
            este teléfono y entrás directo.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Button
            variant="ghost"
            className="w-full"
            onClick={() => {
              setSentTo(null)
              setEmail("")
            }}
          >
            Usar otro correo
          </Button>
        </CardContent>
      </Card>
    )
  }

  return (
    <Card className="w-full max-w-md">
      <CardHeader>
        <CardTitle className="font-display text-3xl tracking-display">
          Entrá a chambeAR
        </CardTitle>
        <CardDescription>
          Tu cuenta guarda tus logros y borradores. Un clic y arrancás.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <Button
          size="lg"
          className="h-14 w-full gap-3 text-base"
          onClick={() => void onGoogle()}
          disabled={loading !== null}
        >
          <GoogleLogo />
          {loading === "google" ? "Abriendo Google…" : "Continuar con Google"}
        </Button>

        <div className="flex items-center gap-3">
          <Separator className="flex-1" />
          <span className="text-xs text-ink-faint">o con tu correo</span>
          <Separator className="flex-1" />
        </div>

        <form className="flex flex-col gap-4" onSubmit={onMagicLink} noValidate>
          <Field invalid={Boolean(error)}>
            <FieldLabel htmlFor="login-email">Correo</FieldLabel>
            <FieldControl
              render={
                <Input
                  id="login-email"
                  name="email"
                  type="email"
                  inputMode="email"
                  autoComplete="email"
                  placeholder="vos@correo.com"
                  value={email}
                  required
                  disabled={loading !== null}
                  onChange={(e) => {
                    setEmail(e.target.value)
                    if (error) setError(null)
                  }}
                />
              }
            />
            {error ? <FieldError role="alert">{error}</FieldError> : null}
          </Field>
          <Button
            type="submit"
            variant="secondary"
            className="w-full"
            disabled={loading !== null || email.trim().length < 3}
          >
            {loading === "email" ? "Enviando…" : "Enviarme un link de ingreso"}
          </Button>
        </form>
        <p className="text-center text-xs leading-relaxed text-ink-faint">
          Sin contraseñas: te llega un link y entrás.
        </p>
      </CardContent>
    </Card>
  )
}

const INVALID_MSG = "Correo o contraseña incorrectos"

function DevLogin() {
  const router = useRouter()
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [loading, setLoading] = useState<"demo" | "anon" | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    setLoading("demo")
    try {
      const result = await apiFetch<{ session_id: string; display_name: string }>("/auth/login", {
        method: "POST",
        json: { email, password },
      })
      setSessionId(result.session_id)
      setAccountName(result.display_name)
      router.push("/app")
    } catch (err) {
      setError(err instanceof ApiRequestError && err.status === 401 ? INVALID_MSG : "No pudimos iniciar sesión. Probá de nuevo.")
      setLoading(null)
    }
  }

  async function onContinue() {
    setError(null)
    setLoading("anon")
    try {
      const created = await apiFetch<{ session_id: string }>("/session", {
        method: "POST",
      })
      setSessionId(created.session_id)
      router.push("/onboarding")
    } catch {
      setError("No pudimos crear la sesión local. ¿Está corriendo el backend?")
      setLoading(null)
    }
  }

  return (
    <Card className="w-full max-w-md">
      <CardHeader>
        <CardTitle className="font-display text-3xl tracking-display">
          Entrá a chambeAR
        </CardTitle>
        <CardDescription>
          {SUPABASE_ENV_MISSING
            ? "El ingreso con Google no está configurado en este entorno. Podés entrar con una cuenta de demo o sin cuenta."
            : "Este entorno corre en modo desarrollo: cuentas de demo o sesión anónima."}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <form className="flex flex-col gap-5" onSubmit={onSubmit} noValidate>
          <Field invalid={Boolean(error)}>
            <FieldLabel htmlFor="login-email">Correo</FieldLabel>
            <FieldControl
              render={
                <Input
                  id="login-email"
                  name="email"
                  type="email"
                  autoComplete="username"
                  value={email}
                  required
                  disabled={loading !== null}
                  onChange={(e) => {
                    setEmail(e.target.value)
                    if (error) setError(null)
                  }}
                />
              }
            />
          </Field>
          <Field invalid={Boolean(error)}>
            <FieldLabel htmlFor="login-password">Contraseña</FieldLabel>
            <FieldControl
              render={
                <Input
                  id="login-password"
                  name="password"
                  type="password"
                  autoComplete="current-password"
                  value={password}
                  required
                  disabled={loading !== null}
                  onChange={(e) => {
                    setPassword(e.target.value)
                    if (error) setError(null)
                  }}
                />
              }
            />
            {error ? (
              <FieldError role="alert">{error}</FieldError>
            ) : null}
          </Field>
          <Button type="submit" className="w-full" size="lg" disabled={loading !== null}>
            {loading === "demo" ? "Ingresando…" : "Ingresar con cuenta de demo"}
          </Button>
        </form>
        <div className="flex items-center gap-3">
          <Separator className="flex-1" />
          <span className="text-xs text-ink-faint">o</span>
          <Separator className="flex-1" />
        </div>
        <Button
          variant="secondary"
          size="lg"
          className="w-full"
          onClick={() => void onContinue()}
          disabled={loading !== null}
        >
          {loading === "anon" ? "Entrando…" : "Continuar sin cuenta"}
        </Button>
      </CardContent>
    </Card>
  )
}
