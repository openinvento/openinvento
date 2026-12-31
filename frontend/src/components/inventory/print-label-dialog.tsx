import { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"

import LabelPrinterPanel, { type LabelSettings } from "@/components/inventory/LabelPrinterPanel"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { useSelectedInventory } from "@/hooks/use-selected-inventory"
import { inventoryApi, type InventoryEntry, type LabelCodeGrouping, type LabelOptions, type QrCodeSettings } from "@/utils/api/inventory"
import { codeErrorMessage } from "@/utils/code-errors"

/** The label options of the code page for one entry: to print it on a printer of a module, or to download it. */
export function PrintLabelDialog({ entry, onClose }: { entry: InventoryEntry; onClose: () => void }) {
  const { t } = useTranslation()
  const { inventories } = useSelectedInventory()
  const defaultGrouping = inventories.find(({ uuid }) => uuid === entry.inventory)?.label_code_grouping ?? "4-4"
  const [labelOptions, setLabelOptions] = useState<LabelOptions | null>(null)
  const [qrSettings, setQrSettings] = useState<QrCodeSettings | null>(null)
  const [settings, setSettings] = useState<LabelSettings>({ mediaId: "", layout: "large", printName: false })
  const [grouping, setGrouping] = useState<LabelCodeGrouping | undefined>()
  const [selectedIds] = useState(() => new Set([entry.uuid]))
  // Printing creates the label code of an entry that has none yet.
  const [labelCode, setLabelCode] = useState(entry.label_code)
  const [isGenerating, setIsGenerating] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => {
    let active = true
    inventoryApi.getLabelPrinterOptions()
      .then((options) => { if (active) setLabelOptions(options) })
      .catch((reason: unknown) => { if (active) setError(codeErrorMessage(t, reason, t("manageCodes.errors.label"))) })
    // Only for the hint about the address in the code, so a failure just leaves it out.
    inventoryApi.getQrCodeSettings().then((loaded) => { if (active) setQrSettings(loaded) }).catch(() => {})
    return () => { active = false }
  }, [t])

  function reloadLabelCode() {
    // Only for the preview, which shows a sample code until the entry has one.
    void inventoryApi.getEntry<InventoryEntry>(entry.uuid).then((loaded) => setLabelCode(loaded?.label_code)).catch(() => {})
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open) onClose() }}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{t("entryActions.printLabel")}</DialogTitle>
          <DialogDescription className="wrap-anywhere">{entry.name}</DialogDescription>
        </DialogHeader>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        {labelOptions && (
          <div className="grid min-w-0 gap-4">
            <LabelPrinterPanel
              settings={settings}
              onSettingsChange={setSettings}
              labelOptions={labelOptions}
              selectedIds={selectedIds}
              inventoryUuid={entry.inventory}
              previewItem={{ ...entry, label_code: labelCode }}
              content="label_code"
              grouping={grouping ?? defaultGrouping}
              selectedGrouping={grouping}
              defaultGrouping={defaultGrouping}
              onGroupingChange={setGrouping}
              qrSettings={qrSettings}
              isGenerating={isGenerating}
              onGeneratingChange={setIsGenerating}
              onError={setError}
              onCodesCreated={reloadLabelCode}
            />
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}
