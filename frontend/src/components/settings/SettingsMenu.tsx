import type { LucideIcon } from "lucide-react"
import { ChevronRight } from "lucide-react"

export type SettingsMenuItem = {
  id: string
  label: string
  description: string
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
      {items.map(({ id, label, description, icon: Icon, count }) => (
        <button key={id} type="button" onClick={() => onSelect(id)} className="flex w-full items-center gap-3 border-b py-4 text-left transition-colors hover:bg-muted/30">
          <Icon className="size-4 shrink-0 text-muted-foreground" />
          <span className="min-w-0 flex-1">
            <span className="block font-medium">{label}</span>
            <span className="mt-0.5 block text-sm text-muted-foreground">{description}</span>
          </span>
          {count !== undefined && <span className="text-sm text-muted-foreground">{count}</span>}
          <ChevronRight className="size-4 text-muted-foreground" />
        </button>
      ))}
    </nav>
  )
}
