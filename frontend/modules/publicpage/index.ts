import { registerScanHandler, registerSlot } from "@/slots/slot-manager"

import PublicPageCard from "./PublicPageCard"
import PublicPageScanRoute from "./PublicPageScanRoute"

registerSlot("entry-details", "publicpage", PublicPageCard)
registerScanHandler("publicpage", PublicPageScanRoute)
