import { useEffect, useState } from "react"

import { getModulesUsing, MODULES_CHANGED_EVENT, type ModuleUse } from "@/utils/api/modules"

/** The enabled modules that list an extension point in their module.json, empty until they are loaded. */
export function useModulesUsing(use: ModuleUse): string[] {
  const [modules, setModules] = useState<string[]>([])

  useEffect(() => {
    let active = true
    const loadModules = () => {
      void getModulesUsing(use)
        .then((loaded) => { if (active) setModules(loaded) })
        .catch(() => { if (active) setModules([]) })
    }
    loadModules()
    window.addEventListener(MODULES_CHANGED_EVENT, loadModules)
    return () => { active = false; window.removeEventListener(MODULES_CHANGED_EVENT, loadModules) }
  }, [use])

  return modules
}
