import { deleteData, downloadFile, fetchData, patchData, postData } from "./base"

// type defintions

export type Inventory = {
  uuid: string
  name: string
  identifier: string
  label_code_grouping: LabelCodeGrouping
  updated_at: string
  oidc_managed: boolean // members come from single sign-on groups
}

// How label codes are printed for people to read; scans always contain the code without separators.
export type LabelCodeGrouping = "4-4" | "2-2-2-2" | "none"

export type ThirdPartyProviderType = string

export type ThirdPartyProviderConfiguration = {
  provider: string
  type: ThirdPartyProviderType
  display_name: string
  type_label: string
  requires_api_key: boolean
  requires_model?: boolean
  default_model?: string
}

export type ThirdPartyProvider = {
  uuid: string
  inventory: string
  provider: string
  type: ThirdPartyProviderType
  name: string
  model_name: string
  has_api_key: boolean
  created_at: string
  updated_at: string
}

export type MCPSettingsData = { enabled: boolean }
export type MCPToken = { id: number; name: string; prefix: string; created_at?: string; last_used_at?: string | null; token?: string }

export type BarcodeProduct = {
  barcode: string
  name: string
  brand: string
  description: string
  image: string | null
  source: string
}

export type InventoryEntry = EntityBase & {
  type: "area" | "shelf" | "box" | "article"
  parent: string | null // parent entry uuid
  image: string | null
  description?: string | null
  quantity?: number
  stock_tracking?: boolean
  // Set by the server: an article with stock tracking at or below its minimum quantity.
  low_stock?: boolean
  icon?: string | null
  category?: string | null
  tags?: Tag[]
  tag_details?: Tag[]
  field_values?: ArticleFieldValue[]
  category_fields?: CategoryField[]
  barcodes?: Barcode[]
}

export type BarcodeKind = "ean" | "isbn" | "pzn" | "other"
export type Tag = EntityBase & { color: string }
// Product barcodes of an entry. Saving sends the whole list as barcodes_input; an empty kind is detected by the backend.
export type Barcode = { kind: BarcodeKind; value: string }

export type Area = InventoryEntry & { type: "area" }
export type Shelf = InventoryEntry & { type: "shelf"; area: string }
export type Box = InventoryEntry & { type: "box"; area: string; shelf: string | null; parent_box: string | null }
export type Article = InventoryEntry & {
  type: "article"
  area: string | null
  shelf: string | null
  box: string | null
  description: string | null
  quantity: number
  stock_tracking: boolean
  icon: string | null
  category: string | null
  field_values: ArticleFieldValue[]
  category_fields: CategoryField[]
}

export type MagicArticleDraft = Pick<Article, "name" | "description" | "quantity" | "icon" | "area" | "shelf" | "box" | "category" | "stock_tracking">

export type SearchResult = (Article & { type: "article" }) | (Box & { type: "box" })

export type ArticleAttachment = {
  id: number
  original_name: string
  url: string
  size: number
  is_image: boolean
  created_at: string
}

export type ArticleFieldValue = {
  field: string
  key: string
  value: string | number | boolean | null
  notify_on_date: boolean
}

export type CategoryField = EntityBase & {
  key: string
  label: string
  field_type: string
  options: string[]
  category: string | null
}

export type ArticleCategory = EntityBase & {
  fields: CategoryField[]
  category_fields?: CategoryField[]
  // Put in front of the identifiers of new entries in this category; empty for none.
  prefix?: string
}

export type DashboardData = {
  counts: { areas: number; articles: number; categories: number; added_last_7_days: number }
  category_counts: Array<{ name: string | null; count: number }>
  last_added: Array<{ uuid: string; name: string; type: "area" | "shelf" | "box" | "article"; parent: string | null; created_at: string }>
}

