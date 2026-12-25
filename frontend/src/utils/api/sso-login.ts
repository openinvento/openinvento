import i18n from "i18next"

// A reverse proxy with single sign-on answers API calls with a redirect to its login once its own session has
// expired. The login is on another origin, so fetch() usually fails like without a network connection, or returns the
// login page if that origin allows cross-origin requests. A plain reload does not help, because the service worker
// answers it and the proxy never sees a page request it can redirect.
const LAST_ATTEMPT_KEY = "openinvento:sso-login-attempt"
const ATTEMPT_INTERVAL_MS = 5 * 60 * 1000
const INTERACTION_EVENTS = ["pointerdown", "keydown", "input", "change", "drop"]

/** Sent when the login needs the user's consent, because leaving the page could discard input. */
export const SSO_LOGIN_REQUIRED_EVENT = "openinvento:sso-login-required"

let leaving = false
let touchedPath: string | null = null

/** Call once at startup. */
export function initSsoLogin() {
  leaving = false
  touchedPath = null
  const markTouched = () => { touchedPath = window.location.pathname }
  for (const type of INTERACTION_EVENTS) {
    window.addEventListener(type, markTouched, { capture: true, passive: true })
  }
}

/**
 * Loads the current page from the server, so the proxy can show its login and return to this page. The service
 * worker is unregistered first: it would also answer the callback URL of the proxy, which can have any path.
 * The next page load registers it again.
 */
export async function startSsoLogin() {
  try {
    const registration = await navigator.serviceWorker?.getRegistration()
    await registration?.unregister()
  } catch {
    // Reload anyway. If the service worker still answers, the user is asked again.
  }
  window.location.reload()
}

// At most one attempt without asking, so a login that does not help can't send the user in circles.
function claimAutomaticAttempt() {
  if (touchedPath === window.location.pathname) return false
  try {
    const lastAttempt = Number(window.sessionStorage.getItem(LAST_ATTEMPT_KEY))
    if (Date.now() - lastAttempt < ATTEMPT_INTERVAL_MS) return false
    window.sessionStorage.setItem(LAST_ATTEMPT_KEY, String(Date.now()))
    return true
  } catch {
    return false
  }
}

function isOwnOrigin(url: string) {
  return new URL(url, window.location.href).origin === window.location.origin
}

// fetch() does not tell a blocked redirect from a lost connection, a second request that does not follow it does.
async function isRedirected(url: string) {
  try {
    const response = await fetch(url, { credentials: "include", redirect: "manual", cache: "no-store" })
    return response.type === "opaqueredirect"
  } catch {
    return false
  }
}

/** fetch() that sends the user through the login of a proxy in front of the app when its session has expired. */
export async function fetchWithSsoLogin(url: string, init?: RequestInit): Promise<Response> {
  // Signing in on this origin does not help for an API on another one.
  if (!isOwnOrigin(url)) return fetch(url, init)

  let cause: unknown
  try {
    const response = await fetch(url, init)
    if (!response.redirected || isOwnOrigin(response.url)) return response
  } catch (error) {
    if (!(error instanceof TypeError) || !await isRedirected(url)) throw error
    cause = error
  }

  if (leaving || claimAutomaticAttempt()) {
    if (!leaving) {
      leaving = true
      void startSsoLogin()
    }
    // The page is about to be replaced. A rejection would show an error or the app's own login until then.
    return new Promise<Response>(() => {})
  }

  window.dispatchEvent(new Event(SSO_LOGIN_REQUIRED_EVENT))
  throw new Error(i18n.t("ssoLogin.error"), { cause })
}
