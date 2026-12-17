"use client"

import { useEffect, useState } from "react"
import { useLocation, useNavigate, useSearchParams } from "react-router"
import { GalleryVerticalEndIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  Field,
  FieldDescription,
  FieldError,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { cn } from "cn"
import { useTranslation } from "react-i18next"

import { getLoginConfig, getReturnPath, login, startOIDCLogin, type LoginConfig } from "@/utils/api/auth"
import { getAuthErrorMessage } from "@/utils/api/auth-errors"

export function LoginForm({
  className,
  ...props
}: React.ComponentProps<"div">) {
  const navigate = useNavigate()
  const location = useLocation()
  const returnPath = getReturnPath(location.state)
  const { t } = useTranslation()
  const [searchParams] = useSearchParams()
  // ?error=sso is set by the backend after a failed single sign-on; ?local=1 shows the
  // password form for break-glass accounts even when local login or auto-redirect is on.
  // ?logged_out=1 stops auto-redirect, which would log the user straight back in at the provider.
  const ssoFailed = searchParams.get("error") === "sso"
  const forceLocalLogin = searchParams.get("local") === "1"
  const loggedOut = searchParams.get("logged_out") === "1"
  const [identifier, setIdentifier] = useState("")
  const [password, setPassword] = useState("")
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [loginConfig, setLoginConfig] = useState<LoginConfig | null>(null)
  const [redirecting, setRedirecting] = useState(false)
  const [configFailed, setConfigFailed] = useState(false)
  const [configAttempt, setConfigAttempt] = useState(0)

  useEffect(() => {
    // A response that arrives after a local login (or any unmount) must not start single sign-on.
    let active = true
    getLoginConfig()
      .then((config) => {
        if (!active) return
        setLoginConfig(config)
        if (config.oidc.enabled && config.oidc.auto_redirect && !ssoFailed && !forceLocalLogin && !loggedOut) {
          setRedirecting(true)
          startOIDCLogin(returnPath)
        }
      })
      .catch(() => {
        if (active) setConfigFailed(true)
      })
    return () => {
      active = false
    }
  }, [ssoFailed, forceLocalLogin, loggedOut, configAttempt, returnPath])

  function retryLoginConfig() {
    setConfigFailed(false)
    setConfigAttempt((attempt) => attempt + 1)
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setLoading(true)
    setError(null)

    try {
      await login(identifier.trim(), password)
      navigate(returnPath ?? "/app", { replace: true })
    } catch (submissionError) {
      setError(getAuthErrorMessage(submissionError, t))
    } finally {
      setLoading(false)
    }
  }

  const oidcConfig = loginConfig?.oidc
  const ssoEnabled = Boolean(oidcConfig?.enabled)
  const allowEmailLogin = Boolean(loginConfig?.allow_email_login)
  const allowSignup = Boolean(loginConfig?.allow_signup)
  // Without single sign-on the password form is the only way in, e.g. for break-glass accounts.
  const showPasswordForm =
    !loginConfig || !ssoEnabled || loginConfig.local_login_enabled || forceLocalLogin
  const ssoButtonLabel = oidcConfig?.button_label
    ? t("auth.sso.buttonWithProvider", { provider: oidcConfig.button_label })
    : t("auth.sso.button")

  if (redirecting) {
    return (
      <div className={cn("flex flex-col gap-6", className)} {...props}>
        <FieldDescription className="text-center">{t("auth.sso.redirecting")}</FieldDescription>
      </div>
    )
  }

  return (
    <div className={cn("flex flex-col gap-6", className)} {...props}>
      <form onSubmit={handleSubmit} className="space-y-6">
        <FieldGroup>
          <div className="flex flex-col items-center gap-2 text-center">
            <a
              href="#"
              className="flex flex-col items-center gap-2 font-medium"
            >
              <div className="flex size-8 items-center justify-center rounded-md">
                <GalleryVerticalEndIcon className="size-6" />
              </div>
              <span className="sr-only">OpenInvento</span>
            </a>
            <h1 className="text-xl font-bold">{t("auth.login.welcome")}</h1>
            {showPasswordForm && (
              <FieldDescription>
                {allowEmailLogin
                  ? t("auth.login.descriptionEmail")
                  : t("auth.login.descriptionUsername")}
              </FieldDescription>
            )}
          </div>

          {ssoFailed && <FieldError>{t("auth.sso.error")}</FieldError>}

          {configFailed && (
            <Field>
              <FieldError>{t("auth.sso.configError")}</FieldError>
              <Button type="button" variant="outline" onClick={retryLoginConfig}>
                {t("auth.sso.retry")}
              </Button>
            </Field>
          )}

          {ssoEnabled && (
            <Field>
              <Button type="button" variant={showPasswordForm ? "outline" : "default"} onClick={() => startOIDCLogin(returnPath)}>
                {ssoButtonLabel}
              </Button>
            </Field>
          )}

          {ssoEnabled && showPasswordForm && (
            <div className="flex items-center gap-3 text-xs text-muted-foreground">
              <span className="h-px flex-1 bg-border" />
              {t("auth.sso.divider")}
              <span className="h-px flex-1 bg-border" />
            </div>
          )}

          {showPasswordForm && (
            <>
              <Field>
                <FieldLabel htmlFor="identifier">
                  {allowEmailLogin ? t("auth.login.identifierEmail") : t("auth.login.identifier")}
                </FieldLabel>
                <Input
                  id="identifier"
                  name="identifier"
                  type="text"
                  placeholder={allowEmailLogin ? "name@example.com" : t("auth.login.identifier")}
                  autoComplete="username"
                  value={identifier}
                  onChange={(event) => setIdentifier(event.target.value)}
                  required
                />
              </Field>

              <Field>
                <FieldLabel htmlFor="password">{t("auth.labels.password")}</FieldLabel>
                <Input
                  id="password"
                  name="password"
                  type="password"
                  autoComplete="current-password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  required
                />
              </Field>

              <Field>
                <FieldError>{error}</FieldError>
                <Button type="submit" disabled={loading}>
                  {loading ? t("auth.login.submitting") : t("auth.login.submit")}
                </Button>
              </Field>
            </>
          )}
        </FieldGroup>
      </form>
      <FieldDescription className="px-6 text-center">
        {allowSignup && <>{t("auth.login.noAccount")} <a href="/auth/signup">{t("auth.login.signUp")}</a>{" "}</>}
      </FieldDescription>
    </div>
  )
}
