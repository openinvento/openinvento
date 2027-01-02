import { useState, type FormEvent } from "react"
import { useTranslation } from "react-i18next"

import { InventoryModal } from "@/components/inventory/shared/inventory-modal"
import { inventoryApi, type ContentsPdfOptions, type InventoryEntry } from "@/utils/api/inventory"
import { codeErrorMessage } from "@/utils/code-errors"
import { openPdf } from "@/utils/open-pdf"

/** The options for a PDF that lists what is in a box, shelf or area. */
export function PrintContentsDialog({ entry, onClose }: { entry: InventoryEntry; onClose: () => void }) {
  const { t, i18n } = useTranslation()
  const [size, setSize] = useState<ContentsPdfOptions["size"]>("a4")
  const [firstLevelOnly, setFirstLevelOnly] = useState(false)
  const [images, setImages] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState("")

  async function print(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setGenerating(true)
    setError("")
    try {
      const pdf = await inventoryApi.generateContentsPdf(entry.uuid, {
        size,
        first_level_only: firstLevelOnly,
        images,
        // Without the region: the server knows "de", not "de-DE".
        lang: (i18n.resolvedLanguage ?? "en").split("-")[0],
      })
      openPdf(pdf, "openinvento-contents.pdf")
      onClose()
    } catch (reason) {
      setError(codeErrorMessage(t, reason, t("printContents.error")))
      setGenerating(false)
    }
  }

  return (
    <InventoryModal
      title={t("printContents.title", { name: entry.name })}
      open
      submitting={generating}
      submitLabel={t("printContents.submit")}
      submittingLabel={t("printContents.generating")}
      onClose={onClose}
      onSubmit={print}
    >
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <p className="text-sm text-muted-foreground">{t("printContents.description")}</p>
      <label className="grid gap-1.5 text-sm font-medium">
        {t("manageCodes.paperSize")}
        <select
          value={size}
          onChange={(event) => setSize(event.target.value as ContentsPdfOptions["size"])}
          className="h-10 rounded-lg border bg-background px-3 font-normal"
        >
          <option value="a4">A4</option>
          <option value="a5">A5</option>
          <option value="letter">Letter</option>
        </select>
      </label>
      <CheckboxField checked={firstLevelOnly} onChange={setFirstLevelOnly} label={t("printContents.firstLevelOnly")} hint={t("printContents.firstLevelOnlyHint")} />
      <CheckboxField checked={images} onChange={setImages} label={t("printContents.images")} hint={t("printContents.imagesHint")} />
    </InventoryModal>
  )
}

function CheckboxField({ checked, onChange, label, hint }: { checked: boolean; onChange: (checked: boolean) => void; label: string; hint: string }) {
  return (
    <label className="flex items-start gap-2 text-sm">
      <input type="checkbox" className="mt-1" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      <span className="min-w-0">
        <span className="block font-medium">{label}</span>
        <span className="block text-xs text-muted-foreground">{hint}</span>
      </span>
    </label>
  )
}
