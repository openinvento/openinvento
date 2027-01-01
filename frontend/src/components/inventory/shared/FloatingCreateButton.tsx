import { useEffect, useRef, useState } from "react"
import { Link } from "react-router"
import { useTranslation } from "react-i18next"
import { Barcode, FilePlus2, Plus, Sparkles, X } from "lucide-react"
import { useIsMobile } from "@/hooks/use-mobile"

type InventoryQuickActionsProps = {
  articleTo: string
  areaId?: string | undefined,
  boxId?: string | undefined,
  containerClassName?: string
  buttonClassName?: string
  desktopOnly?: boolean
}

export function FloatingCreateButton({
  articleTo,
  areaId,
  boxId,
  containerClassName = "fixed bottom-6 right-6 z-50 sm:bottom-8 sm:right-8",
  buttonClassName = "",
  desktopOnly = false,
}: InventoryQuickActionsProps) {
  const { t } = useTranslation()
  const isMobile = useIsMobile()
  const [open, setOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false)
    }
    window.addEventListener("keydown", closeOnEscape)
    return () => window.removeEventListener("keydown", closeOnEscape)
  }, [open])

  useEffect(() => {
    if (!open) return
    const closeOnOutsideClick = (event: PointerEvent) => {
      if (event.target instanceof Node && !menuRef.current?.contains(event.target)) {
        setOpen(false)
      }
    }
    document.addEventListener("pointerdown", closeOnOutsideClick)
    return () => document.removeEventListener("pointerdown", closeOnOutsideClick)
  }, [open])

  const importQuery = new URLSearchParams()
  if (areaId) importQuery.set("area", areaId)
  if (boxId) importQuery.set("box", boxId)
  const importSuffix = importQuery.size ? `?${importQuery}` : ""

  if (desktopOnly && isMobile) return null

  return (
    <div
      data-floating-create-button
      className={containerClassName}
      onPointerDown={(event) => event.stopPropagation()}
      onClick={(event) => event.stopPropagation()}
      onContextMenu={(event) => event.stopPropagation()}
      onTouchStart={(event) => event.stopPropagation()}
    >
      {open && <>
        <button
          type="button"
          aria-label={t("quickActions.close")}
          className="fixed inset-0 z-[-1] cursor-default"
          onClick={() => setOpen(false)}
        />
        <div ref={menuRef} role="menu" aria-label={t("quickActions.title")} className="absolute right-0 bottom-full mb-3 w-[min(19rem,calc(100vw-2rem))] overflow-hidden rounded-2xl border bg-popover p-2 text-popover-foreground shadow-2xl ring-1 ring-foreground/10">
          <div className="px-3 pb-2 pt-1 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            {t("quickActions.title")}
          </div>
          <Link role="menuitem" to={`/app/magic-article-import${importSuffix}`} onClick={() => setOpen(false)} className="flex min-w-0 items-center gap-3 rounded-xl px-3 py-3 text-sm font-medium transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary/10 text-primary"><Sparkles className="size-4" /></span>
            <span className="min-w-0 truncate">{t("quickActions.magicImport")}</span>
          </Link>
          <Link role="menuitem" to={`/app/barcode-article-import${importSuffix}`} onClick={() => setOpen(false)} className="flex min-w-0 items-center gap-3 rounded-xl px-3 py-3 text-sm font-medium transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary/10 text-primary"><Barcode className="size-4" /></span>
            <span className="min-w-0 truncate">{t("quickActions.createArticleFromBarcode")}</span>
          </Link>
          <Link role="menuitem" to={articleTo} onClick={() => setOpen(false)} className="flex min-w-0 items-center gap-3 rounded-xl px-3 py-3 text-sm font-medium transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary/10 text-primary"><FilePlus2 className="size-4" /></span>
            <span className="min-w-0 truncate">{t("quickActions.createArticle")}</span>
          </Link>
        </div>
      </>}
      <button
        type="button"
        aria-label={open ? t("quickActions.close") : t("quickActions.open")}
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        className={`flex size-14 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-xl transition-transform duration-200 hover:scale-105 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 motion-reduce:transition-none ${buttonClassName}`}
      >
        {open ? <X className="size-6" /> : <Plus className="size-6" />}
      </button>
    </div>
  )
}
