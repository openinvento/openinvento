import { useCallback, useEffect, useState, type FormEvent } from "react"
import { ArrowLeft, Plus } from "lucide-react"
import { useTranslation } from "react-i18next"
import { Link, useNavigate, useParams } from "react-router"
import { ArticleCard, BoxCard } from "@/components/inventory/shared"
import { EntryActionBar, EntryListHeader } from "@/components/inventory/shared/entry-action-bar"
import { InventoryModal } from "@/components/inventory/shared/inventory-modal"
import { BoxLocationFields, type BoxLocation } from "@/components/inventory/locations/box-location-fields"
import { DeleteBoxDialog } from "@/components/inventory/locations/delete-box-dialog"
import { Button } from "@/components/ui/button"
import { MarkdownContent } from "@/components/ui/markdown-content"
import { MarkdownEditor } from "@/components/ui/markdown-editor"
import { InventoryViewToggle } from "@/components/inventory/shared/view-mode"
import { useInventoryViewMode } from "@/hooks/use-inventory-view-mode"
import { InventoryDraggable, InventoryDropTarget } from "@/components/inventory/shared"
import { FloatingCreateButton } from "@/components/inventory/shared"
import { inventoryApi, type Area, type Article, type Box } from "@/utils/api/inventory"
import { getBoxSummary } from "@/utils/boxes"
import Slot from "@/slots/Slot"
import { TagSelector } from "@/components/inventory/categories/tag-selector"
import type { Tag } from "@/utils/api/inventory"

function getLowStockBadge(article: Article, label: string) {
  const minimumQuantity = article.field_values.find((field) => field.key === "minimum_quantity")?.value
  return article.stock_tracking && typeof minimumQuantity === "number" && article.quantity <= minimumQuantity
    ? label
    : undefined
}

// The key gives every box a page of its own, so nothing of an outer box stays when an inner one is opened.
export default function BoxPage() {
  const { boxId } = useParams()
  return <BoxContents key={boxId} boxId={boxId} />
}

