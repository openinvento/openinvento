import { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { SSO_LOGIN_REQUIRED_EVENT, startSsoLogin } from "@/utils/api/sso-login"

/** Asks before leaving the page for the login of a proxy in front of the app, see utils/api/sso-login.ts. */
export default function SsoLoginDialog() {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)

  useEffect(() => {
    const show = () => setOpen(true)
    window.addEventListener(SSO_LOGIN_REQUIRED_EVENT, show)
    return () => window.removeEventListener(SSO_LOGIN_REQUIRED_EVENT, show)
  }, [])

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent showCloseButton={false}>
        <DialogHeader>
          <DialogTitle>{t("ssoLogin.title")}</DialogTitle>
          <DialogDescription>{t("ssoLogin.description")}</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose render={<Button variant="outline" />}>{t("ssoLogin.stay")}</DialogClose>
          <Button onClick={() => void startSsoLogin()}>{t("ssoLogin.signIn")}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
