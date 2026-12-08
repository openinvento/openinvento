import type { TFunction } from "i18next"

import { ApiError } from "@/utils/api/base"

// The server's error codes the code page translates. Other errors show the server's English text.
const ERROR_CODES = ["label_name_unprintable", "invalid_parameter"]

// The server answers in English with a code and the characters; the page translates by code.
export function codeErrorMessage(t: TFunction, reason: unknown, fallback: string) {
	if (!(reason instanceof Error)) return fallback
	const payload = reason instanceof ApiError && reason.payload && typeof reason.payload === "object" ? reason.payload as Record<string, unknown> : {}
	const code = typeof payload.code === "string" ? payload.code : ""
	if (!ERROR_CODES.includes(code)) return reason.message
	return t(`manageCodes.errors.${code}`, { characters: typeof payload.characters === "string" ? payload.characters : "" })
}
