import { HandCoinsIcon } from "lucide-react"

import { registerPage } from "@/slots/slot-manager"

import LoansPage from "./LoansPage"

registerPage({ module: "loans", path: "loans", component: LoansPage, titleKey: "sidebar.loans", sidebar: { icon: HandCoinsIcon } })
