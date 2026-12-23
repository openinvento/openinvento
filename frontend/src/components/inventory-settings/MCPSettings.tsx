import { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { inventoryApi, type MCPSettingsData, type MCPToken } from "@/utils/api/inventory"
import { Switch } from "@/components/ui/switch"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

export default function MCPSettings({ inventoryUuid }: { inventoryUuid: string }) {
  const { t } = useTranslation()
  const [settings, setSettings] = useState<MCPSettingsData | null>(null)
  const [tokens, setTokens] = useState<MCPToken[]>([])
  const [newToken, setNewToken] = useState<MCPToken | null>(null)
  const [name, setName] = useState("")
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    let active = true
    void Promise.all([
      inventoryApi.getMCPSettings(inventoryUuid),
      inventoryApi.getMCPTokens(inventoryUuid),
    ])
      .then(([value, list]) => {
        if (active) {
          setSettings(value)
          setTokens(list)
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

  async function toggle(enabled: boolean) {
    if (saving) return
    setSaving(true)
    setError("")

    try {
      setSettings(await inventoryApi.updateMCPSettings(inventoryUuid, { enabled }))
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

  async function createToken() {
    setSaving(true)
    setError("")

    try {
      const token = await inventoryApi.createMCPToken(inventoryUuid, name.trim())
      setNewToken(token)
      setTokens((items) => [...items, token])
      setName("")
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

  async function revoke(id: number) {
    setSaving(true)
    setError("")

    try {
      await inventoryApi.deleteMCPToken(inventoryUuid, id)
      setTokens((items) => items.filter((token) => token.id !== id))
      setNewToken((token) => (token?.id === id ? null : token))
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

      <label className="flex items-center justify-between gap-4 rounded-lg border p-4">
        <span>
          <span className="block font-medium">
            {t("settings.inventory.mcp.enable")}
          </span>
          <span className="text-sm text-muted-foreground">
            {t("settings.inventory.mcp.enableDescription")}
          </span>
        </span>
        <Switch
          checked={settings.enabled}
          disabled={saving}
          onCheckedChange={(enabled) => void toggle(enabled)}
        />
      </label>

      <div className="grid gap-3 rounded-lg border p-4">
        <h4 className="font-medium">MCP connection</h4>
        <code className="break-all text-sm">
          {`${window.location.origin}/api/mcp/server`}
        </code>
        <p className="text-sm text-muted-foreground">
          Use a bearer token for this inventory. Keep tokens secret; they are
          shown only once.
        </p>

        {newToken?.token && (
          <div className="grid gap-1">
            <strong className="text-sm">Copy this token now</strong>
            <code className="break-all rounded bg-muted p-2 text-sm">
              {newToken.token}
            </code>
          </div>
        )}

        <div className="flex gap-2">
          <Input
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Token name"
            maxLength={100}
          />
          <Button
            disabled={saving || !name.trim()}
            onClick={() => void createToken()}
          >
            Create token
          </Button>
        </div>

        {tokens.map((token) => (
          <div
            key={token.id}
            className="flex items-center justify-between gap-3 border-t pt-3"
          >
            <span className="text-sm">
              {token.name} <code>{token.prefix}…</code>
            </span>
            <Button
              variant="outline"
              size="sm"
              disabled={saving}
              onClick={() => void revoke(token.id)}
            >
              Revoke
            </Button>
          </div>
        ))}
      </div>
    </section>
  )
}
