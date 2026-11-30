import { deleteData, fetchData, getApiUrl, postData, putData } from "@/utils/api/base"

export type PublicPageSettings = {
  show_name: boolean
  show_photo: boolean
  allow_contact: boolean
  note: string
}

export type PublicEntry = {
  name: string | null
  has_photo: boolean
  allow_contact: boolean
  note: string
}

// What a scan URL names: a label code (/i/{code}) or an inventory and identifier (/i/{inventory}/{identifier}).
export type PublicScan = { code: string } | { inventory: string; identifier: string }

const publicPath = (scan: PublicScan) =>
  "code" in scan
    ? `/api/publicpage/label/${encodeURIComponent(scan.code)}/`
    : `/api/publicpage/scan/${encodeURIComponent(scan.inventory)}/${encodeURIComponent(scan.identifier)}/`

export const publicPageApi = {
  // 404 when the entry has no public page.
  get: (entryUuid: string) => fetchData<PublicPageSettings>(`/api/publicpage/entries/${entryUuid}/`),
  save: (entryUuid: string, settings: PublicPageSettings) =>
    putData<PublicPageSettings>(`/api/publicpage/entries/${entryUuid}/`, settings),
  remove: (entryUuid: string) => deleteData<void>(`/api/publicpage/entries/${entryUuid}/`),

  // Public, for people who are not signed in.
  view: (scan: PublicScan) => fetchData<PublicEntry>(publicPath(scan)),
  photoUrl: (scan: PublicScan) => getApiUrl(`${publicPath(scan)}photo/`),
  contact: (scan: PublicScan, message: string, contact: string) =>
    postData<void>(`${publicPath(scan)}contact/`, { message, contact }),
}
