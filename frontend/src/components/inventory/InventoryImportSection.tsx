import { useEffect, useMemo, useState } from "react"
import { ArrowRight, Check, Database, FileJson2, HardDrive, Package, RefreshCw, Upload } from "lucide-react"
import { useTranslation } from "react-i18next"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { inventoryApi, type ImportInventoryResult } from "@/utils/api/inventory"

type ImporterField = {
  key: string
  label: string
  type: "text" | "url" | "password"
  placeholder?: string
  required?: boolean
}

type Importer = {
  id: string
  label: string
  descriptionKey: string
  icon: typeof Database
  fields: ImporterField[]
}

const IMPORTERS: Importer[] = [
  {
    id: "homebox",
    label: "HomeBox",
    descriptionKey: "settings.inventory.importHomeboxDescription",
    icon: Package,
    fields: [
      { key: "base_url", label: "settings.inventory.homeboxUrl", type: "url", placeholder: "https://homebox.example.com" },
      { key: "token", label: "settings.inventory.homeboxToken", type: "password" },
    ],
  },
  {
    id: "snipeit",
    label: "Snipe-IT",
    descriptionKey: "settings.inventory.importSnipeDescription",
    icon: HardDrive,
    fields: [
      { key: "base_url", label: "settings.inventory.sourceUrl", type: "url", placeholder: "https://snipeit.example.com" },
      { key: "token", label: "settings.inventory.sourceToken", type: "password" },
    ],
  },
  {
    id: "grocy",
    label: "Grocy",
    descriptionKey: "settings.inventory.importGrocyDescription",
    icon: Database,
    fields: [
      { key: "base_url", label: "settings.inventory.sourceUrl", type: "url", placeholder: "https://grocy.example.com" },
      { key: "token", label: "settings.inventory.sourceToken", type: "password" },
    ],
  },
  {
    id: "partdb",
    label: "Part-DB",
    descriptionKey: "settings.inventory.importPartdbDescription",
    icon: FileJson2,
    fields: [{ key: "export_json", label: "settings.inventory.partdbExport", type: "text" }],
  },
]