export type CodePdfOptions = {
  uuids: string[]
  code_type: "qr" | "barcode"
  size: "a4" | "a5" | "letter"
  layout: "horizontal" | "vertical"
  error_correction: "M" | "L"
  // What the codes contain, per print job: the fixed label code (created on first print) or the identifier.
  content: "label_code" | "identifier"
  // Overrides the inventory's default grouping of printed label codes for this print job.
  grouping?: LabelCodeGrouping
  // Print the entry's name above the code, shortened to fit. Always sent, so the server's default never decides.
  name: boolean
}

// The printed contents of a box, shelf or area.
export type ContentsPdfOptions = {
  size: "a4" | "a5" | "letter"
  first_level_only: boolean
  // With the main photo of each entry.
  images: boolean
  // The language of the PDF's fixed texts.
  lang: string
}

// An entry whose name the label font can't draw, with the characters it lacks. A sheet leaves such a name out.
export type UnprintableName = { uuid: string; name: string; characters: string }

// Labels for label printers as PNG in printer dots; several entries come back as a ZIP of PNGs.
export type LabelLayout = "large" | "compact" | "narrow"
// A tape the server can render labels for, with the layouts that fit on it (the first is the default).
export type LabelMedia = { id: string; system: string; width_mm: number; dpi: number; length_mm?: number; name?: string; layouts: LabelLayout[] }
export type LabelOptions = { default_media: string; max_labels: number; media: LabelMedia[] }
export type CodeLabelOptions = {
  uuids: string[]
  media: string
  layout: LabelLayout
  // Print the entry's name after the code and identifier.
  name: boolean
  // What the QR code and the printed code contain, like CodePdfOptions.
  content: CodePdfOptions["content"]
  grouping?: LabelCodeGrouping
  // Render without creating a label code: an entry without one gets a sample code that isn't stored.
  preview?: boolean
}

// The QR code of the printed labels as an SVG document, and the label code for people to read.
export type EntryQrCode = { svg: string; code: string }

// Whether printed QR codes hold a URL, and the origin it points at (empty without a URL).
export type QrCodeSettings = { include_url: boolean; base_url: string }

export type CodeLookupMatch = {
  uuid: string
  identifier: string
  name: string
  type: "article" | "area" | "shelf" | "box" | "category" | "field"
  inventory: { uuid: string; name: string }
  matched_by: "label_code" | "identifier" | "barcode"
}

// An identifier matches one entry, a barcode can match several. No match is a 404.
export type CodeLookupResult = { matches: CodeLookupMatch[] }

export type InventoryUser = {
  uuid: string
  username: string
  email?: string
  name: string
  is_superuser: boolean
  require_reset: boolean
  // Only in member lists: false for members the single sign-on group sync manages.
  removable?: boolean
}

export type InventoryMembership = {
  inventory: Inventory // inventory uuid
  members: InventoryUser[]
  available_users: InventoryUser[]
  can_invite: boolean
}

export type ImportInventoryResult = { created: number; area: number; article: number }
export type InventoryImportPayload = { source: string; credentials: Record<string, string> }

type EntityBase = {
  uuid: string
  identifier: string
  // The fixed code on printed labels; null until the entry is first printed with it.
  label_code?: string | null
  inventory: string
  name: string
  created_at: string
  updated_at: string
}

type EntityPath = "areas" | "shelves" | "boxes" | "articles" | "entries" | "article-categories" | "category-fields" // for API endpoints that don't have a specific type mapping
type CreatePayload = Record<string, unknown> | FormData
type EntryRecord = InventoryEntry
type EntryQuery = {
  type?: EntryRecord["type"]
  within?: string
  ids?: string[]
  includeAncestors?: boolean
  root?: boolean
}

const SELECTED_INVENTORY_KEY = "selectedInventoryUuid" // key for localStorage to store the selected inventory UUID
const INVENTORIES_CHANGED_EVENT = "openinvento:inventories-changed"

let availableInventories: Inventory[] = []
let inventoryState = {
  inventories: availableInventories,
  selectedInventory: null as Inventory | null,
  selectedInventoryUuid: null as string | null,
}

