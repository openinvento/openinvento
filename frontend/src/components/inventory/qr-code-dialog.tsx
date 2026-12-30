import { useEffect, useState } from "react"
import { Printer } from "lucide-react"
import { useTranslation } from "react-i18next"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { inventoryApi, type EntryQrCode, type InventoryEntry } from "@/utils/api/inventory"
import { codeErrorMessage } from "@/utils/code-errors"

/** The QR code of the entry's labels, large enough to scan it from the screen, with a sheet to print it. */
export function QrCodeDialog({ entry, onClose }: { entry: InventoryEntry; onClose: () => void }) {
  const { t } = useTranslation()
  const [qrCode, setQrCode] = useState<EntryQrCode | null>(null)
  const [printing, setPrinting] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => {
    let active = true
    inventoryApi.getQrCode(entry.uuid)
      .then((loaded) => { if (active) setQrCode(loaded) })
      .catch((reason: unknown) => { if (active) setError(codeErrorMessage(t, reason, t("entryActions.qrCodeError"))) })
    return () => { active = false }
  }, [entry.uuid, t])

  async function print() {
    setError("")
    setPrinting(true)
    try {
      const pdf = await inventoryApi.generateCodesPdf({ uuids: [entry.uuid], code_type: "qr", size: "a4", layout: "vertical", error_correction: "M", content: "label_code", name: true })
      const url = URL.createObjectURL(pdf)
      window.open(url, "_blank", "noopener,noreferrer")
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (reason) {
      setError(codeErrorMessage(t, reason, t("manageCodes.errors.generate")))
    } finally {
      setPrinting(false)
    }
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open) onClose() }}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="pr-8 wrap-anywhere">{entry.name}</DialogTitle>
          <DialogDescription>{t("entryActions.qrCodeHint")}</DialogDescription>
        </DialogHeader>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        {/* White in dark mode too: scanners need dark on light. The square keeps its place while the code loads. */}
        <div className="mx-auto aspect-square w-full max-w-72 rounded-lg border bg-white p-2">
          {qrCode && <img src={`data:image/svg+xml,${encodeURIComponent(qrCode.svg)}`} alt={t("entryActions.qrCodeAlt", { name: entry.name })} className="size-full" />}
        </div>
        <div className="text-center">
          <p className="min-h-7 font-mono text-lg">{qrCode?.code}</p>
          <p className="text-muted-foreground">{t("navActions.identifier")}: {entry.identifier}</p>
        </div>
        <Button type="button" variant="outline" onClick={() => void print()} disabled={printing}>
          <Printer /> {t("entryActions.printQrCode")}
        </Button>
      </DialogContent>
    </Dialog>
  )
}
