import { PrinterIcon } from "lucide-react"

import { registerSettingPage, registerSlot } from "@/slots/slot-manager"

import PrintAction from "./PrintAction"
import PrinterSettings from "./PrinterSettings"

registerSlot("print-actions", "server_label_printers", PrintAction)
registerSettingPage({
  module: "server_label_printers",
  path: "label-printers",
  component: PrinterSettings,
  titleKey: "serverLabelPrinters.title",
  descriptionKey: "serverLabelPrinters.description",
  icon: PrinterIcon,
})
