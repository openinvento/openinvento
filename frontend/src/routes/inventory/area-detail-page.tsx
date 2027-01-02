import { useCallback, useEffect, useState, type FormEvent } from "react"
import { ArrowLeft, Plus } from "lucide-react"
import { useTranslation } from "react-i18next"
import { Link, useNavigate, useParams } from "react-router"
import { ArticleCard, BoxCard } from "@/components/inventory/shared"
import { PrintContentsDialog } from "@/components/inventory/codes/print-contents-dialog"
import { ShelfSection } from "@/components/inventory/locations/ShelfSection"
import { EntryActionBar, EntryListHeader } from "@/components/inventory/shared/entry-action-bar"
import { InventoryModal } from "@/components/inventory/shared/inventory-modal"
import { BoxLocationFields, type BoxLocation } from "@/components/inventory/locations/box-location-fields"
import { DeleteBoxDialog } from "@/components/inventory/locations/delete-box-dialog"
import { Button } from "@/components/ui/button"
import { InventoryViewToggle } from "@/components/inventory/shared/view-mode"
import { InventoryDisplayOptions } from "@/components/inventory/shared/InventoryDisplayOptions"
import { useInventoryViewMode } from "@/hooks/use-inventory-view-mode"
import { InventoryDraggable, InventoryDropTarget } from "@/components/inventory/shared"
import { FloatingCreateButton } from "@/components/inventory/shared"
import {
  inventoryApi,
  type Area,
  type Article,
  type Box,
  type Shelf,
} from "@/utils/api/inventory"
import { useSelectedInventory } from "@/hooks/use-selected-inventory"
import { getBoxSummary } from "@/utils/boxes"
import { removeFavorite } from "@/utils/favorites"
import Slot from "@/slots/Slot"

type CreateKind = "box" | "shelf"

// The server decides whether the stock is low (field low_stock), the same rule as for the notifications.
function getLowStockBadge(article: Article, label: string) {
  return article.low_stock ? label : undefined
}

// The key gives every area a page of its own, so nothing of one stays when another one is opened.
export default function AreaDetailPage() {
  const { areaId } = useParams()
  return <AreaContents key={areaId} areaId={areaId} />
}

