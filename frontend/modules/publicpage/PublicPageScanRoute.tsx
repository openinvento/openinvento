import { useEffect, useState } from "react"
import { useParams } from "react-router"

import { SessionGuard } from "@/components/auth/session-guard"
import { getCurrentSession } from "@/utils/api/auth"

import { publicPageApi, type PublicEntry, type PublicScan } from "./api"
import PublicPageView from "./PublicPageView"

/**
 * Element of the scan routes /i/:code and /i/:inventory/:identifier. Someone who is not signed in sees the
 * public contact page if the owner enabled it. Everybody else gets the usual protected route:
 * signed-in users go on to the entry, the rest to the login. With the module off the public
 * endpoint is a 404, so scans go to the login as before.
 */
export default function PublicPageScanRoute() {
  const { code, inventory = "", identifier = "" } = useParams()
  // A new instance per code, so the result for one code is never shown under another.
  return <ScanRoute key={code ?? `${inventory}/${identifier}`} code={code} inventory={inventory} identifier={identifier} />
}

function ScanRoute({ code, inventory, identifier }: { code?: string; inventory: string; identifier: string }) {
  const [found, setFound] = useState<PublicEntry | null | undefined>(undefined)

  useEffect(() => {
    let active = true
    void (async () => {
      try {
        const session = await getCurrentSession()
        const result = session.authenticated ? null : await publicPageApi.view(toScan(code, inventory, identifier))
        if (active) setFound(result)
      } catch {
        if (active) setFound(null)
      }
    })()
    return () => {
      active = false
    }
  }, [code, inventory, identifier])

  if (found === undefined) return null
  if (found) return <PublicPageView scan={toScan(code, inventory, identifier)} entry={found} />
  return <SessionGuard mode="protected" />
}

function toScan(code: string | undefined, inventory: string, identifier: string): PublicScan {
  return code !== undefined ? { code } : { inventory, identifier }
}