export function InventoryImportSection({ inventoryUuid }: { inventoryUuid: string }) {
  const { t } = useTranslation()
  const [availableSources, setAvailableSources] = useState<string[] | null>(null)
  const [importerId, setImporterId] = useState("")
  const [credentials, setCredentials] = useState<Record<string, string>>({})
  const [importing, setImporting] = useState(false)
  const [error, setError] = useState("")
  const [result, setResult] = useState<ImportInventoryResult | null>(null)

  useEffect(() => {
    let active = true
    inventoryApi.getInventoryImportSources(inventoryUuid)
      .then(({ sources }) => {
        if (active) {
          setAvailableSources(sources)
          setImporterId((current) => current && sources.includes(current) ? current : sources[0] ?? "")
          setError("")
        }
      })
      .catch((reason) => {
        if (active) {
          setAvailableSources([])
          setError(reason instanceof Error ? reason.message : t("settings.inventory.importError"))
        }
      })
    return () => { active = false }
  }, [inventoryUuid, t])

  const availableImporters = useMemo(
    () => IMPORTERS.filter((item) => availableSources?.includes(item.id)),
    [availableSources],
  )
  const importer = availableImporters.find((item) => item.id === importerId)
  const ready = Boolean(importer?.fields.every((field) =>
    field.required === false || Boolean(credentials[field.key]?.trim()),
  ))

  function chooseImporter(id: string) {
    if (id === importerId) return
    setImporterId(id)
    setCredentials({})
    setResult(null)
    setError("")
  }

  function updateCredential(key: string, value: string) {
    setCredentials((current) => ({ ...current, [key]: value }))
    setResult(null)
    setError("")
  }

  async function runImport(preview: boolean) {
    if (!importer || !ready) return
    if (!preview && !window.confirm(t("settings.inventory.importConfirm", { source: importer.label }))) return
    setImporting(true)
    setError("")
    try {
      const response = await inventoryApi.importInventory(inventoryUuid, {
        source: importer.id,
        credentials: Object.fromEntries(importer.fields.map((field) => [field.key, credentials[field.key]?.trim() ?? ""])),
        preview,
      })
      setResult(response)
      if (!response.preview) setCredentials({})
    } catch (reason) {
      setResult(null)
      setError(reason instanceof Error ? reason.message : t("settings.inventory.importError"))
    } finally {
      setImporting(false)
    }
  }

  if (availableSources === null) return null
  if (!availableImporters.length) {
    return error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null
  }

  return (
    <section className="grid gap-6" aria-labelledby="inventory-import-title">
      <header className="grid gap-1.5">
        <h2 id="inventory-import-title" className="text-xl font-semibold tracking-tight">
          {t("settings.inventory.importTitle")}
        </h2>
        <p className="max-w-2xl text-sm leading-6 text-muted-foreground">
          {t("settings.inventory.importDescription")}
        </p>
      </header>

      {error && (
        <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm text-destructive">
          {error}
        </p>
      )}

      <div className="grid gap-3">
        <div className="flex items-center gap-2">
          <span className="grid size-6 place-items-center rounded-full bg-primary text-xs font-semibold text-primary-foreground">1</span>
          <h3 className="text-sm font-semibold">{t("settings.inventory.importChooseSource")}</h3>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          {availableImporters.map((item) => {
            const Icon = item.icon
            const selected = item.id === importerId
            return (
              <button
                key={item.id}
                type="button"
                aria-pressed={selected}
                onClick={() => chooseImporter(item.id)}
                className={`group flex min-h-24 items-start gap-3 rounded-xl border p-4 text-left transition-colors hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${selected ? "border-primary bg-primary/5 ring-1 ring-primary" : "bg-card"}`}
              >
                <span className={`grid size-10 shrink-0 place-items-center rounded-lg ${selected ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground"}`}>
                  <Icon className="size-5" aria-hidden="true" />
                </span>
                <span className="grid flex-1 gap-1">
                  <span className="flex items-center justify-between gap-2 text-sm font-semibold">
                    {item.label}
                    {selected && <Check className="size-4 text-primary" aria-hidden="true" />}
                  </span>
                  <span className="text-xs leading-5 text-muted-foreground">{t(item.descriptionKey)}</span>
                </span>
              </button>
            )
          })}
        </div>
      </div>

      {importer && (
        <div className="grid gap-3">
          <div className="flex items-center gap-2">
            <span className="grid size-6 place-items-center rounded-full bg-primary text-xs font-semibold text-primary-foreground">2</span>
            <h3 className="text-sm font-semibold">{t("settings.inventory.importConnect", { source: importer.label })}</h3>
          </div>
          <div className="grid gap-4 rounded-xl border bg-card p-4 sm:p-5">
            {importer.id === "partdb" && (
              <p className="text-sm leading-5 text-muted-foreground">{t("settings.inventory.importPartdbHelp")}</p>
            )}
            <div className={`grid gap-4 ${importer.id === "partdb" ? "grid-cols-1" : "grid-cols-1 sm:grid-cols-2"}`}>
              {importer.fields.map((field) => {
                const inputId = `import-${importer.id}-${field.key}`
                const value = credentials[field.key] ?? ""
                const label = <span className="text-sm font-medium">{t(field.label)}</span>
                const onChange = (nextValue: string) => updateCredential(field.key, nextValue)
                return (
                  <label key={field.key} htmlFor={inputId} className="grid min-w-0 gap-1.5">
                    {label}
                    {importer.id === "partdb" ? (
                      <Textarea id={inputId} required value={value} onChange={(event) => onChange(event.target.value)}
                        placeholder={t("settings.inventory.partdbPlaceholder")} className="min-h-48 resize-y font-mono text-xs leading-5" />
                    ) : (
                      <Input id={inputId} className="w-full" type={field.type} required={field.required !== false}
                        autoComplete={field.type === "password" ? "new-password" : field.type === "url" ? "url" : "off"}
                        value={value} onChange={(event) => onChange(event.target.value)} placeholder={field.placeholder} />
                    )}
                  </label>
                )
              })}
            </div>
            <div className="flex flex-col-reverse gap-2 border-t pt-4 sm:flex-row sm:justify-end">
              <Button type="button" variant="outline" disabled={!ready || importing} onClick={() => void runImport(true)}>
                <RefreshCw className={importing ? "animate-spin" : ""} />
                {importing ? t("settings.inventory.importing") : t("settings.inventory.importPreviewAction")}
              </Button>
              {result?.preview && (
                <Button type="button" disabled={!ready || importing} onClick={() => void runImport(false)}>
                  <Upload />{t("settings.inventory.importApply")}<ArrowRight />
                </Button>
              )}
            </div>
          </div>
        </div>
      )}

      {result?.preview && (
        <section className="grid gap-4 rounded-xl border border-primary/25 bg-primary/[0.03] p-4 sm:p-5" aria-labelledby="import-preview-title">
          <div className="flex items-start gap-3">
            <span className="grid size-9 shrink-0 place-items-center rounded-full bg-primary/10 text-primary"><Check className="size-5" /></span>
            <div className="grid gap-1">
              <h3 id="import-preview-title" className="font-semibold">{t("settings.inventory.importPreviewTitle")}</h3>
              <p className="text-sm text-muted-foreground">{t("settings.inventory.importPreview", { count: result.entries ?? 0, unmapped: result.unmapped ?? 0 })}</p>
            </div>
          </div>
          <div className="grid gap-3 border-t pt-4 sm:grid-cols-2">
            <PreviewList title={t("settings.inventory.importCategoriesLabel")} values={result.categories ?? []} emptyLabel={t("settings.inventory.importNoCategories")} />
            <PreviewList title={t("settings.inventory.importLocationsLabel")} values={result.locations ?? []} emptyLabel={t("settings.inventory.importNoLocations")} />
          </div>
          {result.message && <p className="text-xs leading-5 text-muted-foreground">{result.message}</p>}
        </section>
      )}
      {result && !result.preview && (
        <p role="status" className="flex items-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/5 px-4 py-3 text-sm">
          <Check className="size-4 text-emerald-600" />
          {t("settings.inventory.importSuccess", { count: result.created ?? 0 })}
        </p>
      )}
    </section>
  )
}

function PreviewList({ title, values, emptyLabel }: { title: string; values: string[]; emptyLabel: string }) {
  return (
    <div className="grid content-start gap-2">
      <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{title}</h4>
      {values.length ? (
        <ul className="flex flex-wrap gap-1.5">
          {values.map((value) => <li key={value} className="max-w-full truncate rounded-md border bg-background px-2 py-1 text-xs">{value}</li>)}
        </ul>
      ) : <p className="text-sm text-muted-foreground">{emptyLabel}</p>}
    </div>
  )
}
