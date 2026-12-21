import { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { aiAssistantApi, type AIAssistantSettingsData } from "../../../modules/ai_assistant/api"
import { inventoryApi } from "@/utils/api/inventory"
import { Switch } from "@/components/ui/switch"

export default function AIAssistantSettings({ inventoryUuid }: { inventoryUuid: string }) {
  const { t } = useTranslation()
  const [settings, setSettings] = useState<AIAssistantSettingsData | null>(null)
  const [providers, setProviders] = useState<
    Awaited<ReturnType<typeof inventoryApi.listThirdPartyProviders>>
  >([])
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const llmProviders = providers.filter((provider) => provider.type === "llm")

  useEffect(() => {
    let active = true
    void Promise.all([
      aiAssistantApi.getSettings(inventoryUuid),
      inventoryApi.listThirdPartyProviders(inventoryUuid),
    ])
      .then(([nextSettings, nextProviders]) => {
        if (active) {
          setSettings(nextSettings)
          setProviders(nextProviders)
        }
      })
      .catch((reason: unknown) => {
        if (active) {
          setError(
            reason instanceof Error
              ? reason.message
              : t("settings.inventory.loadError"),
          )
        }
      })

    return () => {
      active = false
    }
  }, [inventoryUuid, t])

  async function save(changes: Partial<AIAssistantSettingsData>) {
    if (!settings || saving) return
    setSaving(true)
    setError("")

    try {
      setSettings(await aiAssistantApi.updateSettings(inventoryUuid, changes))
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : t("settings.inventory.saveError"),
      )
    } finally {
      setSaving(false)
    }
  }

  if (!settings) {
    return (
      <p className="text-sm text-muted-foreground">
        {error || t("settings.inventory.loading")}
      </p>
    )
  }

  return (
    <section className="grid max-w-2xl gap-5">
      <div>
        <h3 className="text-xl font-semibold">{t("settings.inventory.ai.title")}</h3>
        <p className="mt-1 text-sm text-muted-foreground">
          {t("settings.inventory.ai.description")}
        </p>
      </div>

      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}

      <label className="flex items-center justify-between gap-4 rounded-lg border p-4">
        <span>
          <span className="block font-medium">{t("settings.inventory.ai.enable")}</span>
          <span className="text-sm text-muted-foreground">
            {t("settings.inventory.ai.enableDescription")}
          </span>
        </span>
        <Switch
          checked={settings.enabled}
          disabled={saving || !llmProviders.length || !settings.provider}
          onCheckedChange={(checked) => void save({ enabled: checked })}
        />
      </label>

      <label className="grid gap-2 text-sm font-medium">
        {t("settings.inventory.ai.provider")}
        <select
          className="h-9 rounded-md border bg-background px-3 font-normal"
          value={settings.provider ?? ""}
          disabled={saving}
          onChange={(event) => {
            const provider = event.target.value || null
            void save({
              provider,
              enabled: provider ? settings.enabled : false,
            })
          }}
        >
          <option value="">{t("settings.inventory.ai.chooseProvider")}</option>
          {llmProviders.map((provider) => (
            <option key={provider.uuid} value={provider.uuid}>
              {provider.name} · {provider.model_name}
            </option>
          ))}
        </select>
      </label>

      {!llmProviders.length && (
        <p className="text-sm text-muted-foreground">
          {t("settings.inventory.ai.addProvider")}
        </p>
      )}
    </section>
  )
}
