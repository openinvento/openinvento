import { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { inventoryApi, type MCPSettingsData } from "@/utils/api/inventory"
import { Switch } from "@/components/ui/switch"

export default function MCPSettings({ inventoryUuid }: { inventoryUuid: string }) {
  const { t } = useTranslation()
  const [settings, setSettings] = useState<MCPSettingsData | null>(null)
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  useEffect(() => {
    let active = true
    void inventoryApi.getMCPSettings(inventoryUuid).then((value) => { if (active) setSettings(value) }).catch((reason: unknown) => { if (active) setError(reason instanceof Error ? reason.message : t("settings.inventory.loadError")) })
    return () => { active = false }
  }, [inventoryUuid, t])
  async function toggle(enabled: boolean) {
    if (saving) return
    setSaving(true); setError("")
    try { setSettings(await inventoryApi.updateMCPSettings(inventoryUuid, { enabled })) }
    catch (reason) { setError(reason instanceof Error ? reason.message : t("settings.inventory.saveError")) }
    finally { setSaving(false) }
  }
  if (!settings) return <p className="text-sm text-muted-foreground">{error || t("settings.inventory.loading")}</p>
  
  return <section className="grid max-w-2xl gap-5">
    <div><h3 className="text-xl font-semibold">{t("settings.inventory.mcp.title")}</h3><p className="mt-1 text-sm text-muted-foreground">{t("settings.inventory.mcp.description")}</p></div>
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    <label className="flex items-center justify-between gap-4 rounded-lg border p-4"><span><span className="block font-medium">{t("settings.inventory.mcp.enable")}</span><span className="text-sm text-muted-foreground">{t("settings.inventory.mcp.enableDescription")}</span></span><Switch checked={settings.enabled} disabled={saving} onCheckedChange={(enabled) => void toggle(enabled)}/></label>
  </section>
}
