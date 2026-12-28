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
import { PROXY_LOGIN_REQUIRED_EVENT, startProxyLogin } from "@/utils/api/proxy-auth"

/** Asks before leaving the page for the login of a proxy in front of the app, see utils/api/proxy-auth.ts. */
export default function ProxyLoginDialog() {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)

  useEffect(() => {
    const show = () => setOpen(true)
    window.addEventListener(PROXY_LOGIN_REQUIRED_EVENT, show)
    return () => window.removeEventListener(PROXY_LOGIN_REQUIRED_EVENT, show)
  }, [])

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent showCloseButton={false}>
        <DialogHeader>
          <DialogTitle>{t("proxyLogin.title")}</DialogTitle>
          <DialogDescription>{t("proxyLogin.description")}</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose render={<Button variant="outline" />}>{t("proxyLogin.stay")}</DialogClose>
          <Button onClick={() => void startProxyLogin()}>{t("proxyLogin.signIn")}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
