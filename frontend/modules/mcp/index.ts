import { Network } from "lucide-react"
import MCPSettings from "@/components/inventory-settings/MCPSettings"
import { registerSettingPage } from "@/slots/slot-manager"

registerSettingPage({ module: "mcp", path: "mcp", component: MCPSettings, titleKey: "settings.inventory.mcp.title", descriptionKey: "settings.inventory.mcp.description", icon: Network })
