import { useCallback, useEffect, useState, type FormEvent } from "react"
import { ArrowLeft, Plus } from "lucide-react"
import { useTranslation } from "react-i18next"
import { Link, useNavigate, useParams } from "react-router"
import { ArticleCard, BoxCard } from "@/components/inventory/entity-cards"
import { ShelfSection } from "@/components/inventory/ShelfSection"
import { InventoryModal } from "@/components/inventory/inventory-modal"
import { Button } from "@/components/ui/button"
import { InventoryViewToggle } from "@/components/inventory/view-mode"
import { InventoryDisplayOptions } from "@/components/inventory/InventoryDisplayOptions"
import { useInventoryViewMode } from "@/hooks/use-inventory-view-mode"
import { InventoryDraggable, InventoryDropTarget } from "@/components/inventory/inventory-dnd"
import { FloatingCreateButton } from "@/components/inventory/FloatingCreateButton"
import {
  inventoryApi,
  type Area,
  type Article,
  type Box,
  type Shelf,
} from "@/utils/api/inventory"
import { useSelectedInventory } from "@/hooks/use-selected-inventory"
import Slot from "@/slots/Slot"

type CreateKind = "box" | "shelf"

function getLowStockBadge(article: Article, label: string) {
  const minimumQuantity = article.field_values.find((field) => field.key === "minimum_quantity")?.value
  return article.stock_tracking &&
    typeof minimumQuantity === "number" &&
    article.quantity <= minimumQuantity
    ? label
    : undefined
}