function AreaContents({ areaId }: { areaId: string | undefined }) {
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
  const [boxLocation, setBoxLocation] = useState<BoxLocation | null>(null)
  const [shelves, setShelves] = useState<Shelf[]>([])
  const [boxes, setBoxes] = useState<Box[]>([])
  const [articles, setArticles] = useState<Article[]>([])
  const [modal, setModal] = useState<{ kind: CreateKind; item?: Shelf | Box } | null>(null)
  const [boxPendingDeletion, setBoxPendingDeletion] = useState<Box | null>(null)
  const [printedShelf, setPrintedShelf] = useState<Shelf | null>(null)
  // What of the area itself the dialog changes
  const [editedField, setEditedField] = useState<"name" | "identifier" | null>(null)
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
      setShelves(scopedEntries.filter((item) => item.type === "shelf") as Shelf[])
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
      payload = modal.item
        ? { ...basePayload, ...boxLocation }
        : { ...basePayload, shelf: optional("shelf") }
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
  function openBoxEditor(box: Box) {
    setEditAreaId(box.area)
    setBoxLocation({ area: box.area, shelf: box.shelf, parent_box: box.parent_box })
    setModal({ kind: "box", item: box })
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

  async function updateArea(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!area || !editedField) return
    const value = new FormData(event.currentTarget).get(editedField)?.toString().trim()
    if (!value) return
    setSaving(true)
    setError("")
    try {
      await inventoryApi.update<Area>("areas", area.uuid, { [editedField]: value })
      setEditedField(null)
      // Loads this page again, and the sidebar with the names of the areas.
      window.dispatchEvent(new Event("openinvento:inventory-moved"))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t(editedField === "name" ? "navActions.errors.rename" : "navActions.errors.identifier"))
    } finally {
      setSaving(false)
    }
  }

  async function removeArea() {
    if (!area || !window.confirm(t("navActions.confirmDelete", { name: area.name }))) return
    setError("")
    try {
      await inventoryApi.remove("areas", area.uuid)
      removeFavorite(`area:${area.uuid}`)
      await navigate("/app/areas", { replace: true })
      window.dispatchEvent(new Event("openinvento:inventory-moved"))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("navActions.errors.delete"))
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
    
    <><EntryListHeader
      actions={
        <EntryActionBar
          entry={area}
          edit={{ label: t("navActions.rename"), onSelect: () => { setError(""); setEditedField("name") } }}
          onEditIdentifier={() => { setError(""); setEditedField("identifier") }}
          onDelete={() => void removeArea()}
        />
      }
      view={<>
        <InventoryViewToggle viewMode={viewMode} setViewMode={setViewMode} />
        <InventoryDisplayOptions viewMode={viewMode} setViewMode={setViewMode} showTags={showTags} setShowTags={changeShowTags} showStockCount={showStockCount} setShowStockCount={changeShowStockCount} />
      </>}
      create={<>
        <Button variant="outline" onClick={() => setModal({ kind: "shelf" })}><Plus /> {t("areas.detail.actions.shelf")}</Button>
        <Button variant="outline" onClick={() => setModal({ kind: "box" })}><Plus /> {t("areas.detail.actions.box")}</Button>
      </>}
    >
      <h1 className="text-3xl font-semibold tracking-tight">{area.name}</h1>
      <p className="mt-2 text-muted-foreground">{[
        t("areas.detail.summaryArticles", { count: articles.length }),
        t("areas.detail.summaryBoxes", { count: boxes.length }),
        t("areas.detail.summaryShelves", { count: shelves.length }),
      ].join(" · ")}</p>
    </EntryListHeader>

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
          onCreateArticle={() =>
            navigate(`/app/areas/${shelf.area}/articles/new?shelf=${shelf.uuid}`)
          }
          onPrintShelf={() => setPrintedShelf(shelf)}
          onEditShelf={() => {
            setEditAreaId(shelf.area)
            setModal({ kind: "shelf", item: shelf })
          }}
          onDeleteShelf={() =>
            void remove("shelves", shelf.uuid, shelf.name)
          }
          onOpenBox={(box) => navigate(`/app/boxes/${box.uuid}`)}
          onEditBox={openBoxEditor}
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

      {/* Only the outer boxes: an inner box is on the page of the box it is in. */}
      {boxes.filter((box) => box.shelf === null && box.parent_box === null).length > 0 && (
        <div>
          <h2 className="mb-3 text-lg font-semibold">{t("areas.detail.otherItems")}</h2>
          <div className={viewMode === "grid" ? "grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 2xl:grid-cols-6" : viewMode === "compact" ? "divide-y rounded-xl border bg-card" : "flex flex-col gap-2"}>
            {boxes
              .filter((box) => box.shelf === null && box.parent_box === null)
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
                      subtitle={getBoxSummary(t, box.uuid, boxes, articles)}
                      onOpen={() => navigate(`/app/boxes/${box.uuid}`)}
                      onRename={() => openBoxEditor(box)}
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

      {modal?.item?.type === "box" && boxLocation && (
        <BoxLocationFields box={modal.item} areas={allAreas} value={boxLocation} onChange={setBoxLocation} />
      )}

      {modal?.item?.type === "shelf" && <label className="grid gap-1.5 text-sm font-medium">
        {t("areas.detail.fields.area")}
        <select name="area" value={editAreaId} 
          onChange={(event) => {
            setEditAreaId(event.target.value)
          }} 
          className="h-10 rounded-lg border bg-background px-3 font-normal">
          
          {allAreas.map((option) => <option key={option.uuid} value={option.uuid}>{option.name}</option>)}
        </select>
      </label>}

      {modal?.kind === "box" && !modal.item && (
        <label className="grid gap-1.5 text-sm font-medium">
          {t("areas.detail.fields.shelf")}
          <select
            name="shelf"
            className="h-10 rounded-lg border bg-background px-3 font-normal"
          >
            <option value="">{t("areas.detail.notOnShelf")}</option>
            {shelves.map((shelf) => (
              <option key={shelf.uuid} value={shelf.uuid}>
                {shelf.name}
              </option>
            ))}
          </select>
        </label>
      )}

    </InventoryModal>

    <InventoryModal
      title={t(editedField === "identifier" ? "navActions.identifierTitle" : "navActions.renameTitle", { kind: t("navActions.area") })}
      open={editedField !== null}
      submitting={saving}
      onClose={() => setEditedField(null)}
      onSubmit={updateArea}
    >
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {editedField && (
        <label className="grid gap-1.5 text-sm font-medium">
          {t(`navActions.${editedField}`)}
          <input autoFocus name={editedField} maxLength={editedField === "identifier" ? 30 : undefined} defaultValue={area?.[editedField]} required className="h-10 rounded-lg border bg-background px-3 font-normal" />
        </label>
      )}
      {editedField === "identifier" && <p className="text-xs text-muted-foreground">{t("manageCodes.identifierPrintedHint")}</p>}
    </InventoryModal>

    <DeleteBoxDialog box={boxPendingDeletion} onClose={() => setBoxPendingDeletion(null)} onDeleted={load} />

    {printedShelf && <PrintContentsDialog entry={printedShelf} onClose={() => setPrintedShelf(null)} />}

    {area && <Slot name="entry-details" entryUuid={area.uuid} entryType="area" className="mt-8" />}
    {area && !modal && !editedField && !printedShelf && <FloatingCreateButton areaId={areaId} articleTo={`/app/areas/${areaId}/articles/new`} desktopOnly />}

  </section>)
}