const entryPath = "/api/entries/"
const entryTypeForPath: Record<string, EntryRecord["type"]> = {
  areas: "area",
  shelves: "shelf",
  boxes: "box",
  articles: "article",
}


// functions

export function getSelectedInventory(inventories: Inventory[] = availableInventories) {
  const storedUuid = localStorage.getItem(SELECTED_INVENTORY_KEY)
  const selected = inventories.find((inventory) => inventory.uuid === storedUuid)
  const fallback = selected ?? inventories[0] ?? null
  if (fallback && fallback.uuid !== storedUuid) {
    localStorage.setItem(SELECTED_INVENTORY_KEY, fallback.uuid)
  }
  return fallback
}

export function setAvailableInventories(inventories: Inventory[]) {
  availableInventories = inventories
  updateInventoryState()
  window.dispatchEvent(new Event(INVENTORIES_CHANGED_EVENT))
}

export function getAvailableInventories() {
  return availableInventories
}

export function subscribeToInventoryChanges(listener: () => void) {
  const sync = () => {
    updateInventoryState()
    listener()
  }
  window.addEventListener(INVENTORIES_CHANGED_EVENT, sync)
  window.addEventListener("storage", sync)
  return () => {
    window.removeEventListener(INVENTORIES_CHANGED_EVENT, sync)
    window.removeEventListener("storage", sync)
  }
}

export function setSelectedInventory(uuid: string) {
  localStorage.setItem(SELECTED_INVENTORY_KEY, uuid)
  updateInventoryState()
  window.dispatchEvent(new Event(INVENTORIES_CHANGED_EVENT))
}

export function getSelectedInventoryUuid() {
  return localStorage.getItem(SELECTED_INVENTORY_KEY)
}

export function getInventoryState() {
  return inventoryState
}

function updateInventoryState() {
  const selectedInventory = getSelectedInventory()
  inventoryState = {
    inventories: availableInventories,
    selectedInventory,
    selectedInventoryUuid: selectedInventory?.uuid ?? null,
  }
}

export function clearSelectedInventory() {
  localStorage.removeItem(SELECTED_INVENTORY_KEY)
  updateInventoryState()
  window.dispatchEvent(new Event(INVENTORIES_CHANGED_EVENT))
}

function scopedPath(path: string) {
  const uuid = localStorage.getItem(SELECTED_INVENTORY_KEY)
  return uuid ? `${path}?inventory=${encodeURIComponent(uuid)}` : path
}

function toEntryPayload(kind: string, payload: CreatePayload) {
  const type = entryTypeForPath[kind]
  if (!type) return payload

  if (payload instanceof FormData) {
    const data = new FormData()
    payload.forEach((value, key) => {
      const isLocationField = ["area", "shelf", "box", "parent_box", "field_values"].includes(key)
      if (!isLocationField && key !== "tags") data.append(key, value)
    })

    const parent = getParentValue(type, payload)
    data.append("type", type)
    // An article may have no location, so an empty parent has to reach the backend to clear it.
    if (parent !== null && (parent !== "" || type === "article")) data.append("parent", String(parent))

    const fieldValues = payload.get("field_values")
    if (fieldValues !== null) data.append("field_values_input", fieldValues)
    const tags = payload.get("tags")
    if (tags !== null) data.append("tags", tags)
    return data
  }

  const data = { ...payload }
  const parent = getParentValue(type, data)
  for (const key of ["area", "shelf", "box", "parent_box"]) delete data[key]
  if ("field_values" in data) {
    data.field_values_input = data.field_values
    delete data.field_values
  }
  if (Array.isArray(data.tags)) {
    data.tags = data.tags.map((tag) =>
      typeof tag === "string" ? tag : (tag as Tag).uuid,
    )
  }
  return { ...data, type, ...(parent !== undefined ? { parent } : {}) }
}

