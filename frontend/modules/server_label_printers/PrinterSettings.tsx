import { useCallback, useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Pencil, Plus, Send, Trash2 } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Switch } from "@/components/ui/switch"
import { useLabelPrinterOptions } from "@/hooks/use-label-printer-options"
import type { SettingPageProps } from "@/slots/slot-manager"
import { getCurrentSession } from "@/utils/api/auth"

import { serverLabelPrintersApi, type ManagedPrinter, type Printer, type PrintResult } from "./api"
import { mediaName, problemText, saveErrorText } from "./messages"

// uuid is set while a printer is changed. The secret is never loaded: an empty field keeps the one that is set.
// inventory is the one the form was opened in: after a switch to another inventory the form is closed.
type Form = { inventory: string; uuid?: string; name: string; media: string; url: string; secret: string; hasSecret: boolean; verifySsl: boolean }

const isManaged = (printer: Printer | ManagedPrinter): printer is ManagedPrinter => "url" in printer

/** The printers of an inventory. Every member sees them, instance administrators set them up. */
export default function PrinterSettings({ inventoryUuid }: SettingPageProps) {
  const { t } = useTranslation()
  const labelOptions = useLabelPrinterOptions()
  const [loaded, setLoaded] = useState<{ inventory: string; admin: boolean; printers: (Printer | ManagedPrinter)[] } | null>(null)
  const [error, setError] = useState("")
  const [openForm, setForm] = useState<Form | null>(null)
  const form = openForm?.inventory === inventoryUuid ? openForm : null
  const [formError, setFormError] = useState("")
  const [saving, setSaving] = useState(false)
  const [tested, setTested] = useState<{ printer: string; result: PrintResult } | null>(null)

  const load = useCallback(async () => {
    const session = await getCurrentSession().catch(() => null)
    const admin = Boolean(session?.user?.is_superuser)
    // Only administrators may ask for the addresses.
    const { printers } = admin ? await serverLabelPrintersApi.managed(inventoryUuid) : await serverLabelPrintersApi.printers(inventoryUuid)
    return { inventory: inventoryUuid, admin, printers }
  }, [inventoryUuid])

  useEffect(() => {
    let active = true
    load()
      .then((value) => { if (active) { setLoaded(value); setError("") } })
      .catch(() => { if (active) setError(t("serverLabelPrinters.loadError")) })
    return () => { active = false }
  }, [load, t])

  const current = loaded?.inventory === inventoryUuid ? loaded : null
  if (!current) return <p className="text-sm text-muted-foreground">{error || t("settings.inventory.loading")}</p>
  const { admin, printers } = current

  async function reload() {
    try {
      setLoaded(await load())
    } catch {
      setError(t("serverLabelPrinters.loadError"))
    }
  }

  async function save() {
    if (!form) return
    setSaving(true)
    setFormError("")
    try {
      const fields = {
        name: form.name.trim(),
        media: form.media,
        url: form.url.trim(),
        ...(form.secret ? { secret: form.secret } : {}),
        verify_ssl: form.verifySsl,
      }
      if (form.uuid) await serverLabelPrintersApi.update(form.uuid, fields)
      else await serverLabelPrintersApi.create(inventoryUuid, fields)
      setForm(null)
      await reload()
    } catch (reason) {
      setFormError(saveErrorText(t, reason))
    } finally {
      setSaving(false)
    }
  }

  async function removeSecret() {
    if (!form?.uuid) return
    setSaving(true)
    setFormError("")
    try {
      await serverLabelPrintersApi.update(form.uuid, { secret: "" })
      // Only these two: what was typed in the meantime stays.
      setForm((open) => open && { ...open, secret: "", hasSecret: false })
      await reload()
    } catch (reason) {
      setFormError(saveErrorText(t, reason))
    } finally {
      setSaving(false)
    }
  }

  async function remove(printer: Printer) {
    if (!window.confirm(t("serverLabelPrinters.deleteConfirm", { name: printer.name }))) return
    setError("")
    try {
      await serverLabelPrintersApi.remove(printer.uuid)
      await reload()
    } catch {
      setError(t("serverLabelPrinters.saveError"))
    }
  }

  async function test(printer: Printer) {
    setSaving(true)
    setError("")
    setTested(null)
    try {
      setTested({ printer: printer.uuid, result: await serverLabelPrintersApi.test(printer.uuid) })
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("serverLabelPrinters.saveError"))
    } finally {
      setSaving(false)
    }
  }

  const fieldClass = "grid gap-1.5 text-sm font-medium"
  const hintClass = "text-xs font-normal text-muted-foreground"

  return (
    <section className="grid gap-5">
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <p className="text-sm text-muted-foreground">{t("serverLabelPrinters.explanation")}</p>
      {!admin && <p className="text-sm text-muted-foreground">{t("serverLabelPrinters.adminOnly")}</p>}

      {printers.length === 0 && <p className="rounded-lg border p-4 text-sm text-muted-foreground">{t("serverLabelPrinters.noPrinters")}</p>}
      {printers.map((printer) => (
        <div key={printer.uuid} className="grid gap-2 rounded-lg border p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="font-medium">{printer.name}</p>
              <p className="text-sm text-muted-foreground">{mediaName(t, labelOptions, printer.media)}</p>
              {isManaged(printer) && <p className="break-all text-xs text-muted-foreground">{printer.url || t("serverLabelPrinters.urlUnreadable")}</p>}
            </div>
            {isManaged(printer) && (
              <div className="flex flex-wrap gap-2">
                <Button type="button" variant="outline" size="sm" disabled={saving} onClick={() => void test(printer)}><Send /> {t("serverLabelPrinters.test")}</Button>
                <Button type="button" variant="outline" size="sm" disabled={saving} aria-label={t("serverLabelPrinters.edit", { name: printer.name })} onClick={() => { setFormError(""); setForm({ inventory: inventoryUuid, uuid: printer.uuid, name: printer.name, media: printer.media, url: printer.url, secret: "", hasSecret: printer.has_secret, verifySsl: printer.verify_ssl }) }}><Pencil /></Button>
                <Button type="button" variant="outline" size="sm" disabled={saving} aria-label={t("serverLabelPrinters.delete", { name: printer.name })} onClick={() => void remove(printer)}><Trash2 /></Button>
              </div>
            )}
          </div>
          {tested?.printer === printer.uuid && (
            tested.result.problem
              ? <p role="alert" className="text-sm text-destructive">{t("serverLabelPrinters.testFailed")} {problemText(t, tested.result.problem)}</p>
              : <p role="status" className="text-sm text-muted-foreground">{t("serverLabelPrinters.testSent")}</p>
          )}
        </div>
      ))}

      {admin && !form && (
        <div className="flex justify-end">
          <Button type="button" size="lg" className="w-full px-14 sm:w-auto" disabled={!labelOptions} onClick={() => { setFormError(""); setForm({ inventory: inventoryUuid, name: "", media: labelOptions?.default_media ?? "", url: "", secret: "", hasSecret: false, verifySsl: true }) }}>
            <Plus /> {t("serverLabelPrinters.add")}
          </Button>
        </div>
      )}

      {admin && form && (
        <form className="grid gap-4 rounded-lg border p-4" onSubmit={(event) => { event.preventDefault(); void save() }}>
          <h4 className="font-medium">{form.uuid ? t("serverLabelPrinters.change") : t("serverLabelPrinters.add")}</h4>
          <label className={fieldClass}>
            {t("serverLabelPrinters.name")}
            <Input value={form.name} maxLength={100} required onChange={(event) => setForm({ ...form, name: event.target.value })} />
          </label>
          <label className={fieldClass}>
            {t("serverLabelPrinters.media")}
            <select className="h-9 w-full min-w-0 rounded-lg border bg-background px-2 font-normal" value={form.media} onChange={(event) => setForm({ ...form, media: event.target.value })}>
              {/* A size this version doesn't know any more stays visible until another one is chosen. */}
              {!labelOptions?.media.some(({ id }) => id === form.media) && <option value={form.media}>{form.media}</option>}
              {labelOptions?.media.map(({ id }) => <option key={id} value={id}>{mediaName(t, labelOptions, id)}</option>)}
            </select>
            <span className={hintClass}>{t("serverLabelPrinters.mediaHint")}</span>
          </label>
          <label className={fieldClass}>
            {t("serverLabelPrinters.url")}
            <Input type="url" value={form.url} maxLength={500} required placeholder="http://homeassistant.local:8123/api/webhook/…" onChange={(event) => setForm({ ...form, url: event.target.value })} />
            <span className={hintClass}>{t("serverLabelPrinters.urlHint")}</span>
          </label>
          <label className={fieldClass}>
            {t("serverLabelPrinters.secret")}
            <Input type="password" autoComplete="new-password" value={form.secret} maxLength={200} placeholder={form.hasSecret ? t("serverLabelPrinters.secretKept") : ""} onChange={(event) => setForm({ ...form, secret: event.target.value })} />
            <span className={hintClass}>{t("serverLabelPrinters.secretHint")}</span>
          </label>
          <div className="flex items-start justify-between gap-4 text-sm">
            <label htmlFor="printer-verify-ssl">
              <span className="block font-medium">{t("serverLabelPrinters.verifySsl")}</span>
              <span className="block text-xs font-normal text-muted-foreground">{t("serverLabelPrinters.verifySslHint")}</span>
            </label>
            <Switch id="printer-verify-ssl" checked={form.verifySsl} disabled={saving} onCheckedChange={(checked: boolean) => setForm({ ...form, verifySsl: checked })} />
          </div>
          {formError && <p role="alert" className="text-sm text-destructive">{formError}</p>}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={saving || !form.name.trim() || !form.url.trim() || !form.media}>{t("serverLabelPrinters.save")}</Button>
            <Button type="button" variant="outline" disabled={saving} onClick={() => setForm(null)}>{t("serverLabelPrinters.cancel")}</Button>
            {form.uuid && form.hasSecret && <Button type="button" variant="outline" disabled={saving} onClick={() => void removeSecret()}>{t("serverLabelPrinters.removeSecret")}</Button>}
          </div>
        </form>
      )}
    </section>
  )
}
