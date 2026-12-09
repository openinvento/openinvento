import { useMemo, useState, type ReactNode } from "react"
import { useTranslation } from "react-i18next"
import { Check, Pencil, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import {
  ResponsivePopover,
  ResponsivePopoverContent,
  ResponsivePopoverTrigger,
} from "@/components/ui/responsive-popover"
import type { Tag } from "@/utils/api/inventory"

type TagSelectorProps = {
  tags: Tag[]
  value: string[]
  onChange: (value: string[]) => void
  label?: ReactNode
}

export function TagSelector({
  tags,
  value,
  onChange,
  label,
}: TagSelectorProps) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState("")

  const selectedTags = useMemo(
    () => tags.filter((tag) => value.includes(tag.uuid)),
    [tags, value],
  )
  const filteredTags = tags.filter((tag) =>
    tag.name.toLocaleLowerCase().includes(query.toLocaleLowerCase()),
  )

  function toggleTag(tagId: string) {
    const nextValue = value.includes(tagId)
      ? value.filter((id) => id !== tagId)
      : [...value, tagId]

    onChange(nextValue)
  }

  return (
    <div className="grid gap-2">
      <div className="flex items-center justify-between">
        <button
          type="button"
          className="inline-flex cursor-pointer items-center gap-2 text-left text-sm font-medium"
          aria-haspopup="dialog"
          aria-expanded={open}
          onClick={() => setOpen(true)}
        >
          {label ?? t("inventoryTags.label")}
        </button>

        <ResponsivePopover open={open} onOpenChange={setOpen}>
          <ResponsivePopoverTrigger
            render={
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="text-sm"
              />
            }
          >
            <Pencil className="size-3.5" />
            {t("inventoryTags.editTags")}
          </ResponsivePopoverTrigger>

          <ResponsivePopoverContent
            title={label ?? t("inventoryTags.label")}
            align="start"
            className="w-72 p-2"
            mobileClassName="p-4 pb-[max(1rem,env(safe-area-inset-bottom))]"
          >
            <input
              autoFocus
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder={t("inventoryTags.searchPlaceholder")}
              className="mb-2 h-9 w-full rounded-md border bg-background px-3 text-sm"
            />

            <div className="max-h-60 overflow-y-auto">
              {filteredTags.map((tag) => (
                <button
                  key={tag.uuid}
                  type="button"
                  onClick={() => toggleTag(tag.uuid)}
                  className="flex w-full items-center gap-2 rounded-md px-2 py-2 text-left text-sm hover:bg-accent"
                >
                  <span
                    className="size-3 rounded-full"
                    style={{ backgroundColor: tag.color }}
                  />
                  {tag.name}
                  {value.includes(tag.uuid) && (
                    <Check className="ml-auto size-4" />
                  )}
                </button>
              ))}

              {!filteredTags.length && (
                <p className="px-2 py-3 text-sm text-muted-foreground">
                  {t("inventoryTags.noResults")}
                </p>
              )}
            </div>
          </ResponsivePopoverContent>
        </ResponsivePopover>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {selectedTags.map((tag) => (
          <span
            key={tag.uuid}
            className="inline-flex items-center gap-1 rounded-full border px-2 py-1 text-xs"
            style={{
              borderColor: tag.color,
              backgroundColor: `${tag.color}18`,
            }}
          >
            {tag.name}
            <button
              type="button"
              onClick={() => toggleTag(tag.uuid)}
              aria-label={t("inventoryTags.removeTag", { name: tag.name })}
            >
              <X className="size-3" />
            </button>
          </span>
        ))}
      </div>
    </div>
  )
}
