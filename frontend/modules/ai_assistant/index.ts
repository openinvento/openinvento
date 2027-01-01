import { Bot, Sparkles } from "lucide-react"
import AIChatPage from "@/routes/ai-chat-page"
import AIAssistantSettings from "@/components/inventory-settings/AIAssistantSettings"
import { registerPage, registerSettingPage } from "@/slots/slot-manager"

registerPage({ module: "ai_assistant", path: "ai-chat", component: AIChatPage, titleKey: "sidebar.aiChat", sidebar: { icon: Sparkles } })
registerSettingPage({ module: "ai_assistant", path: "ai-assistant", component: AIAssistantSettings, titleKey: "settings.inventory.ai.title", descriptionKey: "settings.inventory.ai.description", icon: Bot })
