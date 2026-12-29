import { Check, FileText, Pencil } from "lucide-react"
import { useState } from "react"
import { useTranslation } from "react-i18next"

import { Button } from "@/components/ui/button"
import { MarkdownContent } from "@/components/ui/markdown-content"
import { Textarea } from "@/components/ui/textarea"

type MarkdownEditorProps = {
  value: string
  onChange: (value: string) => void
  label: string
  name?: string
  id?: string
  rows?: number
  maxLength?: number
  placeholder?: string
  initiallyEditing?: boolean
  showApplyButton?: boolean
  actionPlacement?: "bottom" | "header"
}

export function MarkdownEditor({
  value,
  onChange,
  label,
  name,
  id,
  rows = 5,
  maxLength,
  placeholder,
  initiallyEditing = false,
  showApplyButton = true,
  actionPlacement = "bottom",
}: MarkdownEditorProps) {
  const { t } = useTranslation()
  const [editing, setEditing] = useState(initiallyEditing)
  const actionButton = (!editing || showApplyButton) && (
    <Button
      type="button"
      variant="outline"
      size="sm"
      className="h-8"
      aria-label={`${label}: ${t(editing ? "actions.apply" : "actions.edit")}`}
      onClick={() => setEditing((current) => !current)}
    >
      {editing ? <Check /> : <Pencil />}
      {t(editing ? "actions.apply" : "actions.edit")}
    </Button>
  )

  return (
    <div className="grid gap-2">
      {actionPlacement === "header" && (
        <div className="flex items-center justify-between gap-3">
          <span className="text-sm font-medium">{label}</span>
          {actionButton}
        </div>
      )}
      {!editing && !value ? (
        actionPlacement === "header" ? (
          <div className="grid min-h-16 place-items-center rounded-lg border bg-background px-4 py-4 text-center">
            <span className="grid justify-items-center gap-2 text-sm font-normal text-muted-foreground">
              <FileText className="size-5" aria-hidden="true" />
              <span>{placeholder || t("markdown.empty")}</span>
            </span>
          </div>
        ) : (
            <Button
              type="button"
              variant="outline"
              className="h-auto min-h-28 w-full justify-center rounded-lg border-dashed bg-background px-4 py-6 text-center whitespace-normal"
              aria-label={`${label}: ${t("actions.edit")}`}
              onClick={() => setEditing(true)}
            >
              <span className="grid justify-items-center gap-2 text-sm font-normal text-muted-foreground">
                <FileText className="size-5" aria-hidden="true" />
                <span>{placeholder || t("markdown.empty")}</span>
              </span>
            </Button>
        )
      ) : (
        <div className="grid gap-2">
          {editing ? (
            <Textarea
              id={id}
              name={name}
              aria-label={label}
              rows={rows}
              maxLength={maxLength}
              value={value}
              onChange={(event) => onChange(event.target.value)}
              placeholder={placeholder}
              className="font-normal"
            />
          ) : (
            <div className="min-w-0 flex-1">
              {name && <input type="hidden" name={name} value={value} />}
              <MarkdownContent source={value} />
            </div>
          )}
          {actionPlacement === "bottom" && actionButton && (
            <div className="justify-self-end">{actionButton}</div>
          )}
        </div>
      )}
    </div>
  )
}