function BoxContents({ boxId }: { boxId: string | undefined }) {
  const navigate = useNavigate()
  const { t } = useTranslation()

  const { viewMode, setViewMode } = useInventoryViewMode()
  const [box, setBox] = useState<Box | null>(null)
  // Everything inside the box on any level; the boxes also include the ones around it.
  const [boxes, setBoxes] = useState<Box[]>([])
  const [articles, setArticles] = useState<Article[]>([])
  const [areas, setAreas] = useState<Area[]>([])
  const [error, setError] = useState("")
  const [identifierOpen, setIdentifierOpen] = useState(false)
  const [createOpen, setCreateOpen] = useState(false)
  // The box itself or one directly in it
  const [editedBox, setEditedBox] = useState<Box | null>(null)
  const [location, setLocation] = useState<BoxLocation | null>(null)
  const [editedDescription, setEditedDescription] = useState("")
  const [boxPendingDeletion, setBoxPendingDeletion] = useState<Box | null>(null)
  const [saving, setSaving] = useState(false)
  const [tags, setTags] = useState<Tag[]>([])
  const [selectedTags, setSelectedTags] = useState<string[]>([])

  // State is set only when the requests settle, never synchronously in the effect. The error is cleared
  // when a load succeeds instead of before it starts.
  const load = useCallback(() => {
    if (!boxId) return Promise.resolve()
    return Promise.all([
      // With the ancestors, which have the area and the outer box.
      inventoryApi.listEntries({ within: boxId, includeAncestors: true }),
      inventoryApi.listAreas(),
      inventoryApi.listTags(),
    ]).then(([entries, allAreas, allTags]) => {
      const allBoxes = entries.filter((entry) => entry.type === "box") as Box[]
      const currentBox = allBoxes.find((item) => item.uuid === boxId) ?? null
      setError("")
      setBox(currentBox)
      setBoxes(allBoxes)
      setArticles(entries.filter((entry) => entry.type === "article") as Article[])
      setAreas(allAreas)
      setTags(allTags)
    }, (reason: unknown) => {
      setError(reason instanceof Error ? reason.message : t("boxes.errors.load"))
    })
  }, [boxId, t])

  function openEditor(item: Box) {
    setSelectedTags(item.tags?.map((tag) => tag.uuid) ?? [])
    setLocation({ area: item.area, shelf: item.shelf, parent_box: item.parent_box })
    setEditedDescription(item.description ?? "")
    setError("")
    setEditedBox(item)
  }

  async function updateBox(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!editedBox || !location) return
    const form = new FormData(event.currentTarget)
    const name = form.get("name")?.toString().trim()
    if (!name) return
    const description = form.get("description")?.toString() ?? ""
    setSaving(true)
    setError("")
    try {
      await inventoryApi.update<Box>("boxes", editedBox.uuid, { name, description, ...location, tags: selectedTags })
      setEditedBox(null)
      await load()
      window.dispatchEvent(new Event("openinvento:inventory-moved"))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("boxes.errors.edit"))
    } finally {
      setSaving(false)
    }
  }

  async function createBox(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!box) return
    const name = new FormData(event.currentTarget).get("name")?.toString().trim()
    if (!name) return
    setSaving(true)
    setError("")
    try {
      await inventoryApi.create<Box>("boxes", { name, inventory: box.inventory, parent_box: box.uuid })
      setCreateOpen(false)
      await load()
      window.dispatchEvent(new Event("openinvento:inventory-moved"))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("areas.detail.errors.save"))
    } finally {
      setSaving(false)
    }
  }

  useEffect(() => {
    void load()
    window.addEventListener("openinvento:inventory-moved", load)
    return () => window.removeEventListener("openinvento:inventory-moved", load)
  }, [load])

  async function remove(article: Article) {
    if (!window.confirm(t("boxes.confirmDelete", { name: article.name }))) return
    try {
      await inventoryApi.remove("articles", article.uuid)
      await load()
      window.dispatchEvent(new Event("openinvento:inventory-moved"))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("boxes.errors.delete"))
    }
  }

  async function updateIdentifier(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!box) return
    const identifier = new FormData(event.currentTarget).get("identifier")?.toString().trim()
    if (!identifier) return
    setSaving(true)
    setError("")
    try {
      const updated = await inventoryApi.update<Box>("boxes", box.uuid, { identifier })
      setBox(updated)
      setIdentifierOpen(false)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("boxes.errors.identifier"))
    } finally {
      setSaving(false)
    }
  }

  const innerBoxes = boxes.filter((item) => item.parent_box === boxId)
  const directArticles = articles.filter((article) => article.box === boxId)
  const outerBox = boxes.find((item) => item.uuid === box?.parent_box)
  const parentPath = outerBox ? `/app/boxes/${outerBox.uuid}` : box?.area ? `/app/areas/${box.area}` : "/app/areas"
  const listClassName = viewMode === "list" ? "flex flex-col gap-2" : "grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 2xl:grid-cols-6"

  if (!box && !error) return <p className="text-muted-foreground">{t("boxes.loading")}</p>

  return (
    <section className="w-full">
      <Link to={parentPath} className="mb-5 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-4" />
        {outerBox ? t("boxes.backToBox", { name: outerBox.name }) : t("boxes.backToArea")}
      </Link>
      {error && <p className="mb-4 rounded-lg bg-destructive/10 p-3 text-sm text-destructive">{error}</p>}
      {box && <>
        <EntryListHeader
          actions={
            <EntryActionBar
              entry={box}
              edit={{ label: t("boxes.editBox"), onSelect: () => openEditor(box) }}
              onEditIdentifier={() => { setError(""); setIdentifierOpen(true) }}
              onDelete={() => setBoxPendingDeletion(box)}
            />
          }
          view={<InventoryViewToggle viewMode={viewMode} setViewMode={setViewMode} />}
          create={
            <Button variant="outline" onClick={() => { setError(""); setCreateOpen(true) }}>
              <Plus />
              {t("areas.detail.actions.box")}
            </Button>
          }
        >
          <h1 className="text-3xl font-semibold tracking-tight">{box.name}</h1>
          <p className="mt-2 text-muted-foreground">{getBoxSummary(t, box.uuid, boxes, articles)}</p>
          {box.description?.trim() && (
            <div className="mt-2 max-w-3xl text-sm text-muted-foreground">
              <MarkdownContent source={box.description} />
            </div>
          )}
        </EntryListHeader>
        {innerBoxes.length > 0 && (
          <div className="mb-6">
            <h2 className="mb-3 text-lg font-semibold">{t("boxes.innerBoxes")}</h2>
            <div className={listClassName}>
              {innerBoxes.map((innerBox) => (
                <InventoryDraggable key={innerBox.uuid} item={{ kind: "box", id: innerBox.uuid }}>
                  <InventoryDropTarget target={{ kind: "box", id: innerBox.uuid }}>
                    <BoxCard
                      viewMode={viewMode}
                      name={innerBox.name}
                      subtitle={getBoxSummary(t, innerBox.uuid, boxes, articles)}
                      onOpen={() => navigate(`/app/boxes/${innerBox.uuid}`)}
                      onRename={() => openEditor(innerBox)}
                      onDelete={() => setBoxPendingDeletion(innerBox)}
                    />
                  </InventoryDropTarget>
                </InventoryDraggable>
              ))}
            </div>
          </div>
        )}
        {innerBoxes.length > 0 && directArticles.length > 0 && <h2 className="mb-3 text-lg font-semibold">{t("areas.detail.articles")}</h2>}
        {directArticles.length > 0 && (
          <div className={listClassName}>
            {directArticles.map((article) => 
            <InventoryDraggable key={article.uuid} item={{ kind: "article", id: article.uuid }}>
                <ArticleCard viewMode={viewMode} name={article.name} articleIcon={article.icon} articleImage={article.image}
                  subtitle={t("areas.detail.inStock", { count: article.quantity })} 
                  badge={getLowStockBadge(article, t("areas.detail.lowStock"))} 
                  onOpen={() => navigate(`/app/articles/${article.uuid}`)} 
                  onRename={() => navigate(`/app/articles/${article.uuid}`)} 
                  onDelete={() => void remove(article)} 
                />
            </InventoryDraggable>)}
          </div>
        )}
        {innerBoxes.length === 0 && directArticles.length === 0 && (
          <p className="rounded-2xl border border-dashed bg-muted/20 p-8 text-center text-sm text-muted-foreground">{t("boxes.empty")}</p>
        )}
        <Slot name="entry-details" entryUuid={box.uuid} entryType="box" className="mt-8" />
      </>}
      {box?.area && !identifierOpen && !createOpen && !editedBox && !boxPendingDeletion && <FloatingCreateButton areaId={box.area} boxId={box.uuid} articleTo={`/app/areas/${box.area}/articles/new?box=${box.uuid}`} desktopOnly />}
      {box && (
        <InventoryModal
          title={t("boxes.identifierTitle")}
          open={identifierOpen}
          submitting={saving}
          onClose={() => setIdentifierOpen(false)}
          onSubmit={updateIdentifier}
        >
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}
          <label className="grid gap-1.5 text-sm font-medium">
            {t("navActions.identifier")}
            <input
              autoFocus
              name="identifier"
              maxLength={30}
              defaultValue={box.identifier}
              required
              className="h-10 rounded-lg border bg-background px-3 font-normal"
            />
          </label>
          <p className="text-xs text-muted-foreground">
            {t("manageCodes.identifierPrintedHint")}
          </p>
        </InventoryModal>
      )}

      <InventoryModal
        title={t("areas.detail.modal.new", { kind: t("areas.detail.actions.box") })}
        open={createOpen}
        submitting={saving}
        onClose={() => setCreateOpen(false)}
        onSubmit={createBox}
      >
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <label className="grid gap-1.5 text-sm font-medium">
          {t("navActions.name")}
          <input autoFocus name="name" maxLength={120} required className="h-10 rounded-lg border bg-background px-3 font-normal" />
        </label>
      </InventoryModal>

      <DeleteBoxDialog
        box={boxPendingDeletion}
        onClose={() => setBoxPendingDeletion(null)}
        onDeleted={async () => {
          // Without the box itself there is no page to show.
          if (boxPendingDeletion?.uuid === boxId) await navigate(parentPath, { replace: true })
          else await load()
        }}
      />

      {editedBox && location && (
        <InventoryModal
          title={t("boxes.editTitle")}
          open
          submitting={saving}
          onClose={() => setEditedBox(null)}
          onSubmit={updateBox}
        >
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}
          <label className="grid gap-1.5 text-sm font-medium">
            {t("navActions.name")}
            <input
              autoFocus
              name="name"
              maxLength={120}
              defaultValue={editedBox.name}
              required
              className="h-10 rounded-lg border bg-background px-3 font-normal"
            />
          </label>
          <div className="grid gap-1.5 text-sm font-medium">
            <p>{t("articles.page.fields.description")}</p>
            <MarkdownEditor
              name="description"
              label={t("articles.page.fields.description")}
              value={editedDescription}
              onChange={setEditedDescription}
              showApplyButton={false}
            />
          </div>
          <BoxLocationFields box={editedBox} areas={areas} value={location} onChange={setLocation} />
          <TagSelector
            tags={tags}
            value={selectedTags}
            onChange={setSelectedTags}
          />
        </InventoryModal>
      )}

    </section>
  )
}
