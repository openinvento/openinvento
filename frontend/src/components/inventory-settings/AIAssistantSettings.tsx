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
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}

      <label className={`flex items-center justify-between gap-4 rounded-lg border p-4${!llmProviders.length ? " border-destructive/70 bg-destructive/5" : ""}`}>
        <span>
          <span className="block font-medium">{t("settings.inventory.ai.enable")}</span>
          <span className="text-sm text-muted-foreground">
            {t("settings.inventory.ai.enableDescription")}
          </span>
          {!llmProviders.length && (
            <span id="ai-chat-provider-required" className="block text-xs text-destructive">
              {t("settings.inventory.ai.addProvider")}
            </span>
          )}
        </span>
        <Switch
          checked={settings.enabled}
          disabled={saving || (!settings.enabled && !llmProviders.length)}
          aria-describedby={!llmProviders.length ? "ai-chat-provider-required" : undefined}
          onCheckedChange={(checked) => {
            const provider = llmProviders.find((item) => item.uuid === settings.provider)?.uuid
              ?? llmProviders[0]?.uuid
              ?? null
            void save({ enabled: checked, ...(checked ? { provider } : {}) })
          }}
        />
      </label>

      {settings.enabled && (
        <label className="grid gap-2 text-sm font-medium">
          {t("settings.inventory.ai.provider")}
          <select
            className={`h-9 rounded-md border bg-background px-3 font-normal${!settings.provider ? " border-destructive" : ""}`}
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
          {llmProviders.length > 0 && !settings.provider && (
            <span className="text-xs text-destructive">{t("settings.inventory.ai.providerRequired")}</span>
          )}
        </label>
      )}

      <div className="mt-3 border-t pt-5">
        <h4 className="font-semibold">{t("settings.inventory.ai.quickCreationTitle")}</h4>
        <p className="mt-1 text-sm text-muted-foreground">
          {t("settings.inventory.ai.quickCreationDescription")}
        </p>
      </div>

      <label className={`flex items-center justify-between gap-4 rounded-lg border p-4${!llmProviders.length ? " border-destructive/70 bg-destructive/5" : ""}`}>
        <span>
          <span className="block font-medium">{t("settings.inventory.ai.quickCreationEnable")}</span>
          <span className="text-sm text-muted-foreground">
            {t("settings.inventory.ai.quickCreationEnableDescription")}
          </span>
          {!llmProviders.length && (
            <span id="ai-quick-creation-provider-required" className="block text-xs text-destructive">
              {t("settings.inventory.ai.addProvider")}
            </span>
          )}
        </span>
        <Switch
          checked={settings.quick_creation_enabled}
          disabled={saving || (!settings.quick_creation_enabled && !llmProviders.length)}
          aria-describedby={!llmProviders.length ? "ai-quick-creation-provider-required" : undefined}
          onCheckedChange={(checked) => {
            const provider = llmProviders.find((item) => item.uuid === settings.quick_creation_provider)?.uuid
              ?? llmProviders[0]?.uuid
              ?? null
            void save({
              quick_creation_enabled: checked,
              ...(checked ? { quick_creation_provider: provider } : {}),
            })
          }}
        />
      </label>

      {settings.quick_creation_enabled && (
        <label className="grid gap-2 text-sm font-medium">
          {t("settings.inventory.ai.quickCreationProvider")}
          <select
            className={`h-9 rounded-md border bg-background px-3 font-normal${!settings.quick_creation_provider ? " border-destructive" : ""}`}
            value={settings.quick_creation_provider ?? ""}
            disabled={saving}
            onChange={(event) => {
              const quickCreationProvider = event.target.value || null
              void save({
                quick_creation_provider: quickCreationProvider,
                quick_creation_enabled: quickCreationProvider ? settings.quick_creation_enabled : false,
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
          {llmProviders.length > 0 && !settings.quick_creation_provider && (
            <span className="text-xs text-destructive">
              {t("settings.inventory.ai.quickCreationProviderRequired")}
            </span>
          )}
        </label>
      )}

      {!llmProviders.length && <p className="text-sm text-muted-foreground">{t("settings.inventory.ai.addProvider")}</p>}
    </section>
  )
}
