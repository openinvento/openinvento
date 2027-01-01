import { useEffect, useRef, useState, type ReactNode } from "react"
import { ClipboardList, Hash, MoreHorizontal, Pencil, Printer, QrCode, Trash2, type LucideIcon } from "lucide-react"
import { useTranslation } from "react-i18next"

import { PrintContentsDialog } from "@/components/inventory/codes/print-contents-dialog"
import { PrintLabelDialog } from "@/components/inventory/codes/print-label-dialog"
import { QrCodeDialog } from "@/components/inventory/codes/qr-code-dialog"
import { Button } from "@/components/ui/button"
import { ResponsivePopover, ResponsivePopoverContent, ResponsivePopoverTrigger } from "@/components/ui/responsive-popover"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { useModulesUsing } from "@/hooks/use-modules-using"
import { useTouchLayout } from "@/hooks/use-touch-layout"
import { getEntryActionRegistrations } from "@/slots/slot-manager"
import type { InventoryEntry } from "@/utils/api/inventory"

type EntryAction = { key: string; label: string; icon: LucideIcon; onSelect: () => void }

type Props = {
  entry: InventoryEntry
  /** Without it the page has no edit button, like the article page, which is a form itself. */
  edit?: { label: string; onSelect: () => void }
  onEditIdentifier?: () => void
  onDelete: () => void
}

/**
 * The actions of an entry as icons, in the same order on every page: QR code, label, contents (not for articles),
 * edit, modules, identifier.
 * With a mouse they have tooltips, and "Delete" stands apart. On a phone or tablet the last button lists every
 * action by its name, also "Delete" and those that don't fit in the row.
 */
export function EntryActionBar({ entry, edit, onEditIdentifier, onDelete }: Props) {
  const { t } = useTranslation()
  const touch = useTouchLayout()
  // The key of the action whose dialog is open.
  const [opened, setOpened] = useState<string | null>(null)
  const enabledModules = useModulesUsing("entry-actions")
  const moduleActions = getEntryActionRegistrations(entry.type)
    .filter(({ module }) => enabledModules.includes(module))
    .map((action) => ({ ...action, key: `${action.module}:${action.name}` }))

  const actions: EntryAction[] = [
    { key: "qr-code", label: t("entryActions.showQrCode"), icon: QrCode, onSelect: () => setOpened("qr-code") },
    { key: "label", label: t("entryActions.printLabel"), icon: Printer, onSelect: () => setOpened("label") },
    ...(entry.type !== "article" ? [{ key: "contents", label: t("printContents.action"), icon: ClipboardList, onSelect: () => setOpened("contents") }] : []),
    ...(edit ? [{ key: "edit", label: edit.label, icon: Pencil, onSelect: edit.onSelect }] : []),
    ...moduleActions.map(({ key, labelKey, icon }) => ({ key, label: t(labelKey), icon, onSelect: () => setOpened(key) })),
    ...(onEditIdentifier ? [{ key: "identifier", label: t("navActions.editIdentifier"), icon: Hash, onSelect: onEditIdentifier }] : []),
  ]
  const deletion: EntryAction = { key: "delete", label: t("navActions.delete"), icon: Trash2, onSelect: onDelete }

  const ModuleDialog = moduleActions.find(({ key }) => key === opened)?.component
  const close = () => setOpened(null)

  return (
    <>
      {touch ? <TouchRow actions={actions} deletion={deletion} /> : (
        <div role="group" aria-label={t("entryActions.title")} className="flex flex-wrap items-center gap-2">
          {actions.map((action) => <ActionIcon key={action.key} action={action} />)}
          <ActionDivider />
          <ActionIcon action={deletion} destructive />
        </div>
      )}
      {opened === "qr-code" && <QrCodeDialog entry={entry} onClose={close} />}
      {opened === "label" && <PrintLabelDialog entry={entry} onClose={close} />}
      {opened === "contents" && <PrintContentsDialog entry={entry} onClose={close} />}
      {ModuleDialog && <ModuleDialog entryUuid={entry.uuid} entryType={entry.type} inventoryUuid={entry.inventory} onClose={close} />}
    </>
  )
}

