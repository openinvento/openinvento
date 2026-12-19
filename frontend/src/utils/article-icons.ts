// The icons an article can have, kept apart from the picker so the component file exports only components.
import * as LucideIcons from "lucide-react"
import type { LucideIcon } from "lucide-react"

const iconMap = LucideIcons as unknown as Record<string, LucideIcon>
const nonIconExports = new Set(["Icon", "DynamicIcon"])

export const articleIconOptions = Object.entries(iconMap)
  .filter(([name, icon]) => /^[A-Z]/.test(name) && !nonIconExports.has(name) && typeof icon !== "string")
  .sort(([left], [right]) => left.localeCompare(right))

export function getArticleIcon(name: string | null | undefined): LucideIcon {
  return (name && !nonIconExports.has(name) && iconMap[name]) || LucideIcons.Package
}