export default function AreaDetailScreen() {
  const { areaId } = useParams()
  const navigate = useNavigate()
  const { t } = useTranslation()
  const { selectedInventory: inventory } = useSelectedInventory()
  const { viewMode, setViewMode } = useInventoryViewMode()
  const [showTags, setShowTags] = useState(() => window.localStorage.getItem("openinvento:inventory-show-tags") === "true")
  const [showStockCount, setShowStockCount] = useState(() => window.localStorage.getItem("openinvento:inventory-show-stock-count") !== "false")
  function changeShowTags(show: boolean) {
    window.localStorage.setItem("openinvento:inventory-show-tags", String(show))
    setShowTags(show)
  }
  function changeShowStockCount(show: boolean) {
    window.localStorage.setItem("openinvento:inventory-show-stock-count", String(show))
    setShowStockCount(show)
  }

  const [area, setArea] = useState<Area | null>(null)
  const [allAreas, setAllAreas] = useState<Area[]>([])
  const [editAreaId, setEditAreaId] = useState("")
  const [shelves, setShelves] = useState<Shelf[]>([])
  const [allShelves, setAllShelves] = useState<Shelf[]>([])
  const [boxes, setBoxes] = useState<Box[]>([])
  const [articles, setArticles] = useState<Article[]>([])
  const [modal, setModal] = useState<{ kind: CreateKind; item?: Shelf | Box } | null>(null)
  const [boxPendingDeletion, setBoxPendingDeletion] = useState<Box | null>(null)
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const [openShelves, setOpenShelves] = useState<Record<string, boolean>>({})

  // State is set only when the requests settle, never synchronously in the effect. The error is cleared
  // when a load succeeds instead of before it starts.
  const load = useCallback(() => {
    if (!areaId) return Promise.resolve()
    return Promise.all([
      inventoryApi.listAreas(),
      inventoryApi.listEntries({ within: areaId }),
    ]).then(([allAreas, scopedEntries]) => {
      setError("")
      setArea(allAreas.find((item) => item.uuid === areaId) ?? null)
      setAllAreas(allAreas)
      const scopedShelves = scopedEntries.filter((item) => item.type === "shelf") as Shelf[]
      setShelves(scopedShelves)
      setAllShelves(scopedShelves)
      setBoxes(scopedEntries.filter((item) => item.type === "box") as Box[])
      setArticles(scopedEntries.filter((item) => item.type === "article") as Article[])
    }, (reason: unknown) => {
      setError(reason instanceof Error ? reason.message : t("areas.detail.errors.load"))
    })
  }, [areaId, t])
  useEffect(() => {
    void load()
    window.addEventListener("openinvento:inventory-moved", load)
    return () => window.removeEventListener("openinvento:inventory-moved", load)
  }, [load])

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!modal || !inventory || !areaId) return
    const form = new FormData(event.currentTarget)
    const name = form.get("name")?.toString().trim()
    if (!name) return
    const optional = (key: string) => form.get(key)?.toString() || null
    const selectedArea = modal.item ? editAreaId : areaId
    if (!selectedArea) return
    const basePayload = {
      name,
      inventory: inventory.uuid,
      area: selectedArea,
    }

    let payload: Record<string, unknown> = basePayload

    if (modal.kind === "shelf") {
      payload = { ...basePayload }
    } else if (modal.kind === "box") {
      payload = {
        ...basePayload,
        shelf: optional("shelf"),
      }
      if (
        modal.item?.type === "box" &&
        selectedArea === modal.item.area &&
        payload.shelf === modal.item.shelf
      ) {
        payload.parent_box = modal.item.parent_box
      }
    }

    setSaving(true)
    try {
      if (modal.item) {
        await inventoryApi.update(
          modal.kind === "shelf" ? "shelves" : "boxes",
          modal.item.uuid,
          payload,
        )
      } else {
        await inventoryApi.create(
          modal.kind === "shelf"
            ? "shelves"
            : modal.kind === "box"
              ? "boxes"
              : "articles",
          payload,
        )
      }
      setModal(null)
      await load()
      window.dispatchEvent(new Event("openinvento:inventory-moved"))
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason.message
          : t("areas.detail.errors.save"),
      )
    } finally {
      setSaving(false)
    }
  }
  async function remove(kind: "articles" | "boxes" | "shelves", uuid: string, name: string) {
    if (!window.confirm(t("areas.detail.confirmDelete", { name }))) return
    try {
      await inventoryApi.remove(kind, uuid)
      await load()
      window.dispatchEvent(new Event("openinvento:inventory-moved"))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("areas.detail.errors.delete"))
    }
  }

  async function deleteBox(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!boxPendingDeletion) return
    const form = new FormData(event.currentTarget)
    const deleteContents = form.get("delete-contents") === "with"
    setSaving(true)
    setError("")
    try {
      await inventoryApi.remove("boxes", boxPendingDeletion.uuid, { delete_contents: deleteContents })
      setBoxPendingDeletion(null)
      await load()
      window.dispatchEvent(new Event("openinvento:inventory-moved"))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("areas.detail.errors.delete"))
    } finally {
      setSaving(false)
    }
  }

  if (!area && !error) {
    return <p className="text-muted-foreground">{t("areas.detail.loading")}</p>
  }
  return (
  <section className="w-full">
    {/* Area navigation */}
    <Link to="/app/areas" className="mb-5 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
      <ArrowLeft className="size-4" />
      {t("areas.detail.allAreas")}
    </Link>
    {error && <p className="mb-4 rounded-lg bg-destructive/10 p-3 text-sm text-destructive">{error}</p>}
    {area && 
    
    <><div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      {/* Area header and creation actions */}
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">{area.name}</h1>
        <p className="mt-2 text-muted-foreground">{[
          t("areas.detail.summaryArticles", { count: articles.length }),
          t("areas.detail.summaryBoxes", { count: boxes.length }),
          t("areas.detail.summaryShelves", { count: shelves.length }),
        ].join(" · ")}</p>
      </div>
    
      <div className="flex flex-wrap items-center gap-2">
      <InventoryViewToggle viewMode={viewMode} setViewMode={setViewMode} />
      <InventoryDisplayOptions viewMode={viewMode} setViewMode={setViewMode} showTags={showTags} setShowTags={changeShowTags} showStockCount={showStockCount} setShowStockCount={changeShowStockCount} />
      
      <Button className="p-4" variant="outline" onClick={() => setModal({ kind: "shelf" })}><Plus /> {t("areas.detail.actions.shelf")}</Button>
      <Button className="p-4" variant="outline" onClick={() => setModal({ kind: "box" })}><Plus /> {t("areas.detail.actions.box")}</Button>
      </div>
    </div>

    <InventoryDropTarget target={{ kind: "area", id: areaId ?? "" }}>

    <div className="space-y-6">
      {/* Articles can live directly in an area without a shelf. */}
      {articles.filter((article) => article.shelf === null && article.box === null).length > 0 && (
        <div>
          <h2 className="mb-3 text-lg font-semibold">{t("areas.detail.articles")}</h2>
          <div className={viewMode === "grid" ? "grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 2xl:grid-cols-6" : viewMode === "compact" ? "divide-y rounded-xl border bg-card" : "flex flex-col gap-2"}>
            {articles.filter((article) => article.shelf === null && article.box === null).map((article) => (
              <InventoryDraggable key={article.uuid} item={{ kind: "article", id: article.uuid }}>
                <ArticleCard
                  viewMode={viewMode}
                  tags={article.tags ?? article.tag_details}
                  showTags={showTags}
                  name={article.name}
                  articleIcon={article.icon}
                  articleImage={article.image}
                  subtitle={showStockCount ? t("areas.detail.inStock", { count: article.quantity }) : undefined}
                  badge={getLowStockBadge(article, t("areas.detail.lowStock"))}
                  onOpen={() => navigate(`/app/articles/${article.uuid}`)}
                  onRename={() => navigate(`/app/articles/${article.uuid}`)}
                  onDelete={() => void remove("articles", article.uuid, article.name)}
                />
              </InventoryDraggable>
            ))}
          </div>
        </div>
      )}

      {/* Shelves are optional containers for grouped inventory. */}
      {shelves.map((shelf) => (
        <ShelfSection
          key={shelf.uuid}
          shelf={shelf}
          viewMode={viewMode}
          showTags={showTags}
          showStockCount={showStockCount}
          boxes={boxes}
          articles={articles}
          isOpen={openShelves[shelf.uuid] !== false}
          onToggle={() =>
            setOpenShelves((state) => ({
              ...state,
              [shelf.uuid]: openShelves[shelf.uuid] === false,
            }))
          }
          onEditShelf={() => {
            setEditAreaId(shelf.area)
            setModal({ kind: "shelf", item: shelf })
          }}
          onDeleteShelf={() =>
            void remove("shelves", shelf.uuid, shelf.name)
          }
          onOpenBox={(box) => navigate(`/app/boxes/${box.uuid}`)}
          onEditBox={(box) => {
            setEditAreaId(box.area)
            setModal({ kind: "box", item: box })
          }}
          onDeleteBox={(box) =>
            setBoxPendingDeletion(box)
          }
          onOpenArticle={(article) =>
            navigate(`/app/articles/${article.uuid}`)
          }
          onDeleteArticle={(article) =>
            void remove("articles", article.uuid, article.name)
          }
        />
      ))}

      {boxes.filter((box) => box.shelf === null).length > 0 && (
        <div>
          <h2 className="mb-3 text-lg font-semibold">{t("areas.detail.otherItems")}</h2>
          <div className={viewMode === "grid" ? "grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 2xl:grid-cols-6" : viewMode === "compact" ? "divide-y rounded-xl border bg-card" : "flex flex-col gap-2"}>
            {boxes
              .filter((box) => box.shelf === null)
              .map((box) => (
                <InventoryDraggable
                  key={box.uuid}
                  item={{ kind: "box", id: box.uuid }}
                >
                  <InventoryDropTarget
                    target={{ kind: "box", id: box.uuid }}
                  >
                    <BoxCard
                      viewMode={viewMode}
                      name={box.name}
                      subtitle={t("areas.detail.articleCount", {
                        count: articles.filter(
                          (article) => article.box === box.uuid,
                        ).length,
                      })}
                      onOpen={() => navigate(`/app/boxes/${box.uuid}`)}
                      onRename={() => {
                        setEditAreaId(box.area)
                        setModal({ kind: "box", item: box })
                      }}
                      onDelete={() =>
                        setBoxPendingDeletion(box)
                      }
                    />
                  </InventoryDropTarget>
                </InventoryDraggable>
              ))}
          </div>
        </div>
      )}
    </div></InventoryDropTarget></>}

    {/* Create and edit inventory modal */}
    <InventoryModal
      title={modal ? t(`areas.detail.modal.${modal.item ? "edit" : "new"}`, { kind: t(`areas.detail.actions.${modal.kind}`) }) : ""}
      open={modal !== null}
      submitting={saving}
      onClose={() => setModal(null)}
      onSubmit={save}
    >
      <label className="grid gap-1.5 text-sm font-medium">
        {t("areas.detail.fields.name")}
        <input
          autoFocus
          name="name"
          defaultValue={modal?.item?.name}
          required
          className="h-10 rounded-lg border bg-background px-3 font-normal"
        />
      </label>

      {modal?.kind === "shelf" && modal.item && <Slot name="entry-details" entryUuid={modal.item.uuid} entryType="shelf" />}

      {modal?.item && <label className="grid gap-1.5 text-sm font-medium">
        {t("areas.detail.fields.area")}
        <select name="area" value={editAreaId} 
          onChange={(event) => {
            const newArea = event.target.value
            setEditAreaId(newArea);
            void inventoryApi.listShelves({ within: newArea }).then(setAllShelves).catch(() => setAllShelves([]))
          }} 
          className="h-10 rounded-lg border bg-background px-3 font-normal">
          
          {allAreas.map((option) => <option key={option.uuid} value={option.uuid}>{option.name}</option>)}
        </select>
      </label>}

      {modal?.kind !== "shelf" && (
        <label className="grid gap-1.5 text-sm font-medium">
          {t("areas.detail.fields.shelf")}
          <select
            name="shelf"
            defaultValue={modal?.item && "shelf" in modal.item ? modal.item.shelf ?? "" : ""}
            className="h-10 rounded-lg border bg-background px-3 font-normal"
          >
            <option value="">{t("areas.detail.notOnShelf")}</option>
            {allShelves.filter((shelf) => shelf.area === (modal?.item ? editAreaId : areaId)).map((shelf) => (
              <option key={shelf.uuid} value={shelf.uuid}>
                {shelf.name}
              </option>
            ))}
          </select>
        </label>
      )}

    </InventoryModal>

    <InventoryModal
      title={boxPendingDeletion ? t("areas.detail.deleteBoxTitle", { name: boxPendingDeletion.name }) : ""}
      open={boxPendingDeletion !== null}
      submitting={saving}
      submitLabel={t("areas.detail.deleteBox")}
      submittingLabel={t("areas.detail.deleting")}
      onClose={() => setBoxPendingDeletion(null)}
      onSubmit={deleteBox}
    >
      <p className="text-sm text-muted-foreground">{t("areas.detail.deleteBoxDescription")}</p>
      <fieldset className="grid gap-3">
        <legend className="sr-only">{t("areas.detail.deleteBoxChoice")}</legend>
        <label className="flex cursor-pointer gap-3 rounded-lg border p-3 has-checked:border-primary has-checked:bg-primary/5">
          <input autoFocus type="radio" name="delete-contents" value="keep" defaultChecked className="mt-1" />
          <span>
            <span className="block font-medium">{t("areas.detail.deleteBoxKeepContents")}</span>
            <span className="block text-sm text-muted-foreground">{t("areas.detail.deleteBoxKeepContentsDescription")}</span>
          </span>
        </label>
        <label className="flex cursor-pointer gap-3 rounded-lg border p-3 has-checked:border-destructive has-checked:bg-destructive/5">
          <input type="radio" name="delete-contents" value="with" className="mt-1" />
          <span>
            <span className="block font-medium">{t("areas.detail.deleteBoxWithContents")}</span>
            <span className="block text-sm text-muted-foreground">{t("areas.detail.deleteBoxWithContentsDescription")}</span>
          </span>
        </label>
      </fieldset>
    </InventoryModal>

    {area && <Slot name="entry-details" entryUuid={area.uuid} entryType="area" className="mt-8" />}
    {area && !modal && <FloatingCreateButton areaId={areaId} articleTo={`/app/areas/${areaId}/articles/new`} />}

  </section>)
}
