import { Link, useLocation } from "react-router"
import { DoorClosedIcon, HomeIcon, QrCodeIcon, SearchIcon } from "lucide-react"
import { useTranslation } from "react-i18next"
import { useEffect, useState } from "react"
import { FloatingCreateButton } from "@/components/inventory/FloatingCreateButton"
import { inventoryApi, type Box } from "@/utils/api/inventory"

const tabs = [
  { titleKey: "sidebar.home", url: "/app/dashboard", icon: HomeIcon, matches: (path: string) => path === "/app" || path === "/app/dashboard" },
  { titleKey: "sidebar.areas", url: "/app/areas", icon: DoorClosedIcon, matches: (path: string) => path.startsWith("/app/areas") || path.startsWith("/app/boxes") || path.startsWith("/app/articles") },
  { titleKey: "sidebar.codeManagement", url: "/app/codemanagement", icon: QrCodeIcon, matches: (path: string) => path === "/app/codemanagement" },
  { titleKey: "sidebar.search", url: "/app/search", icon: SearchIcon, matches: (path: string) => path === "/app/search" },
]

export function MobileTabBar() {
  const location = useLocation()
  const { t } = useTranslation()
  const boxId = location.pathname.match(/^\/app\/boxes\/([^/]+)$/)?.[1]
  const pathAreaId = location.pathname.match(/^\/app\/areas\/([^/]+)/)?.[1]
  const [box, setBox] = useState<Box | null>(null)

  useEffect(() => {
    if (!boxId) {
      setBox(null)
      return
    }

    let active = true
    void inventoryApi.getEntry<Box>(boxId).then((entry) => {
      if (active) setBox(entry)
    }).catch((reason: unknown) => {
      if (!active) return
      setBox(null)
      console.error("Unable to load the current box for quick creation.", reason)
    })
    return () => { active = false }
  }, [boxId])

  const areaId = pathAreaId ?? box?.area
  const articleTo = areaId
    ? `/app/areas/${areaId}/articles/new${boxId ? `?box=${encodeURIComponent(boxId)}` : ""}`
    : "/app/articles/new"

  return (
    <nav aria-label={t("sidebar.title")} className="md:hidden fixed inset-x-0 bottom-0 z-40 flex items-center gap-2 px-3 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
      <div className="flex h-16 min-w-0 flex-1 items-center justify-around rounded-full border bg-background/95 shadow-lg shadow-foreground/10 backdrop-blur">
        {tabs.map(({ titleKey, url, icon: Icon, matches }) => {
          const active = matches(location.pathname)
          const title = t(titleKey)

          return (
            <Link
              key={url}
              to={url}
              aria-label={title}
              aria-current={active ? "page" : undefined}
              title={title}
              className="flex h-16 min-w-0 flex-1 items-center justify-center rounded-full text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <span className={`flex h-16 w-full items-center justify-center rounded-full transition-colors ${active ? "bg-muted text-foreground" : ""}`}>
                <Icon className="size-5" />
              </span>
            </Link>
          )
        })}
      </div>
      <FloatingCreateButton
        articleTo={articleTo}
        areaId={areaId}
        boxId={boxId}
        containerClassName="relative shrink-0"
        buttonClassName="size-16 shadow-md"
      />
    </nav>
  )
}