function getParentValue(type: EntryRecord["type"], payload: FormData | Record<string, unknown>) {
  // Helper function to get the parent value of a key from either FormData or a plain object
  const getValue = (key: string) => payload instanceof FormData ? payload.get(key) : payload[key]

  if (type === "shelf") return getValue("area")
  if (type === "box") return getValue("parent_box") || getValue("shelf") || getValue("area")
  if (type === "article") return getValue("box") || getValue("shelf") || getValue("area")
  return null
}

// API functions -> added params for backend requests
function entriesPath(query: EntryQuery = {}) {
  const params = new URLSearchParams()
  const inventory = localStorage.getItem(SELECTED_INVENTORY_KEY)
  if (inventory) params.set("inventory", inventory)
  if (query.type) params.set("type", query.type)
  if (query.within) params.set("within", query.within)
  if (query.ids?.length) params.set("ids", query.ids.join(","))
  if (query.includeAncestors) params.set("include_ancestors", "true")
  if (query.root) params.set("root", "true")
  return `${entryPath}?${params.toString()}`
}

function mapEntryLocations(all: EntryRecord[]) {
  const byId = new Map(all.map((entry) => [entry.uuid, entry]))
  const legacy = (entry: EntryRecord) => {
    let node = entry.parent ? byId.get(entry.parent) : undefined
    const ancestry: EntryRecord[] = []
    const visited = new Set<string>()
    while (node && !visited.has(node.uuid)) {
      ancestry.push(node); visited.add(node.uuid)
      node = node.parent ? byId.get(node.parent) : undefined
    }
    const area = ancestry.find((item) => item.type === "area")?.uuid ?? (entry.type === "shelf" ? entry.parent : null)
    const shelf = ancestry.find((item) => item.type === "shelf")?.uuid ?? null
    const box = ancestry.find((item) => item.type === "box")?.uuid ?? null
  return {
    ...entry,
    tags: entry.tag_details ?? [],
    area,
    shelf,
    box,
    parent_box: entry.type === "box" && ancestry[0]?.type === "box"
      ? ancestry[0].uuid
      : null,
  }
  }
  return all.map(legacy)
}

async function listEntries(query: EntryQuery = {}) {
  const entries = await fetchData<EntryRecord[]>(entriesPath(query))
  return mapEntryLocations(entries)
}

async function listEntryType<T>(type: EntryRecord["type"], query: Omit<EntryQuery, "type"> = {}): Promise<T[]> {
  const needsAncestors = type === "box" || type === "article"
  const entries = await listEntries({ ...query, type, includeAncestors: needsAncestors })
  return entries.filter((entry) => entry.type === type) as T[]
}

async function getEntry<T>(uuid: string): Promise<T | null> {
  const entries = await listEntries({ ids: [uuid], includeAncestors: true })
  return (entries.find((entry) => entry.uuid === uuid) as T | undefined) ?? null
}

function entryEndpoint(kind: string) { return entryTypeForPath[kind] ? entryPath : `/api/${kind}/` }