function ActionIcon({ action, destructive, large }: { action: EntryAction; destructive?: boolean; large?: boolean }) {
  const Icon = action.icon
  return (
    <Tooltip>
      <TooltipTrigger render={
        <Button type="button" variant={destructive ? "destructive" : "outline"} size="icon" className={large ? "size-11" : undefined} aria-label={action.label} onClick={action.onSelect}>
          <Icon className={large ? "size-5" : undefined} />
        </Button>
      } />
      <TooltipContent side="bottom">{action.label}</TooltipContent>
    </Tooltip>
  )
}

function ActionDivider() {
  return <span aria-hidden className="mx-1 h-5 w-px shrink-0 bg-border" />
}

// Of a button in the row (size-11) and the space between two (gap-2), in px.
const TOUCH_BUTTON = 44
const TOUCH_GAP = 8

function TouchRow({ actions, deletion }: { actions: EntryAction[]; deletion: EntryAction }) {
  const { t } = useTranslation()
  const [listOpen, setListOpen] = useState(false)
  const row = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    if (!row.current) return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(row.current)
    return () => observer.disconnect()
  }, [])
  // One place is for the list, which has every action.
  const places = Math.max(Math.floor((width + TOUCH_GAP) / (TOUCH_BUTTON + TOUCH_GAP)) - 1, 0)

  const listItem = ({ key, label, icon: Icon, onSelect }: EntryAction, className = "") => (
    <Button key={key} type="button" variant="ghost" className={`h-12 w-full justify-start gap-4 px-2 text-base ${className}`} onClick={() => { setListOpen(false); onSelect() }}>
      <Icon className="size-5" /> {label}
    </Button>
  )

  return (
    <div ref={row} role="group" aria-label={t("entryActions.title")} className="flex min-w-0 flex-1 gap-2">
      {actions.slice(0, places).map((action) => <ActionIcon key={action.key} action={action} large />)}
      <ResponsivePopover open={listOpen} onOpenChange={setListOpen}>
        <ResponsivePopoverTrigger render={
          <Button type="button" variant="outline" size="icon" className="size-11" aria-label={t("entryActions.all")}><MoreHorizontal className="size-5" /></Button>
        } />
        <ResponsivePopoverContent align="start" title={t("entryActions.title")}>
          <div className="grid">
            {actions.map((action) => listItem(action))}
            <div className="mt-2 border-t pt-2">{listItem(deletion, "text-destructive hover:text-destructive")}</div>
          </div>
        </ResponsivePopoverContent>
      </ResponsivePopover>
    </div>
  )
}

/**
 * The header of a page that lists what is in an entry. `view` and `create` belong to the list: with a mouse they
 * stand before the actions of the entry, on a phone or tablet in a row of their own above the list.
 */
export function EntryListHeader({ children, actions, view, create }: { children: ReactNode; actions: ReactNode; view: ReactNode; create: ReactNode }) {
  const touch = useTouchLayout()
  if (touch) return (
    <div className="mb-8 grid gap-4">
      <div className="min-w-0 wrap-anywhere">{children}</div>
      <div className="flex">{actions}</div>
      <div className="flex flex-wrap items-center gap-2 border-t pt-4">
        {view}
        <div className="ml-auto flex gap-2">{create}</div>
      </div>
    </div>
  )
  return (
    <div className="mb-8 flex flex-col gap-4 xl:flex-row xl:items-start xl:justify-between">
      <div className="min-w-0 wrap-anywhere">{children}</div>
      <div className="flex flex-wrap items-center gap-2 xl:shrink-0">
        {view}
        {create}
        <ActionDivider />
        {actions}
      </div>
    </div>
  )
}
