import type { TFunction } from "i18next"

import { ApiError } from "@/utils/api/base"
import type { LabelOptions } from "@/utils/api/inventory"

import type { PrintProblem } from "./api"

// The problems the server names when it can't send a label. Others get one sentence for all.
const PROBLEMS = ["invalid_url", "unknown_host", "address_refused", "https_required", "unreachable", "tls", "timeout", "redirect", "status", "invalid_answer"]

/** One sentence for why a label wasn't sent. The server gives a code, never a text of the receiver. */
export function problemText(t: TFunction, problem: PrintProblem) {
  const code = PROBLEMS.includes(problem.code) ? problem.code : "unknown"
  return t(`serverLabelPrinters.problems.${code}`, { status: problem.status ?? "" })
}

/** The name of a label size as the code page shows it, or its ID if the page doesn't know it. */
export function mediaName(t: TFunction, options: LabelOptions | null, id: string) {
  const media = options?.media.find((item) => item.id === id)
  if (!media) return id
  return media.name ?? t("manageCodes.labelMediaName", { width: media.width_mm, dpi: media.dpi })
}

/** Why a printer couldn't be saved: the server names the field and, for some, the reason. */
export function saveErrorText(t: TFunction, reason: unknown) {
  const payload = reason instanceof ApiError && reason.payload && typeof reason.payload === "object" ? reason.payload as Record<string, unknown> : {}
  const params = (payload.params && typeof payload.params === "object" ? payload.params : {}) as Record<string, unknown>
  if (payload.code === "invalid_parameter") {
    if (params.parameter === "url" && typeof params.problem === "string") return problemText(t, { code: params.problem, status: null })
    if (params.parameter === "name") return t(params.problem === "taken" ? "serverLabelPrinters.nameTaken" : "serverLabelPrinters.nameInvalid")
    if (params.parameter === "inventory") return t("serverLabelPrinters.tooMany")
  }
  return reason instanceof Error ? reason.message : t("serverLabelPrinters.saveError")
}
