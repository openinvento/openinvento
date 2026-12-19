import { Settings2 } from "lucide-react"
import { useTranslation } from "react-i18next"
import { Button } from "@/components/ui/button"
import { Switch } from "@/components/ui/switch"
import { ResponsivePopover, ResponsivePopoverContent, ResponsivePopoverTrigger } from "@/components/ui/responsive-popover"
import type { InventoryViewMode } from "@/hooks/use-inventory-view-mode"

export function InventoryDisplayOptions({ viewMode, setViewMode, showTags, setShowTags, showStockCount, setShowStockCount }: {
  viewMode: InventoryViewMode
  setViewMode: (mode: InventoryViewMode) => void
  showTags: boolean
  setShowTags: (show: boolean) => void
  showStockCount: boolean
  setShowStockCount: (show: boolean) => void
}) {
  const { t } = useTranslation()
  return (
    <ResponsivePopover>
      <ResponsivePopoverTrigger render={<Button type="button" variant="outline" size="icon" aria-label={t("inventory.displayOptions.title")} title={t("inventory.displayOptions.title")}><Settings2 /></Button>} />
      <ResponsivePopoverContent align="end" className="w-72 p-4" title={t("inventory.displayOptions.title")}>
        <div className="grid gap-4 pt-3">
          <label className="flex cursor-pointer items-center justify-between gap-4 text-sm">
            <span className="font-medium">{t("inventory.displayOptions.showTags")}</span>
            <Switch checked={showTags} onCheckedChange={setShowTags} aria-label={t("inventory.displayOptions.showTags")} />
          </label>
          <label className="flex cursor-pointer items-center justify-between gap-4 text-sm">
            <span className="font-medium">{t("inventory.displayOptions.showStockCount")}</span>
            <Switch checked={showStockCount} onCheckedChange={setShowStockCount} aria-label={t("inventory.displayOptions.showStockCount")} />
          </label>
          <div className="grid gap-1 border-t pt-3">
            <p className="text-xs font-medium text-muted-foreground">{t("inventory.view.label")}</p>
            {(["grid", "list", "compact"] as const).map((mode) => (
              <button key={mode} type="button" onClick={() => setViewMode(mode)} aria-pressed={viewMode === mode} className={`rounded-md px-2 py-1.5 text-left text-sm ${viewMode === mode ? "bg-secondary font-medium" : "hover:bg-muted"}`}>
                {t(`inventory.view.${mode}`)}
              </button>
            ))}
          </div>
        </div>
      </ResponsivePopoverContent>
    </ResponsivePopover>
  )
}
