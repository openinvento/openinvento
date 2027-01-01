import { useCallback, useEffect, useEffectEvent, useId, useState, type ChangeEvent, type FormEvent } from "react"
import { ArrowLeft, Download, FileText, Info, Paperclip, Plus, Save, Tags, Trash2, Upload } from "lucide-react"
import { Link, useBlocker, useNavigate, useParams } from "react-router"
import { Button } from "@/components/ui/button"
import { Popover, PopoverContent, PopoverDescription, PopoverTrigger } from "@/components/ui/popover"
import { Switch } from "@/components/ui/switch"
import { EntryActionBar } from "@/components/inventory/shared/entry-action-bar"
import { useTouchLayout } from "@/hooks/use-touch-layout"
import { removeFavorite } from "@/utils/favorites"
import { ArticleIconPicker } from "@/components/inventory/articles/article-icon-picker"
import { getArticleIcon } from "@/utils/article-icons"
import { ImageUploadField } from "@/components/inventory/articles/image-upload-field"
import { BarcodeListField } from "@/components/inventory/articles/barcode-list-field"
import { MarkdownEditor } from "@/components/ui/markdown-editor"
import { CategoryFields } from "@/components/inventory/categories/category-fields"
import { barcodesPayload, toBarcodeDrafts, type BarcodeDraft } from "@/utils/barcodes"
import { FullscreenImagePreview } from "@/components/inventory/articles/fullscreen-image-preview"
import { ArticleImageGallery } from "@/components/inventory/articles/article-image-gallery"
import { inventoryApi, type Area, type Article, type ArticleAttachment, type ArticleCategory, type CategoryField, type Box, type Shelf } from "@/utils/api/inventory"
import { fieldInputName, reminderInputName } from "@/utils/field-values"
import { getCategoryLabel, getFieldLabel } from "@/utils/i18n-labels"
import { useTranslation } from "react-i18next"
import { compressArticleImage } from "@/utils/article-image"
import { getMediaUrl } from "@/utils/api/base"
import Slot from "@/slots/Slot"
import { TagSelector } from "@/components/inventory/categories/tag-selector"
import type { Tag } from "@/utils/api/inventory"
import { getBoxOptions } from "@/utils/boxes"

// A link can lead from one article to another. The key starts over then, because the form keeps its values otherwise.
export default function ArticlePage() {
  const { articleId } = useParams()
  return <ArticleDetails key={articleId} articleId={articleId} />
}

