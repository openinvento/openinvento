import { useCallback, useEffect, useRef, useState, type FormEvent, type MouseEvent } from "react"
import { useTranslation } from "react-i18next"
import { Link, useNavigate, useParams } from "react-router"
import { ArchiveIcon, BoxIcon, ImageIcon, PencilIcon, Trash2Icon, UserRoundCheckIcon, XIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import BaseScreen from "@/layouts/BaseScreen"
import { ApiError } from "@/utils/api/base"
import { getSelectedInventoryUuid, inventoryApi, setSelectedInventory, type InventoryUser } from "@/utils/api/inventory"

import { collectionErrorMessage, collectionsApi, type Candidate, type CollectionDetail, type EditMode } from "./api"
import EntryPicker from "./EntryPicker"

const selectClass = "h-9 rounded-md border border-input bg-transparent px-3 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50"

export default function CollectionPage() {
  const { collectionId = "" } = useParams()
  // A new page per collection keeps one collection's drafts off the next.
  return <CollectionView key={collectionId} uuid={collectionId} />
}

function CollectionView({ uuid }: { uuid: string }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [collection, setCollection] = useState<CollectionDetail | null>(null)
  const [notFound, setNotFound] = useState(false)
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState("")
  const [description, setDescription] = useState("")
  const [candidates, setCandidates] = useState<Candidate[]>([])
  const [picked, setPicked] = useState<Candidate | null>(null)
  const [members, setMembers] = useState<InventoryUser[]>([])
  const [newOwner, setNewOwner] = useState("")
  const coverInput = useRef<HTMLInputElement>(null)
  // A deletion that ends after leaving this page must not navigate away from the next one.
  const mounted = useRef(false)
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  // Translated when shown, so a language change doesn't load the collection again.
  const [loadError, setLoadError] = useState<unknown>(null)
  const [attempt, setAttempt] = useState(0)
  const [candidatesError, setCandidatesError] = useState<unknown>(null)
  const [candidatesAttempt, setCandidatesAttempt] = useState(0)
  const [membersError, setMembersError] = useState<unknown>(null)
  const [membersAttempt, setMembersAttempt] = useState(0)

  useEffect(() => {
    let active = true
    collectionsApi.get(uuid).then((loaded) => {
      if (active) setCollection(loaded)
    }).catch((err: unknown) => {
      if (!active) return
      if (err instanceof ApiError && err.status === 404) setNotFound(true)
      else setLoadError(err)
    })
    return () => { active = false }
  }, [uuid, attempt])

  const canEdit = collection?.permissions.can_edit ?? false
  const isOwner = collection?.permissions.is_owner ?? false
  const inventory = collection?.inventory

  useEffect(() => {
    if (!inventory || !canEdit) return
    let active = true
    collectionsApi.candidates(inventory)
      .then((loaded) => { if (active) setCandidates(loaded) })
      .catch((err: unknown) => { if (active) setCandidatesError(err) })
    return () => { active = false }
  }, [inventory, canEdit, candidatesAttempt])

  const ownerUuid = collection?.owner?.uuid

  useEffect(() => {
    if (!inventory || !isOwner) return
    let active = true
    inventoryApi.getMembership(inventory).then((membership) => {
      // The owner is the user here; the others are who it can be passed on to.
      if (active) setMembers(membership.members.filter((member) => member.uuid !== ownerUuid))
    }).catch((err: unknown) => { if (active) setMembersError(err) })
    return () => { active = false }
  }, [inventory, isOwner, ownerUuid, membersAttempt])

  const run = useCallback(async (action: () => Promise<CollectionDetail | void>, fallbackKey: string) => {
    setBusy(true)
    setError("")
    try {
      const updated = await action()
      if (updated) setCollection(updated)
      return true
    } catch (err) {
      setError(collectionErrorMessage(err, t, fallbackKey))
      return false
    } finally {
      setBusy(false)
    }
  }, [t])

  if (notFound) {
    return (
      <BaseScreen title={t("collections.notFound")}>
        <Link to="/app/collections" className="text-sm text-primary underline-offset-4 hover:underline">{t("collections.back")}</Link>
      </BaseScreen>
    )
  }
  if (!collection) {
    if (loadError === null) return <p className="text-sm text-muted-foreground">{t("collections.loading")}</p>
    return (
      <div className="flex flex-col items-start gap-3">
        <p className="rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm text-destructive" role="alert">{collectionErrorMessage(loadError, t, "collections.errors.loadOne")}</p>
        <Button type="button" variant="outline" onClick={() => { setLoadError(null); setAttempt((count) => count + 1) }}>{t("collections.retry")}</Button>
      </div>
    )
  }

  const current = collection
  const cover = collectionsApi.coverUrl(current)
  const inCollection = new Set(current.entries.map((entry) => entry.uuid))
  const freeCandidates = candidates.filter((candidate) => !inCollection.has(candidate.uuid))

  function startEditing() {
    setName(current.name)
    setDescription(current.description)
    setEditing(true)
  }

  async function saveDetails(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const saved = await run(() => collectionsApi.update(current.uuid, { name: name.trim(), description: description.trim() }), "collections.errors.save")
    if (saved) setEditing(false)
  }

  async function addPicked() {
    if (!picked) return
    const added = await run(() => collectionsApi.addEntries(current.uuid, [picked.uuid]), "collections.errors.addEntry")
    if (added) setPicked(null)
  }

  async function removeEntry(entry: string) {
    await run(async () => {
      await collectionsApi.removeEntry(current.uuid, entry)
      return collectionsApi.get(current.uuid)
    }, "collections.errors.removeEntry")
  }

  async function uploadCover(file: File | undefined) {
    if (file) await run(() => collectionsApi.uploadCover(current.uuid, file), "collections.errors.cover")
    if (coverInput.current) coverInput.current.value = ""
  }

  async function changeMode(mode: EditMode) {
    await run(() => collectionsApi.update(current.uuid, { edit_mode: mode }), "collections.errors.save")
  }

  async function transfer() {
    const member = members.find((candidate) => candidate.uuid === newOwner)
    if (!member || !window.confirm(t("collections.transferConfirm", { name: member.name || member.username }))) return
    const done = await run(() => collectionsApi.transfer(current.uuid, member.uuid), "collections.errors.transfer")
    if (done) setNewOwner("")
  }

  async function takeOver() {
    const taken = await run(() => collectionsApi.takeOver(current.uuid), "collections.errors.takeOver")
    // Somebody else may have been faster: load the collection again, so the page shows its owner.
    if (!taken) setAttempt((count) => count + 1)
  }

  async function remove() {
    if (!window.confirm(t("collections.deleteConfirm", { name: current.name }))) return
    const done = await run(() => collectionsApi.remove(current.uuid), "collections.errors.delete")
    if (done && mounted.current) navigate("/app/collections")
  }

  // Entry pages only load entries of the selected inventory, and this page also opens for a
  // collection of another one. That inventory is then selected before the entry opens.
  function openEntry(event: MouseEvent<HTMLAnchorElement>) {
    // Of the other buttons, only the middle one opens the entry, in a new tab.
    if (event.button > 1 || getSelectedInventoryUuid() === current.inventory) return
    setSelectedInventory(current.inventory)
    // A click that opens a new tab or window loads the page there. The selection counts for this one
    // too, so the areas in its sidebar have to be loaded again.
    if (event.button === 1 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      window.dispatchEvent(new Event("openinvento:inventory-moved"))
      return
    }
    // The mounted layout only loads the selected inventory on load, like the inventory switcher.
    event.preventDefault()
    window.location.assign(event.currentTarget.href)
  }

  const ownerName = current.owner ? (current.owner.name || current.owner.username) : null

  return (
    <BaseScreen
      title={current.name}
      eyebrow={t("modules.collections.name")}
      actions={canEdit && !editing ? (
        <Button type="button" variant="outline" onClick={startEditing}><PencilIcon />{t("collections.edit")}</Button>
      ) : undefined}
    >
      <div className="flex w-full flex-col gap-8">
        {error && <p className="rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm text-destructive" role="alert">{error}</p>}

        {cover && <img src={cover} alt="" className="max-h-72 w-full rounded-xl border object-cover" />}

        {editing ? (
          <form className="grid gap-4 rounded-xl border bg-card p-5" onSubmit={saveDetails}>
            <label className="grid gap-1.5 text-sm">
              {t("collections.name")}
              <Input value={name} maxLength={100} onChange={(event) => setName(event.target.value)} required />
            </label>
            <label className="grid gap-1.5 text-sm">
              {t("collections.description")}
              <Textarea value={description} maxLength={750} onChange={(event) => setDescription(event.target.value)} />
            </label>
            <div className="flex flex-wrap items-center gap-2">
              <input ref={coverInput} type="file" accept="image/png,image/jpeg" className="hidden" onChange={(event) => void uploadCover(event.target.files?.[0])} />
              <Button type="button" variant="outline" disabled={busy} onClick={() => coverInput.current?.click()}><ImageIcon />{cover ? t("collections.replaceCover") : t("collections.addCover")}</Button>
              {cover && <Button type="button" variant="outline" disabled={busy} onClick={() => void run(() => collectionsApi.removeCover(current.uuid), "collections.errors.cover")}><XIcon />{t("collections.removeCover")}</Button>}
            </div>
            <div className="flex gap-2">
              <Button type="submit" disabled={busy || !name.trim()}>{t("collections.save")}</Button>
              <Button type="button" variant="ghost" onClick={() => setEditing(false)}>{t("collections.cancel")}</Button>
            </div>
          </form>
        ) : current.description && (
          <p className="whitespace-pre-line text-muted-foreground">{current.description}</p>
        )}

        <section className="flex flex-col gap-3">
          <h2 className="text-lg font-semibold">{t("collections.entries")}</h2>
          {canEdit && candidatesError !== null && (
            <div className="flex flex-wrap items-center gap-2">
              <p className="rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm text-destructive" role="alert">{collectionErrorMessage(candidatesError, t, "collections.errors.candidates")}</p>
              <Button type="button" variant="outline" onClick={() => { setCandidatesError(null); setCandidatesAttempt((count) => count + 1) }}>{t("collections.retry")}</Button>
            </div>
          )}
          {canEdit && candidatesError === null && (
            <div className="flex flex-wrap items-center gap-2">
              <div className="min-w-64 flex-1"><EntryPicker candidates={freeCandidates} value={picked} onValueChange={setPicked} disabled={busy} /></div>
              <Button type="button" disabled={busy || !picked} onClick={() => void addPicked()}>{t("collections.addEntry")}</Button>
            </div>
          )}
          {current.entries.length === 0 ? (
            <div className="rounded-xl border border-dashed p-8 text-center text-sm text-muted-foreground">{t("collections.noEntries")}</div>
          ) : (
            <div className="overflow-hidden rounded-xl border">
              {current.entries.map((entry) => (
                <div key={entry.uuid} className="flex items-center justify-between gap-4 border-b p-3 last:border-b-0">
                  <Link to={entry.type === "box" ? `/app/boxes/${entry.uuid}` : `/app/articles/${entry.uuid}`} onClick={openEntry} onAuxClick={openEntry} className="flex min-w-0 items-center gap-3 hover:text-primary">
                    {entry.image ? (
                      <img src={entry.image} alt="" className="size-10 shrink-0 rounded-md object-cover" />
                    ) : (
                      <span className="flex size-10 shrink-0 items-center justify-center rounded-md bg-muted/40">
                        {entry.type === "box" ? <BoxIcon className="size-4 text-muted-foreground" /> : <ArchiveIcon className="size-4 text-muted-foreground" />}
                      </span>
                    )}
                    <span className="min-w-0">
                      <span className="block truncate font-medium">{entry.name}</span>
                      <span className="block truncate text-sm text-muted-foreground">{entry.location.length ? entry.location.join(" › ") : t("collections.noLocation")}</span>
                    </span>
                  </Link>
                  {canEdit && (
                    <Button type="button" variant="ghost" size="icon" disabled={busy} aria-label={t("collections.removeEntry", { name: entry.name })} onClick={() => void removeEntry(entry.uuid)}>
                      <XIcon />
                    </Button>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="grid gap-4 rounded-xl border bg-muted/15 p-5 text-sm">
          <h2 className="font-semibold">{t("collections.ownership")}</h2>
          <p>{ownerName ? t("collections.ownedBy", { name: ownerName }) : t("collections.noOwner")}</p>
          <p className="text-muted-foreground">{current.edit_mode === "shared" ? t("collections.modeSharedHint") : t("collections.modeOwnerHint")}</p>
          {current.permissions.can_take_over && (
            <Button type="button" variant="outline" className="justify-self-start" disabled={busy} onClick={() => void takeOver()}>
              <UserRoundCheckIcon />{t("collections.takeOver")}
            </Button>
          )}
          {isOwner && (
            <>
              <label className="grid gap-1.5">
                {t("collections.editMode")}
                <select className={selectClass} value={current.edit_mode} disabled={busy} onChange={(event) => void changeMode(event.target.value as EditMode)}>
                  <option value="shared">{t("collections.modeShared")}</option>
                  <option value="owner">{t("collections.modeOwner")}</option>
                </select>
              </label>
              <div className="grid gap-1.5">
                <label htmlFor={`collection-owner-${current.uuid}`}>{t("collections.transfer")}</label>
                {membersError !== null ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm text-destructive" role="alert">{collectionErrorMessage(membersError, t, "collections.errors.members")}</p>
                    <Button type="button" variant="outline" onClick={() => { setMembersError(null); setMembersAttempt((count) => count + 1) }}>{t("collections.retry")}</Button>
                  </div>
                ) : (
                  <div className="flex flex-wrap gap-2">
                    <select id={`collection-owner-${current.uuid}`} className={selectClass} value={newOwner} disabled={busy || members.length === 0} onChange={(event) => setNewOwner(event.target.value)}>
                      <option value="">{members.length ? t("collections.pickMember") : t("collections.noOtherMembers")}</option>
                      {members.map((member) => <option key={member.uuid} value={member.uuid}>{member.name || member.username}</option>)}
                    </select>
                    <Button type="button" variant="outline" disabled={busy || !newOwner} onClick={() => void transfer()}>{t("collections.transferButton")}</Button>
                  </div>
                )}
              </div>
              <Button type="button" variant="destructive" className="justify-self-start" disabled={busy} onClick={() => void remove()}>
                <Trash2Icon />{t("collections.delete")}
              </Button>
            </>
          )}
        </section>
      </div>
    </BaseScreen>
  )
}
