import { useSyncExternalStore } from "react"

import { getSelectedInventoryUuid, subscribeToInventoryChanges } from "@/utils/api/inventory"

/**
 * The uuid of the inventory selected in the sidebar; follows changes.
 *
 * Read from the stored selection, like the core's inventory-scoped requests, since the list of
 * inventories may not be loaded yet when the page opens directly.
 */
export function useSelectedInventoryUuid() {
  return useSyncExternalStore(subscribeToInventoryChanges, getSelectedInventoryUuid)
}
