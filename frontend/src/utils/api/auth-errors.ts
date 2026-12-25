import i18n from "@/i18n"
import { ApiError, getFormatFieldMessage } from "./base"

type Translate = (key: string, options?: Record<string, unknown>) => string

function firstMessage(value: unknown) {
  if (Array.isArray(value) && typeof value[0] === "string") {
    return value[0]
  }

  return typeof value === "string" ? value : null
}

function getFieldError(payload: unknown, field: string) {
  if (!payload || typeof payload !== "object") {
    return null
  }

  const record = payload as Record<string, unknown>
  return getFormatFieldMessage(record.fields, field) ?? firstMessage(record[field])
}

function translateFieldError(field: string, message: string, t: Translate) {
  const normalizedMessage = message.toLowerCase()

  if (field === "password") {
    if (
      normalizedMessage.includes("too short") ||
      normalizedMessage.includes("characters")
    ) {
      return t("auth.errors.passwordTooShort")
    }
    if (normalizedMessage.includes("common password")) return t("auth.errors.passwordCommon")
    if (normalizedMessage.includes("entirely numeric")) return t("auth.errors.passwordNumeric")
    if (normalizedMessage.includes("similar")) return t("auth.errors.passwordSimilar")
    if (normalizedMessage.includes("current one")) return t("auth.errors.passwordUnchanged")
  }

  if (field === "username" && normalizedMessage.includes("break-glass")) {
    return t("auth.errors.usernameBreakGlass")
  }

  if (normalizedMessage.includes("already exists") || normalizedMessage.includes("already taken")) {
    return t(`auth.errors.${field}Taken`)
  }

  if (normalizedMessage.includes("required")) {
    return t(`auth.errors.${field}Required`)
  }

  if (field === "email" && normalizedMessage.includes("valid email")) {
    return t("auth.errors.emailInvalid")
  }

  return t("auth.errors.invalidField", { field: t(`auth.fields.${field}`) })
}

export function getAuthErrorMessage(error: unknown, t: Translate) {
  if (error instanceof ApiError) {
    const fields = ["username", "email", "name", "password"]

    for (const field of fields) {
      const message = getFieldError(error.payload, field)
      if (message) return translateFieldError(field, message, t)
    }

    if (error.status === 403 && getFieldError(error.payload, "error")?.startsWith("Local login is disabled")) {
      return t("auth.errors.localLoginDisabled")
    }
    if (error.status === 429) return error.message
    if (error.status === 401) return t("auth.errors.invalidCredentials")
    if (error.status === 400) return t("auth.errors.invalidRequest")
  }

  return t("auth.errors.generic")
}

export function getAuthTranslation() {
  return i18n.t.bind(i18n) as Translate
}