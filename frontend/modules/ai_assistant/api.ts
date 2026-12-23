import { fetchData, patchData, postData } from "@/utils/api/base"

export type LLMChatMessage = { role: "user" | "assistant"; content: string }
export type AIAssistantEntry = {
  uuid: string
  identifier: string
  name: string
  type: "area" | "shelf" | "box" | "article"
  parent: string | null
  image: string | null
  icon: string | null
  quantity: number
}
export type AIAssistantSettingsData = {
  enabled: boolean
  provider: string | null
  quick_creation_enabled: boolean
  quick_creation_provider: string | null
}
export type AIQuickCreationResult = {
  name: string
  description: string
  quantity: number
  category_uuid: string | null
  custom_fields: Record<string, string | number | boolean>
}

export const AI_ASSISTANT_SETTINGS_CHANGED_EVENT = "openinvento:ai-assistant-settings-changed"

export const aiAssistantApi = {
  chat: (inventory: string, provider: string, message: string, messages: LLMChatMessage[]) =>
    postData<{ reply: string; entries: AIAssistantEntry[] }>("/api/ai_assistant/chat/", { inventory, provider, message, messages }),
  quickCreate: (inventory: string, prompt: string) =>
    postData<AIQuickCreationResult>("/api/ai_assistant/quick-creation/", { inventory, prompt }),
  getSettings: (inventory: string) =>
    fetchData<AIAssistantSettingsData>(`/api/ai_assistant/inventories/${inventory}/settings/`),
  updateSettings: async (inventory: string, changes: Partial<AIAssistantSettingsData>) => {
    const updated = await patchData<AIAssistantSettingsData>(
      `/api/ai_assistant/inventories/${inventory}/settings/`,
      changes,
    )
    window.dispatchEvent(new CustomEvent(AI_ASSISTANT_SETTINGS_CHANGED_EVENT, { detail: { inventory } }))
    return updated
  },
}
