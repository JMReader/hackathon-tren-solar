"use client"

import { ArrowDown, ArrowUp, Trash2, X } from "lucide-react"
import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Field, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger } from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
import type { PortfolioItem } from "../portfolio-api"
import { months } from "../theme"
import type { PublicFact } from "../types"

/** A portfolio item plus the local data the editor needs but the API doesn't keep. */
export type EditableItem = PortfolioItem & {
  has_photo: boolean
  photo_url: string | null
  facts: PublicFact[]
}

export type ContentDraft = {
  display_name: string
  headline: string
  items: EditableItem[]
}

type ContentEditorProps = {
  draft: ContentDraft
  headlinePlaceholder?: string
  onEdit: (patch: Partial<ContentDraft>) => void
  onSave: () => void
  onRemove: (item: EditableItem, index: number) => void
}

const YEARS = Array.from({ length: 17 }, (_, i) => String(new Date().getFullYear() + 1 - i))

const iconBtn =
  "pressable focus-ring inline-flex size-11 shrink-0 cursor-pointer items-center justify-center rounded-full text-ink hover:bg-fill-soft-hover disabled:cursor-not-allowed disabled:opacity-35 [&_svg]:size-4.5"

function commitOnBlur(save: () => void) {
  return {
    onBlur: save,
    onKeyDown: (e: React.KeyboardEvent<HTMLInputElement>) => e.key === "Enter" && e.currentTarget.blur(),
  }
}

function ItemDate({ item, onChange, onSave }: { item: EditableItem; onChange: (patch: Partial<EditableItem>) => void; onSave: () => void }) {
  // A year picked before a month waits here until the pair can form a date.
  const [pendingYear, setPendingYear] = useState<string>()
  const [savedYear, savedMonth] = (item.occurred_on ?? "-").split("-")
  const month = savedMonth ?? ""
  const year = pendingYear ?? savedYear ?? ""

  return (
    <div className="flex items-center gap-2">
      <Select
        value={month || null}
        onValueChange={(next) => {
          if (!next) return
          const y = year || String(new Date().getFullYear())
          setPendingYear(undefined)
          onChange({ occurred_on: `${y}-${next}` })
          onSave()
        }}
      >
        <SelectTrigger aria-label="Mes" className="h-11 flex-1">{month ? months[Number(month) - 1] : "Mes"}</SelectTrigger>
        <SelectContent>
          {months.map((name, i) => (
            <SelectItem key={name} value={String(i + 1).padStart(2, "0")}>{name}</SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Select
        value={year || null}
        onValueChange={(next) => {
          if (!next) return
          if (!month) {
            setPendingYear(next)
            return
          }
          setPendingYear(undefined)
          onChange({ occurred_on: `${next}-${month}` })
          onSave()
        }}
      >
        <SelectTrigger aria-label="Año" className="h-11 w-24">{year || "Año"}</SelectTrigger>
        <SelectContent>
          {YEARS.map((y) => (
            <SelectItem key={y} value={y}>{y}</SelectItem>
          ))}
        </SelectContent>
      </Select>
      {(month || year) && (
        <button
          type="button"
          aria-label="Quitar fecha"
          onClick={() => {
            setPendingYear(undefined)
            onChange({ occurred_on: null })
            onSave()
          }}
          className="pressable focus-ring inline-flex size-11 shrink-0 cursor-pointer items-center justify-center rounded-full text-ink-muted hover:bg-fill-soft-hover hover:text-ink"
        >
          <X aria-hidden className="size-4" />
        </button>
      )}
    </div>
  )
}

export function ContentEditor({ draft, headlinePlaceholder, onEdit, onSave, onRemove }: ContentEditorProps) {
  const [announce, setAnnounce] = useState("")

  function editItem(id: string, patch: Partial<EditableItem>) {
    onEdit({ items: draft.items.map((it) => (it.achievement_id === id ? { ...it, ...patch } : it)) })
  }

  function replaceItems(items: EditableItem[]) {
    onEdit({ items })
    onSave()
  }

  function move(index: number, dir: -1 | 1) {
    const next = [...draft.items]
    const [moved] = next.splice(index, 1)
    next.splice(index + dir, 0, moved)
    setAnnounce(`«${moved.title}» ${dir === -1 ? "subió" : "bajó"} a la posición ${index + dir + 1}`)
    replaceItems(next)
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-3">
        <Field>
          <FieldLabel>Tu nombre</FieldLabel>
          <Input
            value={draft.display_name}
            maxLength={60}
            autoComplete="name"
            onValueChange={(v) => onEdit({ display_name: v })}
            {...commitOnBlur(onSave)}
          />
        </Field>
        <Field>
          <FieldLabel>Bajada</FieldLabel>
          <Input
            value={draft.headline}
            maxLength={120}
            placeholder={headlinePlaceholder ?? "A qué te dedicás"}
            onValueChange={(v) => onEdit({ headline: v })}
            {...commitOnBlur(onSave)}
          />
        </Field>
      </div>

      <div className="flex flex-col gap-3">
        <h3 className="text-[13px] font-medium text-ink">Tus logros</h3>
        <ul className="flex flex-col gap-3">
          {draft.items.map((item, index) => (
            <li key={item.achievement_id} className="flex flex-col gap-2.5 rounded-2xl bg-fill-soft p-3">
              <Input
                value={item.title}
                maxLength={80}
                aria-label={`Título del logro ${index + 1}`}
                className="bg-paper font-medium"
                onValueChange={(v) => editItem(item.achievement_id, { title: v })}
                {...commitOnBlur(onSave)}
              />
              <ItemDate item={item} onChange={(patch) => editItem(item.achievement_id, patch)} onSave={onSave} />
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  aria-label={`Subir «${item.title}»`}
                  disabled={index === 0}
                  onClick={() => move(index, -1)}
                  className={iconBtn}
                >
                  <ArrowUp aria-hidden />
                </button>
                <button
                  type="button"
                  aria-label={`Bajar «${item.title}»`}
                  disabled={index === draft.items.length - 1}
                  onClick={() => move(index, 1)}
                  className={iconBtn}
                >
                  <ArrowDown aria-hidden />
                </button>
                {item.has_photo && (
                  <label className="ml-1 flex cursor-pointer items-center gap-2.5 text-[13px] font-medium text-ink">
                    <Switch
                      checked={item.show_photo}
                      onCheckedChange={(next) => {
                        editItem(item.achievement_id, { show_photo: next })
                        onSave()
                      }}
                    />
                    Foto
                  </label>
                )}
                <Button
                  variant="ghost"
                  size="sm"
                  className="ml-auto h-11 text-danger hover:bg-danger-soft"
                  onClick={() => onRemove(item, index)}
                >
                  <Trash2 aria-hidden /> Quitar
                </Button>
              </div>
            </li>
          ))}
        </ul>
        <p className="text-xs leading-relaxed text-ink-muted">Quitar no borra el logro: sigue en tu espacio.</p>
      </div>
      <p aria-live="polite" className="sr-only">{announce}</p>
    </div>
  )
}
