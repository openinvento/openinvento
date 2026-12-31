import { fetchData } from "./base"

const MODULES_CHANGED_EVENT = "openinvento:modules-changed"

/** The extension points a module lists under "uses" in its module.json (backend/modules/manifest.py). */
export type ModuleUse = "entry-card" | "entry-actions" | "page" | "setting-page" | "print-actions" | "public-page"

type EnabledModules = { modules: string[]; uses: Record<string, ModuleUse[]> }

let cachedModules: EnabledModules | null = null
let pendingRequest: Promise<EnabledModules> | null = null

async function loadEnabledModules(forceRefresh = false): Promise<EnabledModules> {
  if (!forceRefresh && cachedModules) return cachedModules
  if (pendingRequest) return pendingRequest
  pendingRequest = fetchData<EnabledModules>("/api/modules/")
    .then((result) => { cachedModules = result; return result })
    .finally(() => { pendingRequest = null })
  return pendingRequest
}

export async function getEnabledModules(forceRefresh = false): Promise<string[]> {
  return (await loadEnabledModules(forceRefresh)).modules
}

/** The enabled modules that list the given extension point in their module.json. */
export async function getModulesUsing(use: ModuleUse, forceRefresh = false): Promise<string[]> {
  const { modules, uses } = await loadEnabledModules(forceRefresh)
  return modules.filter((name) => uses[name]?.includes(use))
}

export function refreshEnabledModules() {
  cachedModules = null
  if (typeof window !== "undefined") window.dispatchEvent(new Event(MODULES_CHANGED_EVENT))
}

export { MODULES_CHANGED_EVENT }
