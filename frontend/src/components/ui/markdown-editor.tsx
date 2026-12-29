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
}: MarkdownEditorProps) {
  const { t } = useTranslation()
  const [editing, setEditing] = useState(initiallyEditing)

  return (
    <div className="grid gap-2">
      {!editing && !value ? (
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
          {(!editing || showApplyButton) && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="justify-self-end"
              aria-label={`${label}: ${t(editing ? "actions.apply" : "actions.edit")}`}
              onClick={() => setEditing((current) => !current)}
            >
              {editing ? <Check /> : <Pencil />}
              {t(editing ? "actions.apply" : "actions.edit")}
            </Button>
          )}
        </div>
      )}
    </div>
  )
}
