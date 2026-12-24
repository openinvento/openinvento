import { useEffect, useMemo, useState, type ChangeEvent, type FormEvent, type ReactNode } from "react"
import { ArrowLeft, Save, TagsIcon } from "lucide-react"
import { Link, useNavigate, useParams, useSearchParams } from "react-router"
import { useTranslation } from "react-i18next"
import BaseScreen from "@/layouts/BaseScreen"
import { ArticleIconPicker } from "@/components/inventory/article-icon-picker"
import { ImageUploadField } from "@/components/inventory/image-upload-field"
import { BarcodeListField } from "@/components/inventory/barcode-list-field"
import { CategoryFields } from "@/components/inventory/category-fields"
import { barcodesPayload, type BarcodeDraft } from "@/utils/barcodes"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
import { inventoryApi, type Area, type ArticleCategory, type CategoryField, type Box, type Shelf } from "@/utils/api/inventory"
import { useSelectedInventory } from "@/hooks/use-selected-inventory"
import { getCategoryLabel } from "@/utils/i18n-labels"
import { compressArticleImage } from "@/utils/article-image"
import { getBoxOptions } from "@/utils/boxes"
import { TagSelector } from "@/components/inventory/tag-selector"
import AIQuickCreation from "../../../modules/ai_assistant/AIQuickCreation"
import type { AIQuickCreationResult } from "../../../modules/ai_assistant/api"

