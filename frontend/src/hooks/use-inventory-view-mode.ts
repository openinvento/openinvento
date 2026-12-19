import { useState } from "react"

export type InventoryViewMode = "grid" | "list" | "compact"

const STORAGE_KEY = "openinvento:inventory-view-mode"

export function useInventoryViewMode() {
  const [viewMode, setViewMode] = useState<InventoryViewMode>(() =>
    (() => {
      const stored = window.localStorage.getItem(STORAGE_KEY)
      return stored === "list" ? "list" : stored === "compact" || stored === "ultra-compact" ? "compact" : "grid"
    })(),
  )

  function changeViewMode(mode: InventoryViewMode) {
    window.localStorage.setItem(STORAGE_KEY, mode)
    setViewMode(mode)
  }

  return { viewMode, setViewMode: changeViewMode }
}
