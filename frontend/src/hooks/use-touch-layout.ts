import { useSyncExternalStore } from "react"

// Phones by their width, tablets because they can't hover: without a tooltip an icon needs its name elsewhere.
const query = window.matchMedia("(max-width: 767px), (hover: none)")

function subscribe(onChange: () => void) {
  query.addEventListener("change", onChange)
  return () => query.removeEventListener("change", onChange)
}

/** Whether a page puts its actions in a row of their own with buttons for a finger. */
export function useTouchLayout() {
  return useSyncExternalStore(subscribe, () => query.matches)
}
