import * as React from "react"
import { useLocation, useNavigate } from "react-router"
import { BellDotIcon, BellIcon, StarIcon, StarOffIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { inventoryApi, setSelectedInventory, type Area } from "@/utils/api/inventory"
import { isFavorite, toggleFavorite, type Favorite } from "@/utils/favorites"
import { useTranslation } from "react-i18next"
import { dismissNotification, getNotificationsOnce, type Notification } from "@/utils/api/notifications"

export function NavActions() {
  const location = useLocation()
  const navigate = useNavigate()
  const { t } = useTranslation()

  // The area that was loaded for a page. On another page it doesn't apply, so no state has to be reset when
  // the route changes.
  const [loadedPage, setLoadedPage] = React.useState<{ path: string; favorite: Favorite | null } | null>(null)
  const favorite = loadedPage?.path === location.pathname ? loadedPage.favorite : null
  const [favorited, setFavorited] = React.useState(false)

  const [notifications, setNotifications] = React.useState<Notification[]>([])
  const [notificationsOpen, setNotificationsOpen] = React.useState(false)
  const [dismissingNotification, setDismissingNotification] = React.useState<string | null>(null)

  React.useEffect(() => {
    let active = true
    void getNotificationsOnce().then((items) => {
      if (active) setNotifications(items)
    }).catch(() => {})
    return () => { active = false }
  }, [])

  async function dismissNotificationFromList(notification: Notification) {
    setDismissingNotification(notification.uuid)
    try {
      await dismissNotification(notification.uuid)
      setNotifications((items) => items.filter((item) => item.uuid !== notification.uuid))
    } catch {
      // Keep the notification visible if the dismiss request fails.
    } finally {
      setDismissingNotification(null)
    }
  }

  React.useEffect(() => {
    const path = location.pathname
    const areaId = path.match(/^\/app\/areas\/([^/]+)$/)?.[1]
    if (!areaId) return
    let active = true

    const loadArea = async () => {
      try {
        const area = await inventoryApi.getEntry<Area>(areaId)
        if (!active || !area) return
        const nextFavorite: Favorite = { id: `area:${area.uuid}`, name: area.name, url: `/app/areas/${area.uuid}`, icon: "home" }
        setLoadedPage({ path, favorite: nextFavorite })
        setFavorited(isFavorite(nextFavorite.id))
      } catch {
        if (active) setLoadedPage({ path, favorite: null })
      }
    }
    void loadArea()
    // The area can be renamed on its page.
    window.addEventListener("openinvento:inventory-moved", loadArea)
    return () => { active = false; window.removeEventListener("openinvento:inventory-moved", loadArea) }
  }, [location.pathname])

  React.useEffect(() => {
    const syncFavorite = () => setFavorited(favorite ? isFavorite(favorite.id) : false)
    window.addEventListener("openinvento:favorites-changed", syncFavorite)
    window.addEventListener("storage", syncFavorite)
    return () => {
      window.removeEventListener("openinvento:favorites-changed", syncFavorite)
      window.removeEventListener("storage", syncFavorite)
    }
  }, [favorite])

  return (
    <div className="flex items-center gap-0 text-base md:text-sm">
      <div className="flex items-center gap-0">
        {favorite && (
          <Button variant="ghost" size="icon" className="rounded-lg" onClick={() => setFavorited(toggleFavorite(favorite))}
            aria-pressed={favorited} aria-label={t(favorited ? "navActions.removeFavorite" : "navActions.addFavorite", { name: favorite.name })}>
            {favorited ? <StarOffIcon /> : <StarIcon />}
          </Button>
        )}

        <Popover open={notificationsOpen} onOpenChange={setNotificationsOpen}>
          <PopoverTrigger render={<Button variant="ghost" size="icon" className="rounded-lg" aria-label={t("navActions.notifications")} />}>
            {notifications.length > 0 ? <BellDotIcon /> : <BellIcon />}
          </PopoverTrigger>
          <PopoverContent className="w-[calc(100vw-1rem)] max-w-[calc(100vw-1rem)] p-3 text-base md:w-72 md:text-sm" align="end">
            <p className="mb-2 text-base font-medium md:text-sm">{t("navActions.notifications")}</p>
            {notifications.length === 0 ? (
              <p className="text-base text-muted-foreground md:text-sm">{t("navActions.noNotifications")}</p>
            ) : (
              <ul className="grid gap-2">
                {notifications.map((notification) => (
                  <li key={notification.uuid} className="rounded-md p-2 text-base hover:bg-muted md:text-sm">
                    {notification.link ? (
                      <button className="block w-full text-left" onClick={() => {
                        setNotificationsOpen(false)
                        const inventoryUuid = notification.metadata.inventory_uuid
                        if (typeof inventoryUuid === "string") setSelectedInventory(inventoryUuid)
                        if (/^https?:\/\//i.test(notification.link)) {
                          window.open(notification.link, "_blank", "noopener,noreferrer")
                        } else {
                          navigate(notification.link)
                        }
                      }}>
                        <span className="block font-medium">{notification.kind === "low_stock" ? t("navActions.lowStock", { name: notification.metadata.article_name }) : notification.title}</span>
                        {notification.kind === "low_stock" ? (
                          <span className="text-muted-foreground">{notification.metadata.inventory_name} · {t("navActions.stockLevel", { quantity: notification.metadata.quantity, minimum: notification.metadata.minimum_quantity })}</span>
                        ) : notification.message ? (
                          <span className="text-muted-foreground">{notification.message}</span>
                        ) : null}
                      </button>
                    ) : (
                      <div>
                        <span className="block font-medium">{notification.title}</span>
                        {notification.message && <span className="text-muted-foreground">{notification.message}</span>}
                      </div>
                    )}
                    <Button variant="ghost" size="sm" className="mt-1 h-9 px-2 text-base md:h-7 md:text-sm" disabled={dismissingNotification === notification.uuid} onClick={() => void dismissNotificationFromList(notification)}>
                      {t("navActions.dismiss")}
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </PopoverContent>
        </Popover>
      </div>
    </div>
  )
}
