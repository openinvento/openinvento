import type { TFunction } from "i18next"

import { ApiError, deleteData, fetchData, getApiUrl, patchData, postData, putData } from "@/utils/api/base"

export type EditMode = "shared" | "owner"

export type CollectionPermissions = {
  is_owner: boolean
  can_edit: boolean
  can_take_over: boolean
}

export type Collection = {
  uuid: string
  inventory: string
  name: string
  description: string
  // API path of the cover image, or null.
  cover: string | null
  owner: { uuid: string; username: string; name: string } | null
  edit_mode: EditMode
  entry_count: number
  permissions: CollectionPermissions
  created_at: string
  updated_at: string
  // Only when listed with ?entry=.
  has_entry?: boolean
}

export type CollectionItem = {
  uuid: string
  name: string
  type: "article" | "box"
  identifier: string
  image: string | null
  location: string[]
  added_at: string
}

export type CollectionDetail = Collection & { entries: CollectionItem[] }

export type Candidate = { uuid: string; name: string; type: "article" | "box" }

const base = "/api/collections/"

export const collectionsApi = {
  list: (inventory: string) => fetchData<Collection[]>(`${base}?inventory=${encodeURIComponent(inventory)}`),
  // The collections of the entry's inventory, each with has_entry.
  forEntry: (entry: string) => fetchData<Collection[]>(`${base}?entry=${encodeURIComponent(entry)}`),
  get: (uuid: string) => fetchData<CollectionDetail>(`${base}${uuid}/`),
  create: (payload: { inventory: string; name: string; description: string }) =>
    postData<CollectionDetail>(base, payload),
  update: (uuid: string, payload: Partial<Pick<Collection, "name" | "description" | "edit_mode">>) =>
    patchData<CollectionDetail>(`${base}${uuid}/`, payload),
  remove: (uuid: string) => deleteData<void>(`${base}${uuid}/`),
  addEntries: (uuid: string, entries: string[]) => postData<CollectionDetail>(`${base}${uuid}/entries/`, { entries }),
  removeEntry: (uuid: string, entry: string) => deleteData<void>(`${base}${uuid}/entries/${entry}/`),
  transfer: (uuid: string, owner: string) => postData<CollectionDetail>(`${base}${uuid}/transfer/`, { owner }),
  takeOver: (uuid: string) => postData<CollectionDetail>(`${base}${uuid}/take-over/`),
  uploadCover: (uuid: string, file: File) => {
    const data = new FormData()
    data.append("cover", file)
    return putData<CollectionDetail>(`${base}${uuid}/cover/`, data)
  },
  removeCover: (uuid: string) => deleteData<CollectionDetail>(`${base}${uuid}/cover/`),
  // Articles and boxes of an inventory, to pick entries from.
  candidates: async (inventory: string) => {
    const query = (type: string) => `/api/entries/?inventory=${encodeURIComponent(inventory)}&type=${type}`
    const [articles, boxes] = await Promise.all([fetchData<Candidate[]>(query("article")), fetchData<Candidate[]>(query("box"))])
    return [...articles, ...boxes]
  },
  coverUrl: (collection: Collection) => (collection.cover ? getApiUrl(collection.cover) : null),
}

/** The translated text for an error of the collections API, by its code; otherwise the given fallback. */
export function collectionErrorMessage(error: unknown, t: TFunction, fallbackKey: string) {
  if (error instanceof ApiError && error.payload && typeof error.payload === "object") {
    const code = (error.payload as { code?: unknown }).code
    if (typeof code === "string") {
      return t(`collections.errors.${code}`, { defaultValue: t(fallbackKey) })
    }
  }
  return t(fallbackKey)
}
