import { useMemo, useState } from "react"
import { ChevronDown } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  ResponsivePopover,
  ResponsivePopoverContent,
  ResponsivePopoverTrigger,
} from "@/components/ui/responsive-popover"

export type SearchableOption = {
  id: string
  label: string
}

type SearchableOptionPickerProps = {
  label: string
  options: SearchableOption[]
  value: string
  placeholder: string
  emptyLabel: string
  onChange: (value: string) => void
}

export function SearchableOptionPicker({
  label,
  options,
  value,
  placeholder,
  emptyLabel,
  onChange,
}: SearchableOptionPickerProps) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState("")
  const selectedOption = options.find((option) => option.id === value)
  const filteredOptions = useMemo(
    () => options.filter((option) =>
      option.label.toLocaleLowerCase().includes(query.toLocaleLowerCase()),
    ),
    [options, query],
  )

  return (
    <div className="grid gap-1.5 text-sm font-medium">
      <span>{label}</span>
      <ResponsivePopover
        open={open}
        onOpenChange={(isOpen) => {
          setOpen(isOpen)
          if (!isOpen) setQuery("")
        }}
      >
        <ResponsivePopoverTrigger
          render={
            <Button
              type="button"
              variant="outline"
              aria-label={label}
              aria-haspopup="dialog"
              aria-expanded={open}
              className="w-full justify-between font-normal"
            />
          }
        >
          <span className="truncate">{selectedOption?.label ?? value}</span>
          <ChevronDown className="size-4 shrink-0 text-muted-foreground" />
        </ResponsivePopoverTrigger>
        <ResponsivePopoverContent title={label} align="start" className="w-72 p-2">
          <Input
            autoFocus
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={placeholder}
            className="mb-1 h-8 border-input/60 bg-muted/30 text-sm shadow-none focus-visible:bg-background"
          />
          <div className="max-h-60 overflow-y-auto">
            {filteredOptions.map((option) => (
              <button
                key={option.id}
                type="button"
                onClick={() => {
                  onChange(option.id)
                  setOpen(false)
                  setQuery("")
                }}
                className="flex w-full items-center rounded-md px-2 py-1.5 text-left text-sm hover:bg-accent"
              >
                {option.label}
              </button>
            ))}
            {!filteredOptions.length && (
              <p className="px-2 py-3 text-sm text-muted-foreground">
                {emptyLabel}
              </p>
            )}
          </div>
        </ResponsivePopoverContent>
      </ResponsivePopover>
    </div>
  )
}