export default function ArticleCreateScreen() {
  const { areaId } = useParams()
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const { t } = useTranslation()
  const { selectedInventory: inventory } = useSelectedInventory()
  const [areas, setAreas] = useState<Area[]>([])
  // Opened from an area, the article goes there. Otherwise the area is optional and picked in the form.
  const [selectedArea, setSelectedArea] = useState("")
  const area = areaId ?? selectedArea
  const [shelves, setShelves] = useState<Shelf[]>([])
  const [boxes, setBoxes] = useState<Box[]>([])
  const [categories, setCategories] = useState<ArticleCategory[]>([])
  const [fields, setFields] = useState<CategoryField[]>([])
  const [catalogLoaded, setCatalogLoaded] = useState(false)
  const [selectedCategory, setSelectedCategory] = useState("")
  const [selectedShelf, setSelectedShelf] = useState(() => (areaId ? searchParams.get("shelf") ?? "" : ""))
  // A preselected box only comes with its area in the route, so the form never holds a box without an area.
  const [selectedBox, setSelectedBox] = useState(() => (areaId ? searchParams.get("box") ?? "" : ""))
  const [selectedIcon, setSelectedIcon] = useState("Package")
  const [articleName, setArticleName] = useState("")
  const [quantity, setQuantity] = useState("1")
  const [description, setDescription] = useState("")
  const [generatedFieldValues, setGeneratedFieldValues] = useState<
    { field: string; key: string; value: string | number | boolean; notify_on_date: boolean }[]
  >([])
  const [fieldGeneration, setFieldGeneration] = useState(0)
  const [image, setImage] = useState<File | null>(null)
  const [imagePreview, setImagePreview] = useState<string | null>(null)
  const [stockTracking, setStockTracking] = useState(false)
  const [barcodes, setBarcodes] = useState<BarcodeDraft[]>([])
  const [tags, setTags] = useState<Awaited<ReturnType<typeof inventoryApi.listTags>>>([])
  const [selectedTags, setSelectedTags] = useState<string[]>([])
  const [error, setError] = useState("")
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    void (async () => {
      try {
        const [fetchedAreas, fetchedCategories, fetchedFields, fetchedTags] = await Promise.all([
          inventoryApi.listAreas(),
          inventoryApi.listCategories(),
          inventoryApi.listCategoryFields(),
          inventoryApi.listTags(),
        ])
        setAreas(fetchedAreas)
        setCategories(fetchedCategories)
        setFields(fetchedFields)
        setTags(fetchedTags)
        setCatalogLoaded(true)
      } catch (reason) {
        setError(reason instanceof Error ? reason.message : t("areas.detail.errors.load"))
      }
    })()
  }, [t])

  useEffect(() => {
    if (!area) return
    let active = true
    void (async () => {
      try {
        const [fetchedShelves, fetchedBoxes] = await Promise.all([
          inventoryApi.listShelves({ within: area }),
          inventoryApi.listBoxes({ within: area }),
        ])
        if (!active) return
        setShelves(fetchedShelves)
        setBoxes(fetchedBoxes)
      } catch (reason) {
        if (active) setError(reason instanceof Error ? reason.message : t("areas.detail.errors.load"))
      }
    })()
    return () => { active = false }
  }, [area, t])

  const visibleShelves = area ? shelves : []
  const boxOptions = getBoxOptions(area ? boxes : [])

  const articleFields = useMemo(() => {
    const globalFields = fields.filter((field) => field.category === null)
    const categoryFields = fields.filter((field) => field.category === selectedCategory)
    return [...globalFields, ...categoryFields.filter((field) => !globalFields.some((global) => global.key === field.key))]
  }, [fields, selectedCategory])
  const stockFields = articleFields.filter((field) => field.key === "minimum_quantity" || field.key === "stock_level")
  const otherFields = articleFields.filter((field) => field.key !== "minimum_quantity" && field.key !== "stock_level")

  function applyQuickCreation(result: AIQuickCreationResult) {
    const applicableFields = [
      ...fields.filter((field) => field.category === null),
      ...fields.filter((field) => field.category === result.category_uuid && field.category !== null),
    ]
    const seenKeys = new Set<string>()
    setArticleName(result.name)
    setDescription(result.description)
    setQuantity(String(result.quantity))
    setSelectedCategory(result.category_uuid ?? "")
    setGeneratedFieldValues(
      applicableFields
        .flatMap((field) => {
          if (seenKeys.has(field.key)) return []
          seenKeys.add(field.key)
          const value = result.custom_fields[field.key]
          return value === undefined
            ? []
            : [{ field: field.uuid, key: field.key, value, notify_on_date: false }]
        }),
    )
    setFieldGeneration((generation) => generation + 1)
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!inventory) {
      setError(t("articles.page.errors.noInventory"))
      return
    }
    const form = new FormData(event.currentTarget)
    const name = form.get("name")?.toString().trim()
    if (!name) return

    setSaving(true)
    setError("")
    try {
      const fieldValues = articleFields.map((field) => {
        const rawValue = form.get(`custom_${field.key}`)?.toString()
        return {
          field: field.uuid,
          key: field.key,
          value: field.field_type === "boolean"
            ? rawValue === "true"
            : field.field_type === "number"
              ? rawValue ? Number(rawValue) : null
              : rawValue || "",
          notify_on_date: field.field_type === "date" && form.get(`notify_date_${field.key}`) === "true",
        }
      })
      const payload = new FormData()
      payload.append("name", name)
      /* payload.append("identifier", form.get("identifier")?.toString().trim() || "") */
      payload.append("inventory", inventory.uuid)
      payload.append("area", area)
      payload.append("shelf", selectedShelf)
      payload.append("box", selectedBox)
      payload.append("category", selectedCategory)
      payload.append("quantity", form.get("quantity")?.toString() || "1")
      payload.append("stock_tracking", String(stockTracking))
      payload.append("description", form.get("description")?.toString() || "")
      payload.append("icon", selectedIcon)
      payload.append("field_values", JSON.stringify(fieldValues))
      payload.append("tags", JSON.stringify(selectedTags))
      payload.append("barcodes_input", barcodesPayload(barcodes))
      if (image) payload.append("image", image)

      const article = await inventoryApi.create<{ area: string }>("articles", payload)
      navigate(article.area ? `/app/areas/${article.area}` : "/app/areas")
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("areas.detail.errors.save"))
    } finally {
      setSaving(false)
    }
  }

  async function chooseImage(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    if (!file) return
    try {
      const compressed = await compressArticleImage(file)
      setImage(compressed)
      setImagePreview(URL.createObjectURL(compressed))
      setError("")
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not process the selected image.")
      event.target.value = ""
    }
  }

  return (
    <BaseScreen
      title={t("areas.detail.modal.new", { kind: t("areas.detail.actions.article") })}
      description={areas.find((item) => item.uuid === area)?.name ?? ""}
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <AIQuickCreation inventoryUuid={catalogLoaded ? inventory?.uuid : undefined} onApply={applyQuickCreation} />
          <Button type="submit" form="article-create-form" disabled={saving}><Save /> {saving ? "Saving..." : "Save article"}</Button>
        </div>
      }
    >
      <Link to={areaId ? `/app/areas/${areaId}` : "/app/areas"} className="mb-6 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-4" /> {t("areas.detail.allAreas")}
      </Link>
      {error && <p className="mb-6 rounded-lg bg-destructive/10 p-3 text-sm text-destructive">{error}</p>}
      <form
        id="article-create-form"
        className="grid grid-cols-1 gap-6 lg:grid-cols-2"
        onSubmit={save}
      >
        <section className="grid content-start gap-5 rounded-xl border bg-muted/15 p-5">
          <h2 className="text-sm font-semibold">{t("articles.page.headings.general")}</h2>
          <Field label={t("areas.detail.fields.name")}><Input name="name" autoFocus required value={articleName} onChange={(event) => setArticleName(event.target.value)} /></Field>
          <Field label={t("areas.detail.fields.quantity")}><Input name="quantity" type="number" min="0" value={quantity} onChange={(event) => setQuantity(event.target.value)} /></Field>
          <label className="flex items-center gap-2 text-sm font-medium">
            <Switch name="stock_tracking" value="true" checked={stockTracking} onCheckedChange={setStockTracking} />
            {t("areas.detail.fields.stockTracking")}
          </label>
          <Field label={t("areas.detail.fields.icon")}>
            <ArticleIconPicker value={selectedIcon} onChange={setSelectedIcon} />
          </Field>
          <Field label={t("articles.page.fields.image")}>
            <ImageUploadField
              imageSrc={imagePreview}
              fileName={image?.name}
              alt={t("articles.page.fields.image")}
              chooseLabel={t("articles.page.fields.chooseImage")}
              replaceLabel={t("articles.page.fields.replaceImage")}
              removeLabel={t("articles.page.fields.removeImage")}
              onChange={(event) => void chooseImage(event)}
              onRemove={() => { setImage(null); setImagePreview(null) }}
            />
          </Field>
        </section>
        <section className="grid content-start gap-5 rounded-xl border bg-muted/15 p-5">
          <h2 className="text-sm font-semibold">{t("articles.page.headings.locationAndCategory")}</h2>
          {/* <Field label={t("articles.page.fields.identifier")}><Input name="identifier" maxLength={30} /></Field> */}
          {!areaId && (
            <Field label={t("articles.page.fields.area")}>
              <Select
                name="area"
                value={selectedArea}
                onValueChange={(value) => {
                  setSelectedArea(value ?? "")
                  setSelectedShelf("")
                  setSelectedBox("")
                  // Drop the previous area's options so none of them can be picked while the new ones load.
                  setShelves([])
                  setBoxes([])
                }}
              >
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={t("articles.page.noArea")}>
                    {selectedArea ? areas.find((item) => item.uuid === selectedArea)?.name ?? selectedArea : t("articles.page.noArea")}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="">{t("articles.page.noArea")}</SelectItem>
                  {areas.map((item) => <SelectItem key={item.uuid} value={item.uuid}>{item.name}</SelectItem>)}
                </SelectContent>
              </Select>
            </Field>
          )}
          <Field label={t("areas.detail.fields.category")}>
            <Select name="category" value={selectedCategory} onValueChange={(value) => setSelectedCategory(value ?? "")}>
              <SelectTrigger className="w-full">
                <SelectValue placeholder={t("areas.detail.noCategory")}>
                    {selectedCategory ? getCategoryLabel(categories.find((category) => category.uuid === selectedCategory)?.name ?? selectedCategory) : t("areas.detail.noCategory")}
                    </SelectValue>
                </SelectTrigger>
                <SelectContent>
                    <SelectItem value="">{t("areas.detail.noCategory")}</SelectItem>
                    {categories.map((category) => <SelectItem key={category.uuid} value={category.uuid}>{getCategoryLabel(category.name)}</SelectItem>)}
                </SelectContent>
            </Select>
          </Field>
          <Field label={t("areas.detail.fields.shelf")}>
            <Select name="shelf" value={selectedShelf} onValueChange={(value) => setSelectedShelf(value ?? "")}>
              <SelectTrigger className="w-full">
                <SelectValue placeholder={t("areas.detail.notOnShelf")}>
                  {selectedShelf ? visibleShelves.find((shelf) => shelf.uuid === selectedShelf)?.name ?? selectedShelf : t("areas.detail.notOnShelf")}
                </SelectValue>
              </SelectTrigger>
              <SelectContent><SelectItem value="">{t("areas.detail.notOnShelf")}</SelectItem>{visibleShelves.map((shelf) => <SelectItem key={shelf.uuid} value={shelf.uuid}>{shelf.name}</SelectItem>)}</SelectContent>
            </Select>
          </Field>
          <Field label={t("areas.detail.fields.box")}>
            <Select name="box" value={selectedBox} onValueChange={(value) => setSelectedBox(value ?? "")}>
              <SelectTrigger className="w-full">
              <SelectValue placeholder={t("areas.detail.noBox")}>
                {selectedBox ? boxOptions.find(({ box }) => box.uuid === selectedBox)?.label ?? selectedBox : t("areas.detail.noBox")}
              </SelectValue>
              </SelectTrigger>
              <SelectContent><SelectItem value="">{t("areas.detail.noBox")}</SelectItem>{boxOptions.map(({ box, label }) => <SelectItem key={box.uuid} value={box.uuid}>{label}</SelectItem>)}</SelectContent>
            </Select>
          </Field>
        </section>
        <section className="grid gap-5 rounded-xl border p-5 lg:col-span-2">
          <Field label={t("areas.detail.fields.description")}><textarea name="description" rows={5} value={description} onChange={(event) => setDescription(event.target.value)} className="w-full rounded-lg border border-input bg-transparent px-3 py-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50" /></Field>
          <BarcodeListField value={barcodes} onChange={setBarcodes} />
          <TagSelector
            tags={tags}
            value={selectedTags}
            onChange={setSelectedTags}
            label={
                <span className="inline-flex items-center gap-2">
                  <TagsIcon className="size-4" />
                  {t("inventoryTags.label")}
                </span>
              }
          />
          <CategoryFields key={`other-${fieldGeneration}-${selectedCategory}`} fields={otherFields} values={generatedFieldValues} />
          {stockTracking && <CategoryFields key={`stock-${fieldGeneration}-${selectedCategory}`} fields={stockFields} values={generatedFieldValues} className="border-t pt-5" />}
        </section>
      </form>
    </BaseScreen>
  )
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="grid gap-1.5 text-sm font-medium">{label}{children}</label>
}

