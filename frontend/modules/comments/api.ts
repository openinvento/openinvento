import { deleteData, fetchData, patchData, postData } from "@/utils/api/base"

export type EntryComment = {
  uuid: string
  entry: string
  author: number
  author_name: string
  author_username: string
  body: string
  photo_url: string | null
  created_at: string
  updated_at: string
  can_manage: boolean
}

const endpoint = "/api/comments/"

export const commentsApi = {
  list: (entry: string) => fetchData<EntryComment[]>(`${endpoint}?entry=${encodeURIComponent(entry)}`),
  create: (entry: string, body: string, photo?: File) => {
    const data = new FormData()
    data.set("entry", entry)
    data.set("body", body)
    if (photo) data.set("photo", photo)
    return postData<EntryComment>(endpoint, data)
  },
  update: (uuid: string, body: string) => patchData<EntryComment>(`${endpoint}${uuid}/`, { body }),
  remove: (uuid: string) => deleteData<void>(`${endpoint}${uuid}/`),
}
