"use client";
import { useEffect, useState } from "react";
import { Input } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api/client";
type Consent = {
  active: boolean;
  share_portfolio?: boolean;
  share_linkedin?: boolean;
  share_x?: boolean;
  publications_last_7_days?: number | null;
  linkedin_url?: string | null;
  x_url?: string | null;
};

export function DiscoveryConsent() {
  const [available, setAvailable] = useState(true);
  const [saved, setSaved] = useState(false);
  const [active, setActive] = useState(false);
  const [portfolio, setPortfolio] = useState(true);
  const [linkedin, setLinkedin] = useState(false);
  const [x, setX] = useState(false);
  const [activity, setActivity] = useState(false);
  const [count, setCount] = useState("");
  const [linkedinUrl, setLinkedinUrl] = useState("");
  const [xUrl, setXUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  useEffect(() => {
    let alive = true;
    apiFetch<Consent>("/discovery/consent")
      .then((c) => {
        if (!alive) return;
        setSaved(c.active);
        setCount(String(c.publications_last_7_days ?? ""));
        setActive(c.active);
        setPortfolio(c.share_portfolio ?? false);
        setLinkedin(c.share_linkedin ?? false);
        setX(c.share_x ?? false);
        setActivity(c.publications_last_7_days != null);
        setLinkedinUrl(c.linkedin_url ?? "");
        setXUrl(c.x_url ?? "");
      })
      .catch(() => {
        if (alive) setAvailable(false);
      });
    return () => {
      alive = false;
    };
  }, []);
  if (!available) return null;
  async function save() {
    if (!active) return revoke();
    setBusy(true);
    setMessage("");
    try {
      await apiFetch<Consent>("/discovery/consent", {
        method: "POST",
        json: {
          active: true,
          shared_fields: [
            "display_name",
            "role",
            "skills",
            "evidence",
            ...(portfolio ? ["portfolio"] : []),
            ...(activity ? ["publications_7d"] : []),
          ],
          share_portfolio: portfolio,
          share_linkedin: linkedin,
          share_x: x,
          publications_last_7_days:
            activity && count !== "" ? Number(count) : null,
          linkedin_url: linkedin ? linkedinUrl || null : null,
          x_url: x ? xUrl || null : null,
        },
      });
      setSaved(true);
      setActive(true);
      setMessage("Preferencias guardadas.");
    } catch {
      setMessage(
        "No pudimos guardar estos ajustes. El onboarding sigue disponible; podés reintentar.",
      );
    } finally {
      setBusy(false);
    }
  }
  async function revoke() {
    setBusy(true);
    setMessage("");
    try {
      await apiFetch<void>("/discovery/consent", { method: "DELETE" });
      setActive(false);
      setSaved(false);
      setMessage("Visibilidad revocada.");
    } catch {
      setMessage("No pudimos revocar ahora. Intentá de nuevo.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <section
      aria-labelledby="discovery-title"
      className="mt-8 rounded-2xl border border-hairline bg-paper p-5"
    >
      <h2 id="discovery-title" className="font-display text-xl text-ink">
        Visibilidad para empresas{" "}
        <span className="text-sm font-sans text-ink-muted">(opcional)</span>
      </h2>
      <p className="mt-2 text-sm text-ink-muted">
        Vos elegís qué compartir. Podés cambiarlo o revocarlo cuando quieras.
      </p>
      <Label className="mt-4 flex min-h-11 items-start gap-3 pt-2.5 text-sm">
        <Checkbox
          checked={active}
          onCheckedChange={(checked) => setActive(checked === true)}
        />
        <span>
          Compartir mi nombre, rol, habilidades y logros aprobados con empresas
        </span>
      </Label>
      <div className="mt-3 grid gap-1 pl-7 text-sm">
        <Label className="flex min-h-11 items-center gap-3">
          <Checkbox
            checked={portfolio}
            onCheckedChange={(checked) => setPortfolio(checked === true)}
          />
          Compartir portfolio
        </Label>
        <Label className="flex min-h-11 items-center gap-3">
          <Checkbox
            checked={linkedin}
            onCheckedChange={(checked) => setLinkedin(checked === true)}
          />
          Compartir LinkedIn
        </Label>
        {linkedin && (
          <Label className="text-xs">
            Enlace de LinkedIn
            <Input
              value={linkedinUrl}
              onChange={(e) => setLinkedinUrl(e.target.value)}
              type="url"
              className="mt-1"
              placeholder="https://www.linkedin.com/in/…"
            />
          </Label>
        )}
        <Label className="flex min-h-11 items-center gap-3">
          <Checkbox
            checked={x}
            onCheckedChange={(checked) => setX(checked === true)}
          />
          Compartir X
        </Label>
        {x && (
          <Label className="text-xs">
            Enlace de X
            <Input
              value={xUrl}
              onChange={(e) => setXUrl(e.target.value)}
              type="url"
              className="mt-1"
              placeholder="https://x.com/…"
            />
          </Label>
        )}
        <Label className="flex min-h-11 items-center gap-3">
          <Checkbox
            checked={activity}
            onCheckedChange={(checked) => setActivity(checked === true)}
          />
          Compartir cantidad de publicaciones de los últimos 7 días
        </Label>
        {activity && (
          <Label>
            Publicaciones declaradas{" "}
            <Input
              type="number"
              min="0"
              step="1"
              value={count}
              onChange={(e) => setCount(e.target.value)}
            />
          </Label>
        )}
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button
          type="button"
          disabled={
            busy ||
            (!active && !saved) ||
            (active && activity && !/^\d+$/.test(count))
          }
          onClick={() => void save()}
        >
          {busy ? "Guardando…" : "Guardar preferencias"}
        </Button>
        {saved && active && (
          <Button
            type="button"
            disabled={busy}
            onClick={() => void revoke()}
            variant="outline"
          >
            Revocar consentimiento
          </Button>
        )}
      </div>
      {message && (
        <p
          role="status"
          aria-live="polite"
          className="mt-3 text-sm text-ink-muted"
        >
          {message}
        </p>
      )}
    </section>
  );
}