function ArticleDetails({ articleId }: { articleId: string | undefined }) {
  const navigate = useNavigate()
  const {t} = useTranslation()
  const touch = useTouchLayout()

  const [article, setArticle] = useState<Article | null>(null)
  const [areas, setAreas] = useState<Area[]>([])
  const [shelves, setShelves] = useState<Shelf[]>([])
  const [boxes, setBoxes] = useState<Box[]>([])
  const [categories, setCategories] = useState<ArticleCategory[]>([])
  const [categoryFields, setCategoryFields] = useState<CategoryField[]>([])
  const [globalFields, setGlobalFields] = useState<CategoryField[]>([])
  const [selectedGlobalFieldIds, setSelectedGlobalFieldIds] = useState<Set<string>>(new Set())
  const [removedGlobalFieldIds, setRemovedGlobalFieldIds] = useState<Set<string>>(new Set())
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)
  const [stockTracking, setStockTracking] = useState(false)
  const [description, setDescription] = useState("")

  const [selectedArea, setSelectedArea] = useState<string | null>(null)
  const [selectedCategory, setSelectedCategory] = useState<string | null>(null)
  const [selectedShelf, setSelectedShelf] = useState<string | null>(null)
  const [selectedBox, setSelectedBox] = useState<string | null>(null)
  const [selectedIcon, setSelectedIcon] = useState<string | null>(null)
  const [image, setImage] = useState<File | null>(null)
  const [imageChanged, setImageChanged] = useState(false)
  const [imagePreview, setImagePreview] = useState<string | null>(null)
  const [barcodes, setBarcodes] = useState<BarcodeDraft[]>([])
  const [tags, setTags] = useState<Tag[]>([])
  const [selectedTags, setSelectedTags] = useState<string[]>([])
  const [attachments, setAttachments] = useState<ArticleAttachment[]>([])
  const [attachmentBusy, setAttachmentBusy] = useState(false)
  const attachmentInputId = useId()
  const imageInputId = useId()
  const [unsavedChanges, setUnsavedChanges] = useState(false)
  const [pendingNavigation, setPendingNavigation] = useState<string | null>(null)
  // React Router calls this when a navigation starts, so the warning is set like in an event handler.
  const shouldBlock = useCallback(() => {
    if (!unsavedChanges) return false
    setError(t("articles.page.errors.unsavedChanges"))
    return true
  }, [t, unsavedChanges])
  const blocker = useBlocker(shouldBlock)

  useEffect(() => {
    if (blocker.state === "blocked") blocker.reset()
  }, [blocker])

  useEffect(() => {
    if (!unsavedChanges) return
    const warnBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault()
      event.returnValue = ""
    }
    window.addEventListener("beforeunload", warnBeforeUnload)
    return () => window.removeEventListener("beforeunload", warnBeforeUnload)
  }, [unsavedChanges])

  // Navigates once the saved state has rendered, so the blocker no longer sees unsaved changes. The target
  // is always another route, which unmounts this page, so pendingNavigation needs no reset.
  useEffect(() => {
    if (!pendingNavigation || unsavedChanges) return
    navigate(pendingNavigation)
  }, [navigate, pendingNavigation, unsavedChanges])

  // Error texts only: a change of the language must not reload the article and drop unsaved edits.
  const translate = useEffectEvent((key: string) => t(key))
  useEffect(() => { void (async () => { 
    try {
      if (!articleId) throw new Error(translate("articles.page.errors.load"))
      const [fetchedArticle, fetchedAreas, fetchedCategories, fetchedFields, fetchedTags] = await Promise.all([
        inventoryApi.getEntry<Article>(articleId),
        inventoryApi.listAreas(),
        inventoryApi.listCategories(),
        inventoryApi.listCategoryFields(),
        inventoryApi.listTags(),
      ])
      const [nextShelves, nextBoxes] = fetchedArticle?.area
        ? await Promise.all([
            inventoryApi.listShelves({ within: fetchedArticle.area }),
            inventoryApi.listBoxes({ within: fetchedArticle.area }),
          ])
        : [[], []]
      setArticle(fetchedArticle)
      setDescription(fetchedArticle?.description ?? "")
      setStockTracking(fetchedArticle?.stock_tracking ?? false)
      setSelectedArea(fetchedArticle?.area ?? null)
      setSelectedCategory(fetchedArticle?.category ?? null)
      setSelectedShelf(fetchedArticle?.shelf ?? null)
      setSelectedBox(fetchedArticle?.box ?? null)
      setSelectedIcon(fetchedArticle?.icon ?? null)
      setBarcodes(toBarcodeDrafts(fetchedArticle?.barcodes))
      setTags(fetchedTags)
      setSelectedTags(fetchedArticle?.tag_details?.map((tag) => tag.uuid) ?? [])
      setAreas(fetchedAreas);
      setShelves(nextShelves); 
      setBoxes(nextBoxes)
      setCategories(fetchedCategories)
      setCategoryFields(fetchedFields.filter((field) => field.category !== null))
      const fetchedGlobalFields = fetchedFields.filter((field) => field.category === null)
      setGlobalFields(fetchedGlobalFields)
      setSelectedGlobalFieldIds(new Set(
        fetchedGlobalFields
          .filter((field) => fetchedArticle?.field_values.some((value) => value.field === field.uuid))
          .map((field) => field.uuid),
      ))
      setRemovedGlobalFieldIds(new Set())
      // Load attachments last: if this fails, the form still holds the article's location and category,
      // so saving another change doesn't clear them.
      if (fetchedArticle) setAttachments(await inventoryApi.listArticleAttachments(fetchedArticle.uuid))
    }
    catch (reason) {
      setError(reason instanceof Error ? reason.message : translate("articles.page.errors.load")) } })()
    }, [articleId])
  
  
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!article) return
    const formElement = event.currentTarget
    const form = new FormData(formElement)
    const value = (key: string) => form.get(key)?.toString() || null
    setSaving(true); setError("")
    try {
      const activeFieldIds = new Set(articleFields.map((field) => field.uuid))
      const fieldValues = [
        ...article.field_values.filter((fieldValue) =>
          !activeFieldIds.has(fieldValue.field) && !removedGlobalFieldIds.has(fieldValue.field),
        ),
        ...articleFields.flatMap((field) => {
          const previous = article.field_values.find((fieldValue) => fieldValue.field === field.uuid)
          const valueControl = formElement.elements.namedItem(fieldInputName(field))
          const notifyControl = formElement.elements.namedItem(reminderInputName(field))
          if (!valueControl && !previous) return []

          const rawValue = form.get(fieldInputName(field))?.toString()
          const value = !valueControl
            ? previous?.value ?? null
            : field.field_type === "boolean"
              ? rawValue === "true"
              : field.field_type === "number"
                ? rawValue ? Number(rawValue) : null
                : rawValue ?? ""
          const notifyOnDate = field.field_type !== "date"
            ? false
            : notifyControl
              ? form.get(reminderInputName(field)) === "true"
              : previous?.notify_on_date ?? false

          return [{ field: field.uuid, key: field.key, value, notify_on_date: notifyOnDate }]
        }),
      ]
      const payload = new FormData()
      payload.append("name", form.get("name")?.toString().trim() || "")
      payload.append("identifier", form.get("identifier")?.toString().trim() || "")
      payload.append("description", form.get("description")?.toString() || "")
      payload.append("quantity", form.get("quantity")?.toString() || "0")
      payload.append("stock_tracking", String(stockTracking))
      payload.append("area", value("area") || "")
      payload.append("shelf", value("shelf") || "")
      payload.append("box", value("box") || "")
      payload.append("category", value("category") || "")
      payload.append("field_values", JSON.stringify(fieldValues))
      payload.append("tags", JSON.stringify(selectedTags))
      payload.append("field_values_remove_input", JSON.stringify([...removedGlobalFieldIds]))
      payload.append("barcodes_input", barcodesPayload(barcodes))
      payload.append("icon", selectedIcon || "")
      if (image) payload.append("image", image)
      else if (imageChanged) payload.append("image", "")

      const next = await inventoryApi.update<Article>("articles", article.uuid, payload)

      setUnsavedChanges(false)
      setArticle(next);
      setBarcodes(toBarcodeDrafts(next.barcodes))
      window.dispatchEvent(new Event("openinvento:inventory-moved"))

      // Redirect to the area page if the article was saved successfully
      setPendingNavigation(next.box ? `/app/boxes/${next.box}` : next.area ? `/app/areas/${next.area}` : "/app/areas")

    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("articles.page.errors.save")) 
    }
    finally { setSaving(false) }
  }

  async function chooseImage(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    if (!file) return
    try {
      const compressed = await compressArticleImage(file)
      setImage(compressed)
      setImagePreview(URL.createObjectURL(compressed))
      setImageChanged(true)
      setError("")
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("imageUpload.processError"))
      event.target.value = ""
    }
  }

  function removeImage() {
    setImage(null)
    setImagePreview(null)
    setImageChanged(true)
    setUnsavedChanges(true)
  }

  async function uploadAttachment(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ""
    if (!file || !article) return
    setAttachmentBusy(true)
    setError("")
    try {
      const uploaded = await inventoryApi.uploadArticleAttachment(article.uuid, file)
      setAttachments((current) => [...current, uploaded])
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("articles.page.attachments.uploadError"))
    } finally {
      setAttachmentBusy(false)
    }
  }

  async function uploadImages(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? [])
    event.target.value = ""
    if (!article || files.length === 0) return
    setAttachmentBusy(true)
    setError("")
    try {
      const uploaded: ArticleAttachment[] = []
      for (const file of files) uploaded.push(await inventoryApi.uploadArticleAttachment(article.uuid, file))
      setAttachments((current) => [...current, ...uploaded])
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("articles.page.attachments.uploadError"))
    } finally {
      setAttachmentBusy(false)
    }
  }

  async function deleteAttachment(attachment: ArticleAttachment) {
    try {
      await inventoryApi.removeArticleAttachment(attachment.id)
      setAttachments((current) => current.filter((item) => item.id !== attachment.id))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("articles.page.attachments.deleteError"))
    }
  }

  async function remove() {
    if (!article || !window.confirm(t("articles.page.confirmDelete", { name: article.name }))) return;
    try {
      await inventoryApi.remove("articles", article.uuid); 
      window.dispatchEvent(new Event("openinvento:inventory-moved"))
      removeFavorite(`article:${article.uuid}`); 
      setUnsavedChanges(false)
      setPendingNavigation(article.area ? `/app/areas/${article.area}` : "/app/areas") 
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("articles.page.errors.delete")) 
    } 
  }


  if (!article) return <section><Link to="/app/areas" className="inline-flex items-center gap-1 text-sm text-muted-foreground"><ArrowLeft className="size-4" /> {t("articles.page.areas")}</Link><p className="mt-6 text-muted-foreground">{error || t("articles.page.loading")}</p></section>
  
  const relevantShelves = shelves.filter((shelf) => !selectedArea || shelf.area === selectedArea)
  const relevantBoxes = boxes.filter((box) => !selectedArea || box.area === selectedArea)
  const articleFields = [
    ...categoryFields.filter((field) => field.category === selectedCategory),
    ...globalFields.filter((field) => selectedGlobalFieldIds.has(field.uuid)),
  ]
  const availableGlobalFields = globalFields.filter((field) => !selectedGlobalFieldIds.has(field.uuid))
  const imageAttachments = attachments.filter((attachment) => attachment.is_image)
  const fileAttachments = attachments.filter((attachment) => !attachment.is_image)
  // A chosen or removed image shows at once, before it is saved.
  const shownImage = imageChanged ? imagePreview : getMediaUrl(article.image) || null

  const actionBar = <EntryActionBar entry={article} onDelete={() => void remove()} />

  return (
    <section className="w-full">
      <Link 
        to={article.area ? `/app/areas/${article.area}` : "/app/areas"} 
        className="mb-6 inline-flex items-center gap-1 text-sm text-muted-foreground transition-colors hover:text-foreground"
      >
        <ArrowLeft className="size-4" /> {t("articles.page.backToArea")}
      </Link>

      <div className="rounded-2xl sm:p-6 lg:p-8">
        {/* Article Header */}
        <div className={touch ? "mb-3" : "mb-8 flex flex-col gap-5 border-b pb-6 lg:flex-row lg:items-center lg:justify-between"}>
          <div className="flex min-w-0 items-center gap-3">
            {shownImage ? (
              <FullscreenImagePreview
                imageSrc={shownImage}
                alt={article.name}
                className="grid size-11 shrink-0 place-items-center overflow-hidden rounded-xl bg-primary/10 text-primary focus-visible:ring-3 focus-visible:ring-ring/50 sm:size-12"
              />
            ) : (
              <span className="grid size-11 shrink-0 place-items-center overflow-hidden rounded-xl bg-primary/10 text-primary sm:size-12">
                {(() => { const Icon = getArticleIcon(article.icon); return <Icon /> })()}
              </span>
            )}
            <div className="min-w-0">
              <p className="text-sm text-muted-foreground">{t("articles.page.headings.articleDetails")}</p>
              <h1 className="truncate text-2xl font-semibold tracking-tight">{article.name}</h1>
            </div>
          </div>
          
          {!touch && (
            <div className="flex flex-wrap items-center gap-4 lg:shrink-0">
              {actionBar}
              <Button className="px-8 py-4" type="submit" form="article-details-form" disabled={saving}>
                <Save /> {saving ? t("articles.page.saving") : t("articles.page.saveChanges")}
              </Button>
            </div>
          )}
        </div>

        {/* The page is several screens long on a phone. The row stays at the top edge, because the lower one
            belongs to the tab bar, and so does the error, which would otherwise be out of sight after saving. */}
        {touch && (
          <div className="sticky top-[var(--standalone-top-cover,0px)] z-30 -mx-6 mb-6 border-b bg-background px-6 py-2.5 sm:-mx-12 sm:px-12 lg:-mx-14 lg:px-14">
            <div className="flex items-center gap-2">
              {actionBar}
              <Button className="h-11 gap-2 px-4 text-base" type="submit" form="article-details-form" disabled={saving}>
                <Save className="size-5" /> {saving ? t("saving") : t("save")}
              </Button>
            </div>
            {error && <p role="alert" className="mt-2.5 rounded-lg bg-destructive/10 p-3 text-sm text-destructive">{error}</p>}
          </div>
        )}

        {error && !touch && (
          <p className="mb-4 rounded-lg bg-destructive/10 p-3 text-sm text-destructive">
            {error}
          </p>
        )}

        <form id="article-details-form" className="flex flex-col gap-6" onChange={() => setUnsavedChanges(true)} onSubmit={save}>
          {/* Core Details and Location */}
          <div className="grid gap-6 lg:grid-cols-2">
            <div className="grid content-start gap-4 rounded-xl border bg-muted/15 p-4 sm:p-5">
              <h2 className="text-sm font-semibold">{t("articles.page.headings.general")}</h2>
              <Field label={t("articles.page.fields.name")}>
                <input name="name" defaultValue={article.name} required />
              </Field>

              <Field label={t("articles.page.fields.quantity")}>
                <input name="quantity" type="number" min="0" defaultValue={article.quantity} />
              </Field>

              <label className="flex items-center gap-2 text-sm font-medium">
                <Switch
                  name="stock_tracking"
                  value="true"
                  checked={stockTracking}
                  onCheckedChange={setStockTracking}
                />
                {t("articles.page.fields.stockTracking")}
              </label>
              <Field label={t("articles.page.fields.icon")}>
                <ArticleIconPicker
                  value={selectedIcon}
                  onChange={(icon) => { setSelectedIcon(icon); setUnsavedChanges(true) }}
                />
              </Field>
              <Field label={t("articles.page.fields.image")}>
                <ImageUploadField
                  imageSrc={shownImage}
                  fileName={image?.name}
                  alt={t("articles.page.fields.image")}
                  chooseLabel={t("articles.page.fields.chooseImage")}
                  replaceLabel={t("articles.page.fields.replaceImage")}
                  removeLabel={t("articles.page.fields.removeImage")}
                  onChange={(event) => void chooseImage(event)}
                  onRemove={removeImage}
                />
              </Field>
            </div>

            <div className="grid content-start gap-4 rounded-xl border bg-muted/15 p-4 sm:p-5">
              <h2 className="text-sm font-semibold">{t("articles.page.headings.locationAndCategory")}</h2>
              <Field label={t("articles.page.fields.area")}>
                <select
                  name="area"
                  value={selectedArea ?? ""}
                  onChange={(event) => {
                    const area = event.target.value || null
                    setSelectedArea(area)
                    setSelectedShelf(null)
                    setSelectedBox(null)
                    if (area) {
                      void Promise.all([
                        inventoryApi.listShelves({ within: area }),
                        inventoryApi.listBoxes({ within: area }),
                      ]).then(([fetchedShelves, fetchedBoxes]) => {
                        setShelves(fetchedShelves)
                        setBoxes(fetchedBoxes)
                      })
                    } else {
                      setShelves([])
                      setBoxes([])
                    }
                  }}
                >
                  <option value="">{t("articles.page.noArea")}</option>
                  {areas.map((area) => (
                    <option key={area.uuid} value={area.uuid}>
                      {area.name}
                    </option>
                  ))}
                </select>
              </Field>

              <Field label={t("articles.page.fields.category")}>
                <select
                  name="category"
                  value={selectedCategory ?? ""}
                  onChange={(event) => setSelectedCategory(event.target.value || null)}
                >
                  <option value="">{t("articles.page.noCategory")}</option>
                  {categories.map((category) => <option key={category.uuid} value={category.uuid}>{getCategoryLabel(category.name)}</option>)}
                </select>
              </Field>

              <Field label={t("articles.page.fields.shelf")}>
                <select
                  name="shelf"
                  value={selectedShelf ?? ""}
                  onChange={(event) => setSelectedShelf(event.target.value || null)}
                >
                  <option value="">{t("articles.page.noShelf")}</option>
                  {relevantShelves.map((shelf) => (
                    <option key={shelf.uuid} value={shelf.uuid}>
                      {shelf.name}
                    </option>
                  ))}
                </select>
              </Field>

              <Field label={t("articles.page.fields.box")}>
                <select
                  name="box"
                  value={selectedBox ?? ""}
                  onChange={(event) => setSelectedBox(event.target.value || null)}
                >
                  <option value="">{t("articles.page.noBox")}</option>
                  {getBoxOptions(relevantBoxes).map(({ box, label }) => (
                    <option key={box.uuid} value={box.uuid}>
                      {label}
                    </option>
                  ))}
                </select>
              </Field>
              
              <Field label={
                <span className="inline-flex items-center gap-1">
                  {t("articles.page.fields.identifier")}
                  <Popover>
                    <PopoverTrigger render={<Button variant="ghost" size="icon-xs" aria-label={t("articles.page.fields.identifierHelpLabel")} />}>
                      <Info />
                    </PopoverTrigger>
                    <PopoverContent align="start">
                      <PopoverDescription>{t("articles.page.fields.identifierHelp")}</PopoverDescription>
                      <PopoverDescription>{t("manageCodes.identifierPrintedHint")}</PopoverDescription>
                    </PopoverContent>
                  </Popover>
                </span>
              }>
                <input name="identifier" maxLength={30} defaultValue={article.identifier} />
              </Field>
            </div>

          </div>

          <div className="grid gap-5 rounded-xl border bg-muted/15 p-4 sm:p-5">
            <div className="grid gap-1.5 text-sm font-medium">
              <MarkdownEditor
                id="article-description"
                name="description"
                label={t("articles.page.fields.description")}
                actionPlacement="header"
                rows={5}
                value={description}
                onChange={setDescription}
              />
            </div>
          </div>

          {/* Additional Details */}
          <div className="grid gap-5 rounded-xl border p-4 sm:p-5">
            <BarcodeListField
              value={barcodes}
              onChange={(next) => { setBarcodes(next); setUnsavedChanges(true) }}
            />
            <TagSelector
              tags={tags}
              value={selectedTags}
              label={
                <span className="inline-flex items-center gap-2">
                  <Tags className="size-4" />
                  {t("inventoryTags.label")}
                </span>
              }
              onChange={(value) => {
                setSelectedTags(value)
                setUnsavedChanges(true)
              }}
            />

            {globalFields.length > 0 && (
              <div className="grid gap-2">
                <h2 className="text-sm font-semibold">{t("articles.page.globalFields")}</h2>
                <div className="flex flex-nowrap gap-2 overflow-x-auto pb-1">
                  {availableGlobalFields.map((field) => (
                    <Button
                      key={field.uuid}
                      type="button"
                      variant="outline"
                      size="xs"
                      className="rounded-full px-4 py-4"
                      aria-label={t("articles.page.addGlobalField", { field: getFieldLabel(field) })}
                      onClick={() => {
                        setSelectedGlobalFieldIds((current) => new Set(current).add(field.uuid))
                        setRemovedGlobalFieldIds((current) => {
                          const next = new Set(current)
                          next.delete(field.uuid)
                          return next
                        })
                        setUnsavedChanges(true)
                      }}
                    >
                      <Plus className="size-3" />
                      {getFieldLabel(field)}
                    </Button>
                  ))}
                </div>
              </div>
            )}

            {articleFields.length > 0 && (
              <>
                <CategoryFields
                  fields={categoryFields.filter((field) => field.category === selectedCategory)}
                  values={article.field_values}
                />
                <CategoryFields
                  fields={globalFields.filter((field) => selectedGlobalFieldIds.has(field.uuid))}
                  values={article.field_values}
                  onRemoveField={(field) => {
                    setSelectedGlobalFieldIds((current) => {
                      const next = new Set(current)
                      next.delete(field.uuid)
                      return next
                    })
                    setRemovedGlobalFieldIds((current) => new Set(current).add(field.uuid))
                    setUnsavedChanges(true)
                  }}
                />
              </>
            )}
          </div>

        </form>

        <section className="mt-8 grid gap-4 rounded-xl border bg-muted/15 p-4 sm:p-5" aria-labelledby="article-attachments-heading">
          <div className="flex items-center justify-between gap-3 border-t pt-4">
            <h2 id="article-attachments-heading" className="flex items-center gap-2 text-sm font-semibold"><Paperclip className="size-4" />{t("articles.page.attachments.title")}</h2>
            <div className="flex items-center gap-2">
              <Button variant="outline" render={<label htmlFor={attachmentInputId} />}>
                <Upload />{attachmentBusy ? t("articles.page.attachments.uploading") : t("articles.page.attachments.add")}
              </Button>
              <input id={attachmentInputId} type="file" accept=".pdf,.doc,.docx,.odt,.txt,.rtf,.xls,.xlsx,.csv,.ppt,.pptx,.zip" onChange={(event) => void uploadAttachment(event)} className="sr-only" disabled={attachmentBusy} />
            </div>
          </div>
          {fileAttachments.length === 0 ? <p className="text-sm text-muted-foreground">{t("articles.page.attachments.empty")}</p> : (
            <ul className="grid gap-2">
              {fileAttachments.map((attachment) => (
                <li key={attachment.id} className="flex min-w-0 items-center gap-3 rounded-lg border bg-background p-3">
                  <FileText className="size-5 shrink-0 text-muted-foreground" />
                  <span className="min-w-0 flex-1 truncate text-sm">{attachment.original_name}<span className="ml-2 text-xs text-muted-foreground">{(attachment.size / 1024).toFixed(0)} KB</span></span>
                  <a className="rounded-md p-2 text-muted-foreground hover:bg-muted hover:text-foreground" href={getMediaUrl(attachment.url) ?? undefined} download aria-label={t("articles.page.attachments.download", { name: attachment.original_name })}><Download className="size-4" /></a>
                  <button type="button" className="rounded-md p-2 text-muted-foreground hover:bg-destructive/10 hover:text-destructive" onClick={() => void deleteAttachment(attachment)} aria-label={t("articles.page.attachments.remove", { name: attachment.original_name })}><Trash2 className="size-4" /></button>
                </li>
              ))}
            </ul>
          )}
          <div className="flex items-center justify-between gap-3 border-t pt-4">
            <h3 className="text-sm font-semibold">{t("articles.page.attachments.images")}</h3>
            <div className="flex items-center gap-2">
              <Button variant="outline" render={<label htmlFor={imageInputId} />}>
                <Upload />{t("articles.page.attachments.addImages")}
              </Button>
              <input id={imageInputId} type="file" accept=".jpg,.jpeg,.png" multiple onChange={(event) => void uploadImages(event)} className="sr-only" disabled={attachmentBusy} />
            </div>
          </div>
          {imageAttachments.length > 0 && <ArticleImageGallery images={imageAttachments} onRemove={(attachment) => void deleteAttachment(attachment)} />}
        </section>
        <Slot name="entry-details" entryUuid={article.uuid} entryType="article" className="mt-8" />
      </div>
    </section>
  );
}

function Field({ label, children }: { label: React.ReactNode; children: React.ReactNode }) { 
  return (
    <label className="grid gap-1.5 text-sm font-medium">
      {label}
      <span className="[&_input]:h-10 [&_input]:w-full [&_input]:rounded-lg [&_input]:border [&_input]:bg-background [&_input]:px-3 [&_select]:h-10 [&_select]:w-full [&_select]:rounded-lg [&_select]:border [&_select]:bg-background [&_select]:px-3 [&_textarea]:w-full [&_textarea]:rounded-lg [&_textarea]:border [&_textarea]:bg-background [&_textarea]:p-3">
        {children}
      </span>
    </label>
  );
}
