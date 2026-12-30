"use client"

import * as React from "react"
import { useTranslation } from "react-i18next"
import { useLocation } from "react-router"

import { NavFavorites } from "@/components/nav-favorites"
import { NavAreasList } from "@/components/nav-areas-list"
import { NavMain } from "@/components/nav-main"
import { NavSecondary } from "@/components/nav-secondary"
import { AccountSidebarManager } from "@/components/inventory-switch-sidebar"
import {
  Sidebar,
  SidebarContent,
  SidebarHeader,
  SidebarRail,
} from "@/components/ui/sidebar"
import { SearchIcon, HomeIcon, DoorClosedIcon, Settings2Icon, MessageCircleQuestionIcon, QrCodeIcon, TextSearchIcon, WarehouseIcon } from "lucide-react"
import { FAVORITES_CHANGED_EVENT, getFavorites, removeFavorite, type Favorite } from "@/utils/favorites"
import { getSidebarData, type SidebarData } from "@/utils/api/general"
import { inventoryApi, setAvailableInventories, type Area } from "@/utils/api/inventory"
import { getModulesUsing, MODULES_CHANGED_EVENT } from "@/utils/api/modules"
import { getPageRegistrations } from "@/slots/slot-manager"
import { useSelectedInventory } from "@/hooks/use-selected-inventory"
import { useAIAssistantEnabled } from "../../modules/ai_assistant/use-ai-assistant-enabled"

// Titles are translation keys: they are translated on render, so they follow a language switch.
const data = {
  navMain: [
    {
      titleKey: "sidebar.search",
      url: "/app/search",
      icon: (
        <SearchIcon
        />
      ),
    },
/*     {
      title: "Ask AI",
      url: "#",
      icon: (
        <SparklesIcon
        />
      ),
    }, */
    {
      titleKey: "sidebar.home",
      url: "/app",
      icon: (
        <HomeIcon
        />
      ),
      isActive: true,
    },
    {
      titleKey: "sidebar.areas",
      url: "/app/areas",
      icon: (
        <DoorClosedIcon
        />
      ),
      isActive: false,
      badge: "10",
    },
    {
      titleKey: "sidebar.codeManagement",
      url: "/app/codemanagement",
      icon: (
        <QrCodeIcon
        />
      ),
      isActive: false,
      badge: "10",
    },
    {
      titleKey: "sidebar.categoriesAndFields",
      url: "/app/manage-categories-and-fields",
      icon: (
        <TextSearchIcon
        />
      ),
      isActive: false,
      badge: "10",
    },
/*     {
      title: "Settings",
      url: "/app/settings",
      icon: (
        <SettingsIcon
        />
      ),
      isActive: false,
      badge: "10",
    }, */
  ],
  navSecondary: [
    {
      titleKey: "sidebar.settings",
      url: "/app/settings",
      icon: (
        <Settings2Icon
        />
      ),
    },
    {
      titleKey: "sidebar.inventorySettings",
      url: "/app/inventory-settings",
      icon: <WarehouseIcon />,
    },
    {
      titleKey: "sidebar.help",
      url: "https://openinvento.github.io/docs/",
      icon: (
        <MessageCircleQuestionIcon
        />
      ),
    },
  ],
  favorites: [
    {
      name: "Example article",
      url: "#",
      emoji: "📊",
    },
    {
      name: "Example room",
      url: "#",
      emoji: "📊",
    }
  ],
  areas: [
    /* Coming later */
   /*  {
      name: "Test room",
      emoji: "🏠",
      pages: [
        {
          name: "Daily Journal & Reflection",
          url: "#",
          emoji: "📔",
        },
        {
          name: "Health & Wellness Tracker",
          url: "#",
          emoji: "🍏",
        },
        {
          name: "Personal Growth & Learning Goals",
          url: "#",
          emoji: "🌟",
        },
      ],
    },
    {
      name: "Test room 2",
      emoji: "💼",
      pages: [
        {
          name: "Career Objectives & Milestones",
          url: "#",
          emoji: "🎯",
        },
        {
          name: "Skill Acquisition & Training Log",
          url: "#",
          emoji: "🧠",
        },
        {
          name: "Networking Contacts & Events",
          url: "#",
          emoji: "🤝",
        },
      ],
    } */
  ],
}