export const inventoryApi = {
  createInventory: (name: string) => postData<Inventory>("/api/inventories/", { name }),
  addMember: (inventory: string, userUuid: string) =>
    postData<InventoryUser>(`/api/inventories/${inventory}/members/`, { user_uuid: userUuid }),
  create: async <T>(kind: EntityPath, payload: CreatePayload) => {
    const result = await postData<EntryRecord>(entryEndpoint(kind), toEntryPayload(kind, payload))
    return entryTypeForPath[kind] ? (await getEntry<T>(result.uuid) ?? result as T) : result as T
  },
  createThirdPartyProvider: (payload: {
    inventory: string
    provider: string
    type: ThirdPartyProviderType
    name: string
    api_key?: string
    model_name?: string
  }) => postData<ThirdPartyProvider>("/api/third-party-providers/", payload),
  getMCPSettings: (inventory: string) => fetchData<MCPSettingsData>(`/api/mcp/inventories/${inventory}/settings/`),
  updateMCPSettings: (inventory: string, changes: Partial<MCPSettingsData>) => patchData<MCPSettingsData>(`/api/mcp/inventories/${inventory}/settings/`, changes),
  getMCPTokens: (inventory: string) => fetchData<MCPToken[]>(`/api/mcp/inventories/${inventory}/tokens/`),
  createMCPToken: (inventory: string, name: string) => postData<MCPToken>(`/api/mcp/inventories/${inventory}/tokens/`, { name }),
  deleteMCPToken: (inventory: string, token: number) => deleteData<void>(`/api/mcp/inventories/${inventory}/tokens/${token}/`),
  deleteInventory: (inventory: string) =>
    deleteData<void>(`/api/inventories/${inventory}/`),
  deleteThirdPartyProvider: (uuid: string) =>
    deleteData<void>(`/api/third-party-providers/${uuid}/`),
  exportInventoryCsv: (inventory: string) =>
    downloadFile(`/api/inventories/${inventory}/export/`, `inventory-${inventory}-csv-export.zip`),
  getInventoryImportSources: (inventory: string) =>
    fetchData<{ sources: string[] }>(`/api/inventories/${inventory}/import/`),
  importInventory: (inventory: string, payload: InventoryImportPayload) =>
    postData<ImportInventoryResult>(`/api/inventories/${inventory}/import/`, payload),
  generateCodesPdf: (options: CodePdfOptions) =>
    postData<Blob>("/api/codes/pdf/", options),
  // Creates the container's label code if it has none yet.
  generateContentsPdf: (uuid: string, options: ContentsPdfOptions) =>
    postData<Blob>(`/api/entries/${uuid}/contents-pdf/`, options),
  // Asks which names a sheet would leave out. Creates no label codes and no PDF.
  checkCodeNames: (options: CodePdfOptions) =>
    postData<{ unprintable: UnprintableName[] }>("/api/codes/pdf/", { ...options, check_only: true }),
  generateLabelPrinterLabels: (options: CodeLabelOptions) =>
    postData<Blob>("/api/codes/label-printer/", options),
  // One label with the error correction it got, which depends on the tape and the code's content.
  getLabelPrinterOptions: () => fetchData<LabelOptions>("/api/codes/label-printer/options/"),
  generateLabelPrinterPreview: async (options: Omit<CodeLabelOptions, "uuids"> & { uuid: string }) => {
    let errorCorrection = ""
    const { uuid, ...rest } = options
    const image = await postData<Blob>("/api/codes/label-printer/", { ...rest, uuids: [uuid] }, {
      onResponse: (response) => { errorCorrection = response.headers.get("X-Label-Error-Correction") ?? "" },
    })
    return { image, errorCorrection }
  },
  // Creates the label code if the entry has none yet, like printing does.
  getQrCode: (uuid: string) => postData<EntryQrCode>("/api/codes/qr/", { uuid }),
  getQrCodeSettings: () => fetchData<QrCodeSettings>("/api/codes/qr-settings/"),
  getDashboard: () => fetchData<DashboardData>(scopedPath("/api/dashboard/")),
  getEntry: <T>(uuid: string) => getEntry<T>(uuid),
  getMembership: (inventory: string) =>
    fetchData<InventoryMembership>(`/api/inventories/${inventory}/members/`),
  listArticleAttachments: (entry: string) =>
    fetchData<ArticleAttachment[]>(`/api/article-attachments/?entry=${encodeURIComponent(entry)}`),
  listArticles: (query?: Omit<EntryQuery, "type">) =>
    listEntryType<Article>("article", query),
  listAreas: (query?: Omit<EntryQuery, "type">) =>
    listEntryType<Area>("area", query),
  listBoxes: (query?: Omit<EntryQuery, "type">) =>
    listEntryType<Box>("box", query),
  listCategories: () =>
    fetchData<ArticleCategory[]>(scopedPath("/api/article-categories/")),
  listCategoryFields: () =>
    fetchData<CategoryField[]>(scopedPath("/api/category-fields/")),
  listEntries,
  listInventories: () => fetchData<Inventory[]>("/api/inventories/"),
  listShelves: (query?: Omit<EntryQuery, "type">) =>
    listEntryType<Shelf>("shelf", query),
  listThirdPartyProviderConfigurations: () =>
    fetchData<ThirdPartyProviderConfiguration[]>("/api/third-party-providers/configurations/"),
  listTags: () => fetchData<Tag[]>(scopedPath("/api/tags/")),
  createTag: (payload: { inventory: string; name: string; color: string }) => postData<Tag>("/api/tags/", payload),
  updateTag: (uuid: string, payload: { name?: string; color?: string }) => patchData<Tag>(`/api/tags/${uuid}/`, payload),
  deleteTag: (uuid: string) => deleteData<void>(`/api/tags/${uuid}/`),
  listThirdPartyProviders: (inventory: string) =>
    fetchData<ThirdPartyProvider[]>(`/api/third-party-providers/?inventory=${encodeURIComponent(inventory)}`),
  lookupBarcodeProduct: (barcode: string, inventory: string, provider: string | null) =>
    postData<BarcodeProduct>("/api/barcodes/lookup/", { barcode, inventory, provider }),
  lookupCode: (identifier: string, inventory: string) =>
    postData<CodeLookupResult>("/api/codes/lookup/", { identifier, inventory }),
  // For a scan URL, which names its inventory: searches only this one, unlike lookupCode.
  lookupCodeInInventory: (identifier: string, inventoryIdentifier: string) =>
    postData<CodeLookupResult>("/api/codes/lookup/", { identifier, inventory_identifier: inventoryIdentifier }),
  // For a label code scan URL (/i/{code}): label codes are unique in the instance, so no inventory is needed.
  lookupLabelCode: (labelCode: string) =>
    postData<CodeLookupResult>("/api/codes/lookup/", { label_code: labelCode }),
  magicImport: (inventory: string, image: File, provider: string | null) => {
    const payload = new FormData()
    payload.append("inventory", inventory)
    payload.append("image", image)
    if (provider) payload.append("provider", provider)
    return postData<{ articles: MagicArticleDraft[] }>("/api/entries/magic-import/", payload)
  },
  remove: (kind: EntityPath, uuid: string, queryParams?: Record<string, unknown>) =>
    deleteData<void>(`${entryEndpoint(kind)}${uuid}/`, queryParams),
  removeArticleAttachment: (id: number) =>
    deleteData<void>(`/api/article-attachments/?id=${id}`),
  removeMember: (inventory: string, userUuid: string) =>
    deleteData<void>(`/api/inventories/${inventory}/members/${userUuid}/`),
  searchInventory: (query: string, inventory: string) =>
    fetchData<SearchResult[]>(`/api/search/?q=${encodeURIComponent(query)}&inventory=${encodeURIComponent(inventory)}`),
  update: async <T>(kind: EntityPath, uuid: string, payload: CreatePayload) => {
    const result = await patchData<EntryRecord>(`${entryEndpoint(kind)}${uuid}/`, toEntryPayload(kind, payload))
    return entryTypeForPath[kind] ? (await getEntry<T>(result.uuid) ?? result as T) : result as T
  },
  updateInventory: (inventory: string, changes: Partial<Pick<Inventory, "name" | "label_code_grouping">>) =>
    patchData<Inventory>(`/api/inventories/${inventory}/`, changes),
  updateThirdPartyProvider: (uuid: string, payload: { name?: string; api_key?: string }) =>
    patchData<ThirdPartyProvider>(`/api/third-party-providers/${uuid}/`, payload),
  uploadArticleAttachment: (entry: string, file: File) => {
    const payload = new FormData()
    payload.append("file", file)
    return postData<ArticleAttachment>(`/api/article-attachments/?entry=${encodeURIComponent(entry)}`, payload)
  },
}

export type { EntityPath }
