import { useEffect, useState } from "react"
import { AI_ASSISTANT_SETTINGS_CHANGED_EVENT, aiAssistantApi } from "./api"

export function useAIAssistantEnabled(inventoryUuid?: string) {
  const [enabled, setEnabled] = useState(false)

  useEffect(() => {
    let active = true

    const loadSettings = async () => {
      if (!inventoryUuid) {
        setEnabled(false)
        return
      }

      try {
        const settings = await aiAssistantApi.getSettings(inventoryUuid)
        if (active) setEnabled(settings.enabled && Boolean(settings.provider))
      } catch {
        if (active) setEnabled(false)
      }
    }

    void loadSettings()
    window.addEventListener(AI_ASSISTANT_SETTINGS_CHANGED_EVENT, loadSettings)

    return () => {
      active = false
      window.removeEventListener(AI_ASSISTANT_SETTINGS_CHANGED_EVENT, loadSettings)
    }
  }, [inventoryUuid])

  return enabled
}
