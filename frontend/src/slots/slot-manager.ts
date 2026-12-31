import type { ComponentType } from "react"
import type { LucideIcon } from "lucide-react"

import type { CodeLabelOptions } from "@/utils/api/inventory"
import type { ModuleUse } from "@/utils/api/modules"

// Frontend slots: places in core pages where optional modules can show their own components.
// A module registers its components in frontend/modules/<name>/index.ts; <Slot> renders the ones
// whose module is enabled on this instance and lists the matching "uses" value in its module.json.
// registerEntryAction() adds a button to the action bar of an entry, if the module lists "entry-actions".
// A module can also register whole pages with registerPage(); they get a route below /app and,
// optionally, an entry in the sidebar, if the module lists "page".

export type EntryType = "article" | "box" | "shelf" | "area"

export type PrintActionProps = {
  /** The entries selected on the code page, or the one of the label dialog: one label for each, in this order. They belong to the inventory. */
  entryUuids: string[]
  inventoryUuid: string
  /** What is chosen on the page, as the label download sends it. */
  options: Pick<CodeLabelOptions, "media" | "layout" | "name" | "content" | "grouping">
  /**
   * A printer has one label size in it. This chooses that size on the page, so the layouts and the preview
   * are the ones of the label that comes out.
   */
  onMediaChange: (media: string) => void
  /** Printing may have created label codes, so the page loads the entries again. */
  onPrinted: () => void
}

/** The props each slot passes to its components. */
export interface SlotProps {
  /** Below the details of an entry: the article, box and area pages and the shelf edit dialog. */
  "entry-details": { entryUuid: string; entryType: EntryType }
  /** Ways to print labels on a printer: above the label download on the code page and in the label dialog of an entry. */
  "print-actions": PrintActionProps
}

export type SlotName = keyof SlotProps

/** The "uses" value a module needs in its module.json to show components in a slot. */
export const SLOT_USES: Record<SlotName, ModuleUse> = {
  "entry-details": "entry-card",
  "print-actions": "print-actions",
}

export type SlotRegistration<N extends SlotName> = { module: string; component: ComponentType<SlotProps[N]> }

// Each slot has components with its own props, so each has a list of its own type.
const registry: { [N in SlotName]?: SlotRegistration<N>[] } = {}

/**
 * Registers a component of a module for a slot. It is only shown while the module is enabled and
 * lists the slot's "uses" value (SLOT_USES) in its module.json.
 */
export function registerSlot<N extends SlotName>(name: N, module: string, component: ComponentType<SlotProps[N]>) {
  const registrations: SlotRegistration<N>[] = registry[name] ?? []
  if (!registrations.some((registration) => registration.module === module && registration.component === component)) {
    registrations.push({ module, component })
  }
  registry[name] = registrations as (typeof registry)[N]
}

export function getSlotRegistrations<N extends SlotName>(name: N): SlotRegistration<N>[] {
  return registry[name] ?? []
}

export interface EntryActionProps {
  entryUuid: string
  entryType: EntryType
  inventoryUuid: string
  onClose: () => void
}

/** A button of a module in the action bar of an entry, shown while the module is enabled and lists "entry-actions". */
export interface EntryActionRegistration {
  module: string
  /** Tells the actions of one module apart. */
  name: string
  /** Translation key: the tooltip of the icon, and the text in the list behind "…". */
  labelKey: string
  icon: LucideIcon
  /** The pages with the button; without it all that have an action bar: article, box and area. */
  entryTypes?: EntryType[]
  /** Rendered from the click until it calls onClose, usually a dialog. */
  component: ComponentType<EntryActionProps>
}

const entryActions: EntryActionRegistration[] = []

/** Registers a button of a module for the action bar on the article, box and area pages. */
export function registerEntryAction(action: EntryActionRegistration) {
  if (entryActions.some(({ module, name }) => module === action.module && name === action.name)) {
    console.error(`Module "${action.module}" can't register the entry action "${action.name}" twice.`)
    return
  }
  entryActions.push(action)
}

