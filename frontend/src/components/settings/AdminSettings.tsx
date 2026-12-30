import { useEffect, useRef, useState } from "react"
import { useTranslation } from "react-i18next"
import { ArrowLeft, Blocks, Download, Pencil, Plus, RefreshCw, Settings2, ShieldCheck, Trash2, Users, Wrench, X } from "lucide-react"

import { Field, FieldDescription, FieldError, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import {
  addUser,
  downloadInstanceBackup,
  deleteUser,
  fetchVersionCheck,
  getInstanceSettings,
  getUsers,
  type AdminUser,
  type AvailableModule,
  updateInstanceSettings,
  updateUser,
  type VersionCheck,
} from "@/utils/api/settings"
import { Button } from "../ui/button"
import { getAuthErrorMessage } from "@/utils/api/auth-errors"
import { SettingsMenu } from "@/components/settings/SettingsMenu"
import { Switch } from "../ui/switch"
import { MarkdownContent } from "@/components/ui/markdown-content"

type UserForm = {
  username: string
  email: string
  name: string
  password: string
  is_superuser: boolean
}

const emptyForm: UserForm = {
  username: "",
  email: "",
  name: "",
  password: "",
  is_superuser: false,
}

export default function AdminSettings({ onSectionChange }: { onSectionChange?: (open: boolean) => void }) {
  const { t } = useTranslation()
  const [menuSection, setMenuSection] = useState<string | null>(null)
  const [allowEmailLogin, setAllowEmailLogin] = useState(false)
  const [qrCodesIncludeUrl, setQrCodesIncludeUrl] = useState(true)
  // The switch stays disabled until the stored value is known, so a click can't be overwritten by the load.
  const [settingsLoaded, setSettingsLoaded] = useState(false)
  const [enabledModules, setEnabledModules] = useState<string[]>([])
  const [availableModules, setAvailableModules] = useState<AvailableModule[]>([])
  const [settingsError, setSettingsError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [backupLoading, setBackupLoading] = useState(false)
  const [backupError, setBackupError] = useState<string | null>(null)
  const [versionCheck, setVersionCheck] = useState<VersionCheck | null>(null)
  const [versionLoading, setVersionLoading] = useState(false)
  const [versionError, setVersionError] = useState<string | null>(null)
  const [users, setUsers] = useState<AdminUser[]>([])
  const [usersLoading, setUsersLoading] = useState(true)
  const [userError, setUserError] = useState<string | null>(null)
  const [form, setForm] = useState<UserForm>(emptyForm)
  const [editingUuid, setEditingUuid] = useState<string | null>(null)
  const [formOpen, setFormOpen] = useState(false)

  // Read through a ref, so a language change doesn't load the settings again: a load that finished
  // after a save would show the old value.
  const translate = useRef(t)
  useEffect(() => {
    translate.current = t
  }, [t])

  useEffect(() => {
    Promise.all([getInstanceSettings(), getUsers()])
      .then(([settings, loadedUsers]) => {
        setAllowEmailLogin(settings.allow_email_login)
        setQrCodesIncludeUrl(settings.qr_codes_include_url)
        setSettingsLoaded(true)
        setEnabledModules(settings.enabled_modules)
        setAvailableModules(settings.available_modules)
        setUsers(loadedUsers)
      })
      .catch(() => {
        setSettingsError(translate.current("settings.instanceSettingsLoadError"))
        setUserError(translate.current("settings.admin.loadUsersError"))
      })
      .finally(() => setUsersLoading(false))
  }, [])

  async function handleEmailLoginChange(event: React.ChangeEvent<HTMLInputElement>) {
    const value = event.target.checked
    setAllowEmailLogin(value)
    setSaving(true)
    setSettingsError(null)
    try {
      await updateInstanceSettings({ allow_email_login: value })
    } catch {
      setAllowEmailLogin(!value)
      setSettingsError(t("settings.instanceSettingsSaveError"))
    } finally {
      setSaving(false)
    }
  }

  async function handleQrCodesIncludeUrlChange(value: boolean) {
    setQrCodesIncludeUrl(value)
    setSaving(true)
    setSettingsError(null)
    try {
      await updateInstanceSettings({ qr_codes_include_url: value })
    } catch {
      setQrCodesIncludeUrl(!value)
      setSettingsError(t("settings.instanceSettingsSaveError"))
    } finally {
      setSaving(false)
    }
  }

  // Translations live in the locale files; module.json only has the English fallback texts.
  const moduleLabel = (module: AvailableModule) => t(`modules.${module.name}.name`, { defaultValue: module.label })
  const moduleDescription = (module: AvailableModule) =>
    t(`modules.${module.name}.description`, { defaultValue: module.description })

  async function handleModuleChange(module: AvailableModule, enabled: boolean) {
    // Pages for people who aren't signed in are the one thing an administrator should enable knowingly.
    if (enabled && module.uses.includes("public-page")
      && !window.confirm(t("settings.admin.modules.publicPageConfirm", { name: moduleLabel(module) }))) return
    const moduleName = module.name
    const previous = enabledModules
    const next = enabled
      ? [...previous, moduleName]
      : previous.filter((name) => name !== moduleName)
    setEnabledModules(next)
    setSaving(true)
    setSettingsError(null)
    try {
      const updated = await updateInstanceSettings({ enabled_modules: next })
      setEnabledModules(updated.enabled_modules)
    } catch {
      setEnabledModules(previous)
      setSettingsError(t("settings.admin.modules.updateError"))
    } finally {
      setSaving(false)
    }
  }

  async function handleInstanceBackup() {
    setBackupLoading(true)
    setBackupError(null)
    try {
      await downloadInstanceBackup()
    } catch {
      setBackupError(t("settings.admin.backupError"))
    } finally {
      setBackupLoading(false)
    }
  }

  async function handleVersionCheck() {
    setVersionLoading(true)
    setVersionError(null)
    try {
      setVersionCheck(await fetchVersionCheck())
    } catch {
      setVersionError(t("settings.admin.version.checkError"))
    } finally {
      setVersionLoading(false)
    }
  }

  function openAddForm() {
    setForm(emptyForm)
    setEditingUuid(null)
    setUserError(null)
    setFormOpen(true)
  }

  function openEditForm(user: AdminUser) {
    setForm({
      username: user.username,
        email: user.email ?? "",
      name: user.name,
      password: "",
      is_superuser: user.is_superuser,
    })
    setEditingUuid(user.uuid)
    setUserError(null)
    setFormOpen(true)
  }

  async function handleUserSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setUserError(null)
    if (!editingUuid && !form.password) {
      setUserError(t("settings.admin.passwordRequired"))
      return
    }
    setSaving(true)
    try {
      const userInput = allowEmailLogin
        ? { ...form, password: form.password || undefined }
        : {
            username: form.username,
            name: form.name,
            password: form.password || undefined,
            is_superuser: form.is_superuser,
          }
      const savedUser = editingUuid
        ? await updateUser(editingUuid, userInput)
        : await addUser(userInput)
      setUsers((currentUsers) =>
        editingUuid
          ? currentUsers.map((user) => user.uuid === savedUser.uuid ? savedUser : user)
          : [...currentUsers, savedUser].sort((left, right) => left.name.localeCompare(right.name)),
      )
      setFormOpen(false)
    } catch (error) {
      setUserError(getAuthErrorMessage(error, t))
    } finally {
      setSaving(false)
    }
  }

  async function handleDeleteUser(user: AdminUser) {
    if (!window.confirm(t("settings.admin.confirmDelete", { name: user.name || user.username }))) return
    setUserError(null)
    try {
      await deleteUser(user.uuid)
      setUsers((currentUsers) => currentUsers.filter((currentUser) => currentUser.uuid !== user.uuid))
    } catch {
      setUserError(t("settings.admin.deleteUserError"))
    }
  }

  const menuItems = [
    { id: "general", label: t("settings.admin.generalSettings"), description: t("settings.admin.generalSettingsDescription"), icon: Settings2 },
    { id: "modules", label: t("settings.admin.modules.title"), description: t("settings.admin.modules.description"), icon: Blocks },
    { id: "maintenance", label: t("settings.admin.maintenance"), description: t("settings.admin.maintenanceDescription"), icon: Wrench },
    { id: "users", label: t("settings.admin.userManagement"), description: t("settings.admin.userManagementDescription"), icon: Users, count: users.length },
  ]
  const activeSection = menuItems.find((item) => item.id === menuSection)

  return menuSection === null ? (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">{t("settings.admin.settingsDescription")}</p>
      <SettingsMenu items={menuItems} ariaLabel={t("settings.adminTab")} onSelect={(id) => { setMenuSection(id); onSectionChange?.(true) }} />
    </div>
  ) : (
    <div className="flex flex-col gap-8">
      <Button type="button" variant="ghost" className="w-fit px-0" onClick={() => { setMenuSection(null); onSectionChange?.(false) }}><ArrowLeft />{t("settings.settingsOverview")}</Button>
      {activeSection && <header className="border-b pb-5">
        <h2 className="text-2xl font-semibold tracking-tight">{activeSection.label}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{activeSection.description}</p>
      </header>}
      {menuSection === "general" && <>
      <section className="border-b pb-7">
        <div className="mb-4 flex items-start gap-3">
          <div className="mt-0.5 rounded-md bg-primary/10 p-2 text-primary">
            <ShieldCheck className="size-4" />
          </div>
          <div>
            <h2 className="font-semibold">
              {t("settings.allowEmailLogin")}
            </h2>
            <p className="text-sm text-muted-foreground">
              {t("settings.allowEmailLoginDescription")}
            </p>
          </div>
        </div>
        <Field>
          <FieldLabel
            htmlFor="allow-email-login"
            className="flex-row items-center text-sm font-normal"
          >
            <Switch 
                id="allow-email-login" 
                required 
                checked={allowEmailLogin} 
                disabled={saving}
                onCheckedChange={(checked: boolean) => handleEmailLoginChange({ target: { checked } } as React.ChangeEvent<HTMLInputElement>)}
              />
            {t("settings.admin.enableEmailLogin")}
          </FieldLabel>
          <FieldError>{settingsError}</FieldError>
        </Field>
      </section>

      <section className="border-b pb-7">
        <div className="mb-4">
          <h2 className="font-semibold">{t("settings.qrCodesIncludeUrl")}</h2>
          <p className="text-sm text-muted-foreground">{t("settings.qrCodesIncludeUrlDescription")}</p>
        </div>
        <Field>
          <FieldLabel htmlFor="qr-codes-include-url" className="flex-row items-center text-sm font-normal">
            <Switch id="qr-codes-include-url" checked={qrCodesIncludeUrl} disabled={saving || !settingsLoaded} onCheckedChange={(checked: boolean) => void handleQrCodesIncludeUrlChange(checked)} />
            {t("settings.admin.enableQrCodesIncludeUrl")}
          </FieldLabel>
        </Field>
      </section>
      </>}

      {menuSection === "modules" && <section className="border-b pb-7">
        {availableModules.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("settings.admin.modules.noAvailableModules")}</p>
        ) : (
          <div className="grid gap-3">
            {availableModules.map((module) => (
              <Field key={module.name}>
                <FieldLabel className="flex-row items-center text-sm font-normal gap-4 mt-1">
                  <Switch
                    checked={enabledModules.includes(module.name)}
                    disabled={saving}
                    onCheckedChange={(checked) => void handleModuleChange(module, checked)}
                  />
                  {moduleLabel(module)}
                </FieldLabel>
                <div className="grid gap-1 pl-12 text-sm text-muted-foreground">
                  {moduleDescription(module) && <p>{moduleDescription(module)}</p>}
                  {module.uses.length > 0 && (
                    <ul className="list-disc pl-5">
                      {module.uses.map((use) => (
                        <li key={use} className={use === "public-page" ? "font-semibold text-foreground" : undefined}>
                          {t(`settings.admin.modules.uses.${use}`)}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </Field>
            ))}
          </div>
        )}
      </section>}

      {menuSection === "maintenance" && <>
      <section className="flex items-center justify-between gap-4 border-b pb-7">
        <div>
          <h2 className="font-semibold">{t("settings.admin.backupTitle")}</h2>
          <p className="text-sm text-muted-foreground">{t("settings.admin.backupDescription")}</p>
          {backupError && <p className="mt-2 text-sm text-destructive">{backupError}</p>}
        </div>
        <Button type="button" variant="outline" onClick={() => void handleInstanceBackup()} disabled={backupLoading}>
          <Download /> {backupLoading ? t("settings.admin.backupLoading") : t("settings.admin.downloadBackup")}
        </Button>
      </section>

      <section className="border-b pb-7">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 className="font-semibold">{t("settings.admin.version.title")}</h2>
            <p className="text-sm text-muted-foreground">{t("settings.admin.version.description")}</p>
          </div>
          <Button type="button" variant="outline" onClick={() => void handleVersionCheck()} disabled={versionLoading}>
            <RefreshCw className={versionLoading ? "animate-spin" : ""} />
            {versionLoading ? t("settings.admin.version.checking") : t("settings.admin.version.checkButton")}
          </Button>
        </div>
        {versionError && <p role="alert" className="mt-3 text-sm text-destructive">{versionError}</p>}
        
        {versionCheck && (
          <div className="mt-4 grid gap-4 rounded-xl border bg-muted/20 p-4">
            <p className="text-sm">
              {versionCheck.newer_version_available
                ? t("settings.admin.version.updateAvailable", { version: versionCheck.latest_release?.tag_name ?? "" })
                : t("settings.admin.version.upToDate", { version: versionCheck.current_version })}
            </p>
            {versionCheck.changelog.map((release) => (
              <article key={release.tag_name} className="grid gap-2 border-t pt-4 first:border-0 first:pt-0">
                <div>
                  <h3 className="font-semibold">{release.name || release.tag_name}</h3>
                  {release.published_at && (
                    <p className="text-xs text-muted-foreground">
                      {new Date(release.published_at).toLocaleString(undefined, {
                        dateStyle: "medium",
                      })}
                    </p>
                  )}
                </div>
                {release.body ? <MarkdownContent source={release.body} /> : <p className="text-sm text-muted-foreground">{t("settings.admin.version.noNotes")}</p>}
              </article>
            ))}
            {versionCheck.changelog.length === 0 && (
              <p className="text-sm text-muted-foreground">{t("settings.admin.version.noChangelog")}</p>
            )}
          </div>
        )}
      </section>
      </>}

      {menuSection === "users" && <section>
        <div className="mb-4 flex items-end justify-between gap-4">
          <Button className="px-10" onClick={openAddForm}>
            <Plus />
            {t("settings.admin.addUser")}
          </Button>
        </div>

        {formOpen && (
          <form
            onSubmit={handleUserSubmit}
            className="mb-5 grid gap-4 rounded-xl border bg-muted/20 p-5 sm:grid-cols-2"
          >
            <div className="flex items-center justify-between sm:col-span-2">
              <h3 className="font-semibold">
                {editingUuid
                  ? t("settings.admin.editUser")
                  : t("settings.admin.newUser")}
              </h3>
              <Button
                type="button"
                size="icon-sm"
                variant="ghost"
                onClick={() => setFormOpen(false)}
                aria-label={t("settings.admin.cancel")}
              >
                <X />
              </Button>
            </div>

            <Field>
              <FieldLabel htmlFor="user-name">
                {t("settings.admin.name")}
              </FieldLabel>
              <Input
                id="user-name"
                required
                value={form.name}
                onChange={(event) =>
                  setForm({ ...form, name: event.target.value })
                }
              />
            </Field>

            <Field>
              <FieldLabel htmlFor="user-username">
                {t("settings.admin.username")}
              </FieldLabel>
              <Input
                id="user-username"
                required
                value={form.username}
                onChange={(event) =>
                  setForm({ ...form, username: event.target.value })
                }
              />
            </Field>

            {allowEmailLogin && (
              <Field>
                <FieldLabel htmlFor="user-email">
                  {t("settings.admin.email")}
                </FieldLabel>
                <Input
                  id="user-email"
                  type="email"
                  value={form.email}
                  onChange={(event) =>
                    setForm({ ...form, email: event.target.value })
                  }
                />
              </Field>
            )}

            <Field>
              <FieldLabel htmlFor="user-password">
                {t("settings.admin.password")}
              </FieldLabel>
              <Input
                id="user-password"
                type="password"
                required={!editingUuid}
                minLength={8}
                value={form.password}
                onChange={(event) =>
                  setForm({ ...form, password: event.target.value })
                }
              />
              <FieldDescription>
                {editingUuid && t("settings.admin.passwordHint")}
              </FieldDescription>
            </Field>

            <Field className="sm:col-span-2">
              <FieldLabel
                htmlFor="user-admin"
                className="flex-row items-center text-sm font-normal"
              >
                <input
                  id="user-admin"
                  type="checkbox"
                  checked={form.is_superuser}
                  onChange={(event) =>
                    setForm({
                      ...form,
                      is_superuser: event.target.checked,
                    })
                  }
                  className="size-4 accent-primary"
                />
                {t("settings.admin.administrator")}
              </FieldLabel>
            </Field>

            <FieldError className="sm:col-span-2">{userError}</FieldError>

            <div className="flex justify-end gap-2 sm:col-span-2">
              <Button
                type="button"
                variant="outline"
                onClick={() => setFormOpen(false)}
              >
                {t("settings.admin.cancel")}
              </Button>
              <Button type="submit" disabled={saving}>
                {t("settings.admin.saveUser")}
              </Button>
            </div>
          </form>
        )}

        <FieldError className="mb-3">{userError}</FieldError>

        <div className="overflow-hidden rounded-xl border">
          <table className="w-full text-left text-sm">
            <thead className="bg-muted/40 text-xs uppercase tracking-wide text-muted-foreground">
              <tr>
                <th className="px-4 py-3 font-medium">
                  {t("settings.admin.name")}
                </th>
                <th className="hidden px-4 py-3 font-medium sm:table-cell">
                  {t("settings.admin.username")}
                </th>
                <th className="px-4 py-3 font-medium">
                  {t("settings.admin.role")}
                </th>
                <th className="px-4 py-3 text-right font-medium">
                  {t("settings.admin.actions")}
                </th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {usersLoading ? (
                <tr>
                  <td
                    colSpan={4}
                    className="px-4 py-8 text-center text-muted-foreground"
                  >
                    {t("settings.admin.loadingUsers")}
                  </td>
                </tr>
              ) : users.length === 0 ? (
                <tr>
                  <td
                    colSpan={4}
                    className="px-4 py-8 text-center text-muted-foreground"
                  >
                    {t("settings.admin.noUsers")}
                  </td>
                </tr>
              ) : (
                users.map((user) => (
                  <tr
                    key={user.uuid}
                    className="transition-colors hover:bg-muted/20"
                  >
                    <td className="px-4 py-3">
                      <div className="font-medium">
                        {user.name || user.username}
                      </div>
                      {allowEmailLogin && (
                        <div className="text-xs text-muted-foreground">
                          {user.email || t("settings.admin.noEmail")}
                        </div>
                      )}
                    </td>
                    <td className="hidden px-4 py-3 text-muted-foreground sm:table-cell">
                      {user.username}
                    </td>
                    <td className="px-4 py-3">
                      {user.is_superuser ? (
                        <span className="inline-flex items-center gap-1 text-primary">
                          <ShieldCheck className="size-3.5" />
                          {t("settings.admin.administrator")}
                        </span>
                      ) : (
                        t("settings.admin.member")
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex justify-end gap-1">
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-sm"
                          onClick={() => openEditForm(user)}
                          aria-label={t("settings.admin.editUser")}
                        >
                          <Pencil />
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-sm"
                          onClick={() => handleDeleteUser(user)}
                          aria-label={t("settings.admin.deleteUser")}
                        >
                          <Trash2 />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>}
    </div>
  )
}
