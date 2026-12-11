import { useState } from "react"

export type InventoryViewMode = "grid" | "list"

const STORAGE_KEY = "openinvento:inventory-view-mode"

export function useInventoryViewMode() {
  const [viewMode, setViewMode] = useState<InventoryViewMode>(() =>
    window.localStorage.getItem(STORAGE_KEY) === "list" ? "list" : "grid",
  )

  function changeViewMode(mode: InventoryViewMode) {
    window.localStorage.setItem(STORAGE_KEY, mode)
    setViewMode(mode)
  }

  return { viewMode, setViewMode: changeViewMode }
}