export function getEntryActionRegistrations(entryType: EntryType): EntryActionRegistration[] {
  return entryActions.filter(({ entryTypes }) => !entryTypes || entryTypes.includes(entryType))
}

/** A page of a module, shown below /app/<path> while the module is enabled and lists "page". */
export interface PageRegistration {
  module: string
  /** Path below /app without a leading slash, e.g. "loans". */
  path: string
  component: ComponentType
  /** Translation key of the page title, shown in the header and as the sidebar label. */
  titleKey: string
  /** With an icon, the page gets an entry in the main sidebar menu. */
  sidebar?: { icon: ComponentType }
}

export interface SettingPageProps { inventoryUuid: string }
export interface SettingPageRegistration {
  module: string
  path: string
  component: ComponentType<SettingPageProps>
  titleKey: string
  descriptionKey: string
  icon: LucideIcon
}

const pages: PageRegistration[] = []
const settingPages: SettingPageRegistration[] = []
const corePaths = new Set<string>()

// Lowercase, because React Router matches paths without regard to case.
const firstSegment = (path: string) => path.split("/")[0].toLowerCase()

/** Registers a page of a module. A second registration for a path that is already taken is ignored. */
export function registerPage(page: PageRegistration) {
  const existing = pages.find((registered) => registered.path === page.path)
  if (existing) {
    if (existing.module !== page.module || existing.component !== page.component) {
      console.error(`Module "${page.module}" can't register the page "${page.path}": module "${existing.module}" already uses it.`)
    }
    return
  }
  pages.push(page)
}

/** Called with the paths of the core pages below /app, so a module page can't take one of them over. */
export function reserveCorePaths(paths: (string | undefined)[]) {
  for (const path of paths) if (path) corePaths.add(firstSegment(path))
  for (const page of pages) {
    if (corePaths.has(firstSegment(page.path))) {
      console.error(`Module "${page.module}" can't register the page "${page.path}": a core page uses this path.`)
    }
  }
}

/** The registered module pages, without those whose path belongs to a core page. */
export function getPageRegistrations(): PageRegistration[] {
  return pages.filter((page) => !corePaths.has(firstSegment(page.path)))
}

/** The module page whose route matches a path below /app, e.g. "/app/loans", or undefined. */
export function findPageRegistration(pathname: string): PageRegistration | undefined {
  const segment = firstSegment(pathname.replace(/^\/app\/?/, ""))
  return getPageRegistrations().find((page) => firstSegment(page.path) === segment)
}

/** Registers a per-inventory settings page owned by a module. */
export function registerSettingPage(page: SettingPageRegistration) {
  if (settingPages.some((registered) => registered.path === page.path)) {
    console.error(`Module "${page.module}" can't register the setting page "${page.path}": that path is already taken.`)
    return
  }
  settingPages.push(page)
}

export function getSettingPageRegistrations() { return settingPages }

/**
 * Handles the scan routes /i/<code> and /i/<inventory>/<identifier>, whose URLs are printed on labels,
 * before the login: for example a public page for visitors who aren't signed in. When it doesn't
 * handle a scan, the component renders <SessionGuard mode="protected" />, so the scan goes on to
 * the entry or the login as without it.
 *
 * Visitors aren't signed in, so the frontend can't ask which modules are enabled: the handler asks
 * its module's public API, which answers 404 while the module is disabled. The module has to list
 * "public-page" in its module.json, which the backend's system check enforces for that API.
 */
export type ScanHandler = { module: string; component: ComponentType }

let scanHandler: ScanHandler | null = null

/** Registers the scan handler of a module. Only one module can have one. */
export function registerScanHandler(module: string, component: ComponentType) {
  if (scanHandler && (scanHandler.module !== module || scanHandler.component !== component)) {
    console.error(`Module "${module}" can't handle scans: module "${scanHandler.module}" already does.`)
    return
  }
  scanHandler = { module, component }
}

export function getScanHandler(): ScanHandler | null {
  return scanHandler
}
