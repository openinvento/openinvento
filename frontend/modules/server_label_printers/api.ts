import { deleteData, fetchData, patchData, postData } from "@/utils/api/base"
import type { CodeLabelOptions } from "@/utils/api/inventory"

// A printer as the members of its inventory see it: no address.
export type Printer = { uuid: string; name: string; media: string }
// A printer as instance administrators see it. The secret is never sent back, only whether one is set.
export type ManagedPrinter = Printer & { driver: string; url: string; has_secret: boolean; verify_ssl: boolean }

// Why sending stopped. status is the HTTP status of the receiver's answer, if there was one.
export type PrintProblem = { code: string; status: number | null }
// How many labels the receiver took. It can't tell whether they were printed.
export type PrintResult = { sent: number; total: number; problem: PrintProblem | null }

// What the label download sends, without the label size: the printer has one in it.
export type PrintOrder = Pick<CodeLabelOptions, "uuids" | "layout" | "name" | "content" | "grouping">
export type PrinterFields = { name: string; media: string; url: string; secret?: string; verify_ssl?: boolean }

const BASE = "/api/server-label-printers"

export const serverLabelPrintersApi = {
  printers: (inventory: string) => fetchData<{ printers: Printer[] }>(`${BASE}/printers/?inventory=${encodeURIComponent(inventory)}`),
  print: (printer: string, order: PrintOrder) => postData<PrintResult>(`${BASE}/printers/${printer}/print/`, order),
  managed: (inventory: string) => fetchData<{ printers: ManagedPrinter[] }>(`${BASE}/manage/?inventory=${encodeURIComponent(inventory)}`),
  create: (inventory: string, fields: PrinterFields) => postData<ManagedPrinter>(`${BASE}/manage/`, { inventory, ...fields }),
  update: (printer: string, fields: Partial<PrinterFields>) => patchData<ManagedPrinter>(`${BASE}/manage/${printer}/`, fields),
  remove: (printer: string) => deleteData<void>(`${BASE}/manage/${printer}/`),
  test: (printer: string) => postData<PrintResult>(`${BASE}/manage/${printer}/test/`),
}
