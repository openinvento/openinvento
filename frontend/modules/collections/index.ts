import { LibraryBigIcon } from "lucide-react"

import { registerPage, registerSlot } from "@/slots/slot-manager"

import CollectionPage from "./CollectionPage"
import CollectionsCard from "./CollectionsCard"
import CollectionsPage from "./CollectionsPage"

registerPage({
  module: "collections",
  path: "collections",
  component: CollectionsPage,
  titleKey: "modules.collections.name",
  sidebar: { icon: LibraryBigIcon },
})
registerPage({
  module: "collections",
  path: "collections/:collectionId",
  component: CollectionPage,
  titleKey: "modules.collections.name",
})
registerSlot("entry-details", "collections", CollectionsCard)
