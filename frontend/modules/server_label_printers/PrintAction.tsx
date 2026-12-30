import { useEffect, useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import { PrinterIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { useLabelPrinterOptions } from "@/hooks/use-label-printer-options"
import type { PrintActionProps } from "@/slots/slot-manager"
import { codeErrorMessage } from "@/utils/code-errors"

import { serverLabelPrintersApi, type Printer, type PrintOrder, type PrintResult } from "./api"
import { mediaName, problemText } from "./messages"

// The printer used last on this device, for each inventory.
const storageKey = (inventory: string) => `openinvento:server-label-printers:${inventory}`

function lastPrinter(inventory: string) {
  try {
    return localStorage.getItem(storageKey(inventory))
  } catch {
    return null
  }
}

function rememberPrinter(inventory: string, printer: string) {
  try {
    localStorage.setItem(storageKey(inventory), printer)
  } catch {
    // Private windows may refuse it. Then the first printer is chosen the next time.
  }
}

// What was sent where, so the rest of a job that stopped goes to the same printer with the same options.
type Outcome = { printer: Printer; order: PrintOrder; result: PrintResult }

/** Above the label download on the code page: sends the selected labels to a printer of the inventory. */
export default function PrintAction({ entryUuids, inventoryUuid, options, onMediaChange, onPrinted }: PrintActionProps) {
  const { t } = useTranslation()
  const labelOptions = useLabelPrinterOptions()
  const [loaded, setLoaded] = useState<{ inventory: string; printers: Printer[] } | null>(null)
  const [chosen, setChosen] = useState<{ inventory: string; printer: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [outcome, setOutcome] = useState<Outcome | null>(null)
  const [error, setError] = useState("")

  useEffect(() => {
    let active = true
    serverLabelPrintersApi.printers(inventoryUuid)
      .then(({ printers }) => { if (active) setLoaded({ inventory: inventoryUuid, printers }) })
      // Without the list there is no button. The download still works.
      .catch(() => { if (active) setLoaded(null) })
    return () => { active = false }
  }, [inventoryUuid])

  const printers = loaded?.inventory === inventoryUuid ? loaded.printers : []
  const wanted = chosen?.inventory === inventoryUuid ? chosen.printer : lastPrinter(inventoryUuid)
  // A printer that is gone is replaced by the first one.
  const printer = printers.find(({ uuid }) => uuid === wanted) ?? printers[0]

  // A printer has one label size in it. When a printer is chosen, the page shows that size, so the
  // layouts and the preview are the ones of the label that comes out. Once for each printer: after
  // that the size can still be changed on the page, to download a label for another tape.
  const applied = useRef("")
  useEffect(() => {
    if (!printer) return
    const key = `${printer.uuid}|${printer.media}`
    if (applied.current === key) return
    applied.current = key
    if (printer.media !== options.media) onMediaChange(printer.media)
  })

  if (!printer) return null
  const sizeFits = printer.media === options.media

  async function print(target: Printer, order: PrintOrder) {
    if (order.uuids.length === 0) return
    setBusy(true)
    setError("")
    setOutcome(null)
    try {
      setOutcome({ printer: target, order, result: await serverLabelPrintersApi.print(target.uuid, order) })
    } catch (reason) {
      setError(codeErrorMessage(t, reason, t("serverLabelPrinters.printError")))
    } finally {
      setBusy(false)
      // Label codes are created before anything is sent, so the page loads them after a failure too.
      onPrinted()
    }
  }

  const remaining = outcome?.result.problem ? outcome.order.uuids.slice(outcome.result.sent) : []

  return (
    <div className="grid gap-2 rounded-lg border p-3">
      {printers.length > 1 && (
        <label className="grid gap-1.5 text-sm font-medium">
          {t("serverLabelPrinters.printer")}
          <select
            className="h-9 w-full min-w-0 rounded-lg border bg-background px-2"
            value={printer.uuid}
            onChange={(event) => { setChosen({ inventory: inventoryUuid, printer: event.target.value }); rememberPrinter(inventoryUuid, event.target.value) }}
          >
            {printers.map(({ uuid, name }) => <option key={uuid} value={uuid}>{name}</option>)}
          </select>
        </label>
      )}
      {sizeFits ? (
        <Button type="button" onClick={() => { rememberPrinter(inventoryUuid, printer.uuid); void print(printer, { uuids: entryUuids, layout: options.layout, name: options.name, content: options.content, grouping: options.grouping }) }} disabled={busy || entryUuids.length === 0}>
          <PrinterIcon /> {t("serverLabelPrinters.printOn", { printer: printer.name })}
        </Button>
      ) : (
        <>
          <p className="text-xs text-muted-foreground">{t("serverLabelPrinters.sizeDiffers", { printer: printer.name, size: mediaName(t, labelOptions, printer.media) })}</p>
          <Button type="button" variant="outline" onClick={() => onMediaChange(printer.media)}>
            {t("serverLabelPrinters.useSize")}
          </Button>
        </>
      )}
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {outcome && !outcome.result.problem && (
        <p role="status" className="text-sm text-muted-foreground">{t("serverLabelPrinters.sent", { sent: outcome.result.sent, printer: outcome.printer.name })}</p>
      )}
      {outcome?.result.problem && (
        <div role="alert" className="grid gap-2 text-sm text-destructive">
          <p>{t("serverLabelPrinters.sentSome", { sent: outcome.result.sent, total: outcome.result.total, printer: outcome.printer.name })} {problemText(t, outcome.result.problem)}</p>
          {remaining.length > 0 && (
            <Button type="button" variant="outline" size="sm" className="w-fit" onClick={() => void print(outcome.printer, { ...outcome.order, uuids: remaining })} disabled={busy}>
              {t("serverLabelPrinters.sendRemaining", { remaining: remaining.length })}
            </Button>
          )}
        </div>
      )}
    </div>
  )
}
