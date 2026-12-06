import type { LucideIcon } from "lucide-react"
import { ChevronRight } from "lucide-react"

export type SettingsMenuItem = {
  id: string
  label: string
  description: string
  menuDescription?: string
  icon: LucideIcon
  count?: number
}

export function SettingsMenu({ items, ariaLabel, onSelect }: {
  items: SettingsMenuItem[]
  ariaLabel: string
  onSelect: (id: string) => void
}) {
  return (
    <nav aria-label={ariaLabel} className="mt-2 border-t">
      {items.map(({ id, label, description, menuDescription, icon: Icon, count }) => (
        <button key={id} type="button" onClick={() => onSelect(id)} className="group flex w-full items-center gap-4 border-b px-3 py-4 text-left transition-colors hover:bg-muted/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground transition-colors group-hover:bg-primary/10 group-hover:text-primary">
            <Icon className="size-4" />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block font-medium">{label}</span>
            <span className="mt-0.5 block text-sm text-muted-foreground">{menuDescription ?? description}</span>
          </span>
          {count !== undefined && <span className="text-sm text-muted-foreground">{count}</span>}
          <ChevronRight className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
        </button>
      ))}
    </nav>
  )
}
