import type { Metadata } from "next"
import { AppShell } from "@/components/app/shell"
import { RequireAuth } from "@/components/auth/require-auth"

export const metadata: Metadata = {
  title: "Tu espacio",
}

export default function AppLayout({ children }: LayoutProps<"/app">) {
  return (
    <RequireAuth>
      <AppShell>{children}</AppShell>
    </RequireAuth>
  )
}
