import { useState } from "react"
import { Upload } from "lucide-react"
import { useTranslation } from "react-i18next"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { inventoryApi } from "@/utils/api/inventory"

type ImporterField = { key: string; label: string; type: "text" | "url" | "password"; placeholder?: string }
type Importer = { id: string; label: string; confirmKey: string; fields: ImporterField[] }

// Add an importer here to define its settings form. Credentials are sent as an opaque object;
// the corresponding backend adapter owns the field names and validation.
const IMPORTERS: Importer[] = [
  {
    id: "homebox",
    label: "HomeBox",
    confirmKey: "settings.inventory.importConfirm",
    fields: [
      { key: "base_url", label: "settings.inventory.homeboxUrl", type: "url", placeholder: "https://homebox.example.com" },
      { key: "token", label: "settings.inventory.homeboxToken", type: "password" },
    ],
  },
]

export function InventoryImportSection({ inventoryUuid }: { inventoryUuid: string }) {
  const { t } = useTranslation()
  const [importerId, setImporterId] = useState(IMPORTERS[0]?.id ?? "")
  const [credentials, setCredentials] = useState<Record<string, string>>({})
  const [importing, setImporting] = useState(false)
  const [error, setError] = useState("")
  const [result, setResult] = useState<number | null>(null)
  const importer = IMPORTERS.find((item) => item.id === importerId)
  const ready = Boolean(importer?.fields.every((field) => credentials[field.key]?.trim()))

  async function runImport() {
    if (!importer || !ready || !window.confirm(t(importer.confirmKey))) return
    setImporting(true)
    setError("")
    setResult(null)
    try {
      const response = await inventoryApi.importInventory(inventoryUuid, {
        source: importer.id,
        credentials: Object.fromEntries(importer.fields.map((field) => [field.key, credentials[field.key].trim()])),
      })
      setResult(response.created)
      setCredentials({})
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("settings.inventory.importError"))
    } finally {
      setImporting(false)
    }
  }

  return (
    <div className="grid gap-3">
      <div>
        <h2 className="text-xl font-semibold">{t("settings.inventory.importTitle")}</h2>
        <p className="text-sm text-muted-foreground">{t("settings.inventory.importDescription")}</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-[minmax(12rem,1fr)_repeat(2,minmax(12rem,1.5fr))_auto]">
        <select aria-label={t("settings.inventory.importSource")} value={importerId} onChange={(event) => { setImporterId(event.target.value); setCredentials({}); setResult(null) }} className="h-9 w-full rounded-md border bg-background px-3 text-sm">
          {IMPORTERS.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select>
        {importer?.fields.map((field) => (
          <Input className="w-full" key={field.key} aria-label={t(field.label)} type={field.type}
            autoComplete={field.type === "password" ? "new-password" : field.type === "url" ? "url" : "off"}
            value={credentials[field.key] ?? ""}
            onChange={(event) => setCredentials((current) => ({ ...current, [field.key]: event.target.value }))}
            placeholder={field.placeholder ?? t(field.label)} />
        ))}
        <Button type="button" onClick={() => void runImport()} disabled={importing || !ready}><Upload />{importing ? t("settings.inventory.importing") : t("settings.inventory.importAction")}</Button>
      </div>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {result !== null && <p role="status" className="text-sm text-muted-foreground">{t("settings.inventory.importSuccess", { count: result })}</p>}
    </div>
  )
}
