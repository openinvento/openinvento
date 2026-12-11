import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { Navigate } from 'react-router'
import { getModulesUsing, MODULES_CHANGED_EVENT } from '@/utils/api/modules'

/** Shows a module's page while the module is enabled and lists "page" in its module.json, otherwise goes to the dashboard. */
export default function EnabledModuleRoute({ name, children }: { name: string; children: ReactNode }) {
  const [enabled, setEnabled] = useState<boolean | null>(null)
  useEffect(() => {
    let active = true
    const loadModules = () => {
      void getModulesUsing("page", true)
        .then((modules) => { if (active) setEnabled(modules.includes(name)) })
        .catch(() => { if (active) setEnabled(false) })
    }
    loadModules()
    window.addEventListener(MODULES_CHANGED_EVENT, loadModules)
    return () => { active = false; window.removeEventListener(MODULES_CHANGED_EVENT, loadModules) }
  }, [name])
  if (enabled === null) return null
  return enabled ? children : <Navigate to="/app/dashboard" replace />
}
