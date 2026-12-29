import { Outlet, useLocation } from "react-router"
import { AppSidebar } from "@/components/app-sidebar"
import { InventoryDndBoundary } from "@/components/inventory/inventory-dnd"
import { NavActions } from "@/components/nav-actions"
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbList,
  BreadcrumbPage,
} from "@/components/ui/breadcrumb"
import { Separator } from "@/components/ui/separator"
import {
  SidebarInset,
  SidebarProvider,
  SidebarTrigger,
} from "@/components/ui/sidebar"
import { useTranslation } from "react-i18next"
import { findPageRegistration } from "@/slots/slot-manager"
import { MobileTabBar } from "@/components/MobileTabBar"

export default function DashboardLayout() {
  const location = useLocation()
  const { t } = useTranslation()
  const pathTitleMap: [string, string][] = [
    ["/areas", t("sidebar.areas")],
    ["/articles", t("sidebar.article")],
  ] as const

  const modulePage = findPageRegistration(location.pathname)
  const pageName = (modulePage && t(modulePage.titleKey))
    || pathTitleMap.find(([path]) => location.pathname.includes(path))?.[1] || t("sidebar.dashboard")


  return (
    <InventoryDndBoundary>
    <SidebarProvider>
      <AppSidebar />
      <SidebarInset className="min-w-0">
        <header className="flex h-14 shrink-0 items-center gap-2">
          <div className="flex flex-1 items-center gap-2 px-3">
            <SidebarTrigger />
            <Separator
              orientation="vertical"
              className="mr-2 data-[orientation=vertical]:h-4"
            />
            <Breadcrumb>
              <BreadcrumbList>
                <BreadcrumbItem>
                  <BreadcrumbPage className="line-clamp-1">
                    {pageName}
                  </BreadcrumbPage>
                </BreadcrumbItem>
              </BreadcrumbList>
            </Breadcrumb>
          </div>
          <div className="ml-auto px-3">
            <NavActions />
          </div>
        </header>
        
        {/* Use react-router <Outlet> to display the content of the current route inside the layout.  */}
        <div className="flex flex-1 flex-col gap-4 p-6 pb-28 md:pb-6">
          <Outlet /> 
        </div>
      </SidebarInset>
      <MobileTabBar />
    </SidebarProvider>
    </InventoryDndBoundary>
  )
}
