import { useEffect, useState, type FormEvent } from "react"
import { MessageCircle, Send, Trash2 } from "lucide-react"
import { useTranslation } from "react-i18next"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import type { SlotProps } from "@/slots/slot-manager"
import { getMediaUrl } from "@/utils/api/base"

import { commentsApi, type EntryComment } from "./api"

export default function EntryCommentsCard({ entryUuid }: SlotProps["entry-details"]) {
  return <EntryComments key={entryUuid} entryUuid={entryUuid} />
}

function EntryComments({ entryUuid }: { entryUuid: string }) {
  const { t, i18n } = useTranslation()
  const [comments, setComments] = useState<EntryComment[]>([])
  const [body, setBody] = useState("")
  const [photo, setPhoto] = useState<File | undefined>()
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [editing, setEditing] = useState<string | null>(null)
  const [error, setError] = useState("")

  useEffect(() => {
    let active = true
    void commentsApi.list(entryUuid).then((items) => {
      if (active) setComments(items)
    }).catch((reason: unknown) => {
      if (active) setError(reason instanceof Error ? reason.message : String(reason))
    }).finally(() => {
      if (active) setLoading(false)
    })
    return () => { active = false }
  }, [entryUuid])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!body.trim()) return
    const picker = event.currentTarget.querySelector<HTMLInputElement>('input[type="file"]')
    setSaving(true)
    try {
      const created = await commentsApi.create(entryUuid, body.trim(), photo)
      setComments((current) => [created, ...current])
      setBody("")
      setPhoto(undefined)
      if (picker) picker.value = ""
      setError("")
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setSaving(false)
    }
  }

  async function saveEdit(comment: EntryComment, nextBody: string) {
    setSaving(true)
    try {
      const updated = await commentsApi.update(comment.uuid, nextBody)
      setComments((current) => current.map((item) => item.uuid === updated.uuid ? updated : item))
      setEditing(null)
      setError("")
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setSaving(false)
    }
  }

  async function remove(comment: EntryComment) {
    try {
      await commentsApi.remove(comment.uuid)
      setComments((current) => current.filter((item) => item.uuid !== comment.uuid))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    }
  }

  return (
    <section className="grid gap-4 rounded-xl border bg-muted/15 p-4 sm:p-5" aria-labelledby={`comments-title-${entryUuid}`}>
      <h2 id={`comments-title-${entryUuid}`} className="flex items-center gap-2 text-sm font-semibold"><MessageCircle className="size-4" />{t("comments.title")}</h2>
      <form className="grid gap-3" onSubmit={(event) => void submit(event)}>
        <label className="grid gap-1.5 text-sm font-medium">
          {t("comments.write")}
          <textarea className="min-h-24 rounded-lg border bg-background p-3 font-normal" maxLength={4000} value={body} onChange={(event) => setBody(event.target.value)} placeholder={t("comments.placeholder")} />
        </label>
        <div className="flex flex-wrap items-center gap-3">
          <Input className="max-w-xs" type="file" accept="image/jpeg,image/png" onChange={(event) => setPhoto(event.target.files?.[0])} />
          <Button type="submit" disabled={saving || !body.trim()}><Send className="size-4" />{t("comments.post")}</Button>
        </div>
        <p className="text-xs text-muted-foreground">{t("comments.mentionHint")}</p>
      </form>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {loading ? <p className="text-sm text-muted-foreground">{t("comments.loading")}</p> : comments.length === 0 ? <p className="text-sm text-muted-foreground">{t("comments.empty")}</p> : (
        <ol className="grid gap-3">
          {comments.map((comment) => (
            <CommentItem key={comment.uuid} comment={comment} editing={editing === comment.uuid} saving={saving} onEdit={() => setEditing(comment.uuid)} onCancel={() => setEditing(null)} onSave={(value) => void saveEdit(comment, value)} onRemove={() => void remove(comment)} t={t} language={i18n.language} />
          ))}
        </ol>
      )}
    </section>
  )
}

function CommentItem({ comment, editing, saving, onEdit, onCancel, onSave, onRemove, t, language }: {
  comment: EntryComment; editing: boolean; saving: boolean; onEdit: () => void; onCancel: () => void
  onSave: (value: string) => void; onRemove: () => void; t: (key: string) => string; language: string
}) {
  const [draft, setDraft] = useState(comment.body)
  return (
    <li className="grid gap-2 rounded-lg border bg-background p-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 text-sm"><span className="font-medium">{comment.author_name || comment.author_username}</span><span className="ml-2 text-xs text-muted-foreground">{new Intl.DateTimeFormat(language, { dateStyle: "medium", timeStyle: "short" }).format(new Date(comment.created_at))}</span></div>
        {comment.can_manage && <div className="flex shrink-0 gap-1">{!editing && <Button type="button" size="sm" variant="ghost" onClick={() => { setDraft(comment.body); onEdit() }}>{t("comments.edit")}</Button>}<Button type="button" size="icon" variant="ghost" aria-label={t("comments.delete")} onClick={onRemove}><Trash2 className="size-4" /></Button></div>}
      </div>
      {editing ? <><textarea className="min-h-20 rounded-lg border bg-background p-3 text-sm" maxLength={4000} value={draft} onChange={(event) => setDraft(event.target.value)} /><div className="flex gap-2"><Button type="button" size="sm" disabled={saving || !draft.trim()} onClick={() => onSave(draft.trim())}>{t("comments.save")}</Button><Button type="button" size="sm" variant="outline" onClick={onCancel}>{t("comments.cancel")}</Button></div></> : <p className="whitespace-pre-wrap text-sm">{comment.body}</p>}
      {comment.photo_url && <img className="max-h-64 max-w-full rounded-lg object-contain" src={getMediaUrl(comment.photo_url) ?? undefined} alt={t("comments.photoAlt")} />}
    </li>
  )
}
