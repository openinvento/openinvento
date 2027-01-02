import { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { Link } from "react-router"

import type { SlotProps } from "@/slots/slot-manager"

import { collectionErrorMessage, collectionsApi, type Collection } from "./api"

/** The collections of the entry's inventory, with a checkbox each to put the entry in or take it out. */
export default function CollectionsCard({ entryUuid, entryType }: SlotProps["entry-details"]) {
  if (entryType !== "article" && entryType !== "box") return null
  // Entry pages stay mounted when navigating to another entry; a new card keeps one entry's state off the next.
  return <EntryCollectionsCard key={entryUuid} entryUuid={entryUuid} />
}

function EntryCollectionsCard({ entryUuid }: { entryUuid: string }) {
  const { t } = useTranslation()
  const [collections, setCollections] = useState<Collection[] | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState("")
  // Translated when shown, so a language change doesn't load the card again.
  const [loadError, setLoadError] = useState<unknown>(null)

  useEffect(() => {
    let active = true
    collectionsApi.forEntry(entryUuid).then((loaded) => {
      if (active) setCollections(loaded)
    }).catch((err: unknown) => {
      if (active) setLoadError(err)
    })
    return () => { active = false }
  }, [entryUuid])

  async function toggle(collection: Collection, include: boolean) {
    setBusy(collection.uuid)
    setError("")
    try {
      if (include) await collectionsApi.addEntries(collection.uuid, [entryUuid])
      else await collectionsApi.removeEntry(collection.uuid, entryUuid)
      setCollections((current) => current?.map((item) => item.uuid === collection.uuid ? { ...item, has_entry: include } : item) ?? null)
    } catch (err) {
      setError(collectionErrorMessage(err, t, include ? "collections.errors.addEntry" : "collections.errors.removeEntry"))
    } finally {
      setBusy(null)
    }
  }

  if (collections === null) {
    return loadError !== null
      ? <p role="alert" className="text-sm text-destructive">{collectionErrorMessage(loadError, t, "collections.errors.load")}</p>
      : null
  }

  return (
    <section className="grid gap-3 rounded-xl border bg-muted/15 p-4 sm:p-5" aria-labelledby={`collections-${entryUuid}`}>
      <h2 id={`collections-${entryUuid}`} className="text-sm font-semibold">{t("modules.collections.name")}</h2>
      {collections.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          {t("collections.card.none")}{" "}
          <Link to="/app/collections" className="text-primary underline-offset-4 hover:underline">{t("collections.card.create")}</Link>
        </p>
      ) : (
        <ul className="grid gap-2">
          {collections.map((collection) => (
            <li key={collection.uuid} className="flex items-center justify-between gap-3 text-sm">
              <label className="flex items-center gap-2" title={collection.permissions.can_edit ? undefined : t("collections.card.readOnly")}>
                <input
                  type="checkbox"
                  checked={Boolean(collection.has_entry)}
                  disabled={busy !== null || !collection.permissions.can_edit}
                  onChange={(event) => void toggle(collection, event.target.checked)}
                />
                {collection.name}
              </label>
              <Link to={`/app/collections/${collection.uuid}`} className="text-xs text-muted-foreground underline-offset-4 hover:underline">{t("collections.card.open")}</Link>
            </li>
          ))}
        </ul>
      )}
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    </section>
  )
}
