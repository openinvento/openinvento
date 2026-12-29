import { useEffect, useRef, useState, type FormEvent } from "react"
import { useTranslation } from "react-i18next"
import { Link, useNavigate } from "react-router"
import { LibraryBigIcon, PlusIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import BaseScreen from "@/layouts/BaseScreen"

import { collectionErrorMessage, collectionsApi, type Collection } from "./api"
import { useSelectedInventoryUuid } from "./useSelectedInventory"

/** The collections of the selected inventory, with a form to create one. */
export default function CollectionsPage() {
  const inventory = useSelectedInventoryUuid()
  // A new list per inventory, so one inventory's collections never show under another.
  return <CollectionsList key={inventory ?? ""} inventory={inventory} />
}

function CollectionsList({ inventory }: { inventory: string | null }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [collections, setCollections] = useState<Collection[]>([])
  const [loading, setLoading] = useState(Boolean(inventory))
  // Translated when shown, so a language change doesn't load the list again.
  const [loadError, setLoadError] = useState<unknown>(null)
  const [attempt, setAttempt] = useState(0)
  // A creation that ends after switching to another inventory must not navigate away from it.
  const mounted = useRef(false)
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])
  const [error, setError] = useState("")
  const [name, setName] = useState("")
  const [description, setDescription] = useState("")
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (!inventory) return
    let active = true
    collectionsApi.list(inventory).then((loaded) => {
      if (active) setCollections(loaded)
    }).catch((err: unknown) => {
      if (active) setLoadError(err)
    }).finally(() => {
      if (active) setLoading(false)
    })
    return () => { active = false }
  }, [inventory, attempt])

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!inventory || !name.trim()) return
    setSaving(true)
    setError("")
    try {
      const created = await collectionsApi.create({ inventory, name: name.trim(), description: description.trim() })
      if (mounted.current) navigate(`/app/collections/${created.uuid}`)
    } catch (err) {
      if (!mounted.current) return
      setError(collectionErrorMessage(err, t, "collections.errors.create"))
      setSaving(false)
    }
  }

  return (
    <BaseScreen title={t("modules.collections.name")} description={t("collections.pageDescription")}>
      <div className="flex w-full flex-col gap-8">
        {error && <p className="rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm text-destructive" role="alert">{error}</p>}

        <section className="flex flex-col gap-3">
          {loading ? <p className="text-sm text-muted-foreground">{t("collections.loading")}</p> : loadError !== null ? (
            <div className="flex flex-wrap items-center gap-2">
              <p className="rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm text-destructive" role="alert">{collectionErrorMessage(loadError, t, "collections.errors.load")}</p>
              <Button type="button" variant="outline" onClick={() => { setLoadError(null); setLoading(true); setAttempt((count) => count + 1) }}>{t("collections.retry")}</Button>
            </div>
          ) : collections.length === 0 ? (
            <div className="rounded-xl border border-dashed p-8 text-center text-sm text-muted-foreground">{t("collections.empty")}</div>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {collections.map((collection) => {
                const cover = collectionsApi.coverUrl(collection)
                return (
                  <Link key={collection.uuid} to={`/app/collections/${collection.uuid}`} className="group overflow-hidden rounded-xl border bg-card transition-colors hover:border-primary/50">
                    {cover ? (
                      <img src={cover} alt="" className="aspect-[3/1] w-full object-cover" />
                    ) : (
                      <div className="flex aspect-[3/1] w-full items-center justify-center bg-muted/40"><LibraryBigIcon className="size-6 text-muted-foreground" /></div>
                    )}
                    <div className="grid gap-1 p-4">
                      <p className="truncate font-medium group-hover:text-primary">{collection.name}</p>
                      {collection.description && <p className="line-clamp-2 text-sm text-muted-foreground">{collection.description}</p>}
                      <p className="text-xs text-muted-foreground">{t("collections.entryCount", { count: collection.entry_count })}</p>
                    </div>
                  </Link>
                )
              })}
            </div>
          )}
        </section>

        <section className="rounded-xl border bg-card p-5">
          <div className="mb-5 flex items-center gap-3">
            <PlusIcon className="size-5 text-primary" />
            <div>
              <h2 className="font-semibold">{t("collections.new")}</h2>
              <p className="text-sm text-muted-foreground">{t("collections.newHint")}</p>
            </div>
          </div>
          <form className="grid gap-4" onSubmit={handleCreate}>
            <label className="grid gap-1.5 text-sm">
              {t("collections.name")}
              <Input value={name} maxLength={100} onChange={(event) => setName(event.target.value)} required />
            </label>
            <label className="grid gap-1.5 text-sm">
              {t("collections.description")}
              <Textarea value={description} maxLength={750} onChange={(event) => setDescription(event.target.value)} />
            </label>
            <div>
              <Button type="submit" disabled={saving || !name.trim() || !inventory}>
                {saving ? t("collections.saving") : t("collections.create")}
              </Button>
            </div>
          </form>
        </section>
      </div>
    </BaseScreen>
  )
}