export function AppSidebar({ ...props }: React.ComponentProps<typeof Sidebar>) {
  const { t } = useTranslation()
  const location = useLocation()
  const [favorites, setFavorites] = React.useState<Favorite[]>([])
  const [sidebar, setSidebar] = React.useState<SidebarData | null>(null)
  const [areas, setAreas] = React.useState<Area[]>([])
  // Enabled modules that list "page" in their module.json.
  const [enabledModules, setEnabledModules] = React.useState<string[]>([])
  const { selectedInventory } = useSelectedInventory()
  const aiChatEnabled = useAIAssistantEnabled(selectedInventory?.uuid)

  React.useEffect(() => {
    const loadModules = () => void getModulesUsing("page").then(setEnabledModules).catch(() => setEnabledModules([]))
    loadModules()
    window.addEventListener(MODULES_CHANGED_EVENT, loadModules)
    return () => window.removeEventListener(MODULES_CHANGED_EVENT, loadModules)
  }, [])

  React.useEffect(() => {
    void getSidebarData().then((nextSidebar) => {
      setSidebar(nextSidebar)
      // Update available inventories in the global state
      setAvailableInventories(nextSidebar.inventories)
    }).catch(() => setSidebar(null))
  }, [])

  React.useEffect(() => {
    const loadAreas = () => void inventoryApi.listAreas().then(setAreas).catch(() => setAreas([]))
    loadAreas()
    window.addEventListener("openinvento:inventory-moved", loadAreas)
    return () => window.removeEventListener("openinvento:inventory-moved", loadAreas)
  }, [])

  React.useEffect(() => {
    const syncFavorites = () => setFavorites(getFavorites())
    syncFavorites()
    window.addEventListener(FAVORITES_CHANGED_EVENT, syncFavorites)
    window.addEventListener("storage", syncFavorites)
    return () => {
      window.removeEventListener(FAVORITES_CHANGED_EVENT, syncFavorites)
      window.removeEventListener("storage", syncFavorites)
    }
  }, [])

  /* Auto set isActive based on the current URL location */
  // Sidebar entries of enabled modules follow the areas entry.
  const modulePages = getPageRegistrations()
    .filter(({ module, sidebar }) => sidebar && enabledModules.includes(module))
    .map(({ path, titleKey, sidebar }) => {
      const Icon = sidebar!.icon
      return { titleKey, url: `/app/${path}`, icon: <Icon />, isActive: false }
    })
  const areasIndex = data.navMain.findIndex((item) => item.url === "/app/areas")
  const dynamicNavMain = [...data.navMain.slice(0, areasIndex + 1), ...modulePages.filter((item) => item.url !== "/app/ai-chat" || aiChatEnabled), ...data.navMain.slice(areasIndex + 1)]
    .map(({ titleKey, ...item }) => ({
    ...item,
    title: t(titleKey),
    isActive: location.pathname === item.url || (item.url === "/app" && location.pathname === "/app/dashboard")
    }))
  const navSecondary = data.navSecondary.map(({ titleKey, ...item }) => ({ ...item, title: t(titleKey) }))

  return (
    <Sidebar className="border-r-0" {...props}>
      <SidebarHeader>
        {sidebar && <AccountSidebarManager userName={sidebar.user.name} inventories={sidebar.inventories} />}
        <NavMain items={dynamicNavMain} />
      </SidebarHeader>
      <SidebarContent>
        <NavFavorites favorites={favorites} onRemove={removeFavorite} />
        <NavAreasList areas={areas} />
        {/* Readding this later */}
       {/*  <NavWorkspaces areas={data.areas} /> */}
        <NavSecondary items={navSecondary} className="mt-auto" />
      </SidebarContent>
      <SidebarRail />
      <div className="">
        <VersionNumber version={sidebar?.version} />
      </div>
    </Sidebar>
  )
}


export function VersionNumber({ version }: { version?: string }) {
  const displayVersion = version
    ? (version.startsWith("v") ? version : `v${version}`)
    : null

  return (
    <div className="text-sm text-muted-foreground text-center mb-2">
      {displayVersion}
    </div>
  )
}
