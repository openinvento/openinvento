import { useEffect, useState } from "react"
import { Upload } from "lucide-react"
import { useTranslation } from "react-i18next"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { inventoryApi } from "@/utils/api/inventory"

type ImporterField = {
  key: string
  label: string
  type: "text" | "url" | "password"
  placeholder?: string
  required?: boolean
}

type Importer = { id: string; label: string; confirmKey: string; fields: ImporterField[] }

// Add an entry here to configure another source's form. Credentials are opaque to this UI;
// the matching backend adapter owns their field names and validation.
const IMPORTERS: Importer[] = [{
  id: "homebox",
  label: "HomeBox",
  confirmKey: "settings.inventory.importConfirm",
  fields: [
    { key: "base_url", label: "settings.inventory.homeboxUrl", type: "url", placeholder: "https://homebox.example.com" },
    { key: "token", label: "settings.inventory.homeboxToken", type: "password" },
  ],
}]

export function InventoryImportSection({ inventoryUuid }: { inventoryUuid: string }) {
  const { t } = useTranslation()
  const [importerId, setImporterId] = useState("")
  const [availableSources, setAvailableSources] = useState<string[] | null>(null)
  const [credentials, setCredentials] = useState<Record<string, string>>({})
  const [importing, setImporting] = useState(false)
  const [error, setError] = useState("")
  const [result, setResult] = useState<number | null>(null)

  useEffect(() => {
    let active = true
    setAvailableSources(null)
    setError("")
    inventoryApi.getInventoryImportSources(inventoryUuid)
      .then(({ sources }) => {
        if (active) setAvailableSources(sources)
      })
      .catch((reason) => {
        if (active) {
          setAvailableSources([])
          setError(reason instanceof Error ? reason.message : t("settings.inventory.importError"))
        }
      })
    return () => { active = false }
  }, [inventoryUuid, t])

  const availableImporters = IMPORTERS.filter((item) => availableSources?.includes(item.id))
  const importer = availableImporters.find((item) => item.id === importerId) ?? availableImporters[0]
  const requiredFields = importer?.fields.filter((field) => field.required !== false) ?? []
  const ready = requiredFields.every((field) => credentials[field.key]?.trim())

  if (availableSources === null) return null
  if (availableImporters.length === 0) {
    return error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null
  }

  async function runImport(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!importer || !ready || !window.confirm(t(importer.confirmKey))) return
    setImporting(true)
    setError("")
    setResult(null)
    try {
      const response = await inventoryApi.importInventory(inventoryUuid, {
        source: importer.id,
        credentials: Object.fromEntries(importer.fields.map((field) => [field.key, credentials[field.key]?.trim() ?? ""])),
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
    <div className="grid max-w-3xl gap-3">
      <div>
        <h2 className="text-lg font-semibold">{t("settings.inventory.importTitle")}</h2>
        <p className="text-sm text-muted-foreground">{t("settings.inventory.importDescription")}</p>
      </div>
      {error && <p role="alert" className="rounded-md border border-destructive/30 bg-destructive/5 px-3 py-1.5 text-sm text-destructive">{error}</p>}
      {result !== null && <p role="status" className="rounded-md border bg-muted/40 px-3 py-1.5 text-sm text-muted-foreground">{t("settings.inventory.importSuccess", { count: result })}</p>}
      <form onSubmit={(event) => void runImport(event)} className="grid gap-3 rounded-lg border bg-card p-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-sm font-semibold">{importer?.label}</h3>
          {availableImporters.length > 1 ? (
            <label className="grid w-full gap-1 sm:w-52">
              <span className="text-xs font-medium text-muted-foreground">{t("settings.inventory.importSource")}</span>
              <select value={importer?.id ?? ""} onChange={(event) => {
                setImporterId(event.target.value)
                setCredentials({})
                setError("")
                setResult(null)
              }} className="h-8 w-full rounded-md border bg-background px-2 text-sm text-foreground">
                {availableImporters.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
              </select>
            </label>
          ) : null}
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {importer?.fields.map((field) => {
            const inputId = `import-${importer.id}-${field.key}`
            return (
              <label key={field.key} htmlFor={inputId} className="grid gap-1 text-sm font-medium">
                {t(field.label)}
                <Input id={inputId} className="w-full" type={field.type} required={field.required !== false}
                  autoComplete={field.type === "password" ? "new-password" : field.type === "url" ? "url" : "off"}
                  value={credentials[field.key] ?? ""}
                  onChange={(event) => setCredentials((current) => ({ ...current, [field.key]: event.target.value }))}
                  placeholder={field.placeholder} />
              </label>
            )
          })}
        </div>
        <div className="flex justify-end border-t pt-3">
          <Button type="submit" size="sm" className="w-full sm:w-auto" disabled={importing || !ready}><Upload />{importing ? t("settings.inventory.importing") : t("settings.inventory.importAction")}</Button>
        </div>
      </form>
    </div>
  )
}
