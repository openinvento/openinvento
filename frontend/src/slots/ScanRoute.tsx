import { SessionGuard } from "@/components/auth/session-guard"

import { getScanHandler } from "./slot-manager"

/** The scan routes /i/...: a module's scan handler if one is registered, else the protected route. */
export default function ScanRoute() {
  const handler = getScanHandler()
  if (!handler) return <SessionGuard mode="protected" />
  const Handler = handler.component
  return <Handler />
}
