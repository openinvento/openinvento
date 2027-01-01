import { LayoutGrid, List } from "lucide-react"
import { useTranslation } from "react-i18next"
import { Button } from "@/components/ui/button"
import type { InventoryViewMode } from "@/hooks/use-inventory-view-mode"


export function InventoryViewToggle({
  viewMode,
  setViewMode,
}: {
  viewMode: InventoryViewMode
  setViewMode: (mode: InventoryViewMode) => void
}) {
  const { t } = useTranslation()
  return (
    <div className="flex items-center gap-1" role="group" aria-label={t("inventory.view.label")}>
      <Button type="button" variant={viewMode === "grid" ? "secondary" : "ghost"} size="icon" title={t("inventory.view.grid")} aria-label={t("inventory.view.grid")} aria-pressed={viewMode === "grid"} onClick={() => setViewMode("grid")}>
        <LayoutGrid />
      </Button>
      <Button type="button" variant={viewMode === "list" ? "secondary" : "ghost"} size="icon" title={t("inventory.view.list")} aria-label={t("inventory.view.list")} aria-pressed={viewMode === "list"} onClick={() => setViewMode("list")}>
        <List />
      </Button>
    </div>
  )
}
