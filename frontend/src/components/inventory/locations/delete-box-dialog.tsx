import { useState, type FormEvent } from "react"
import { useTranslation } from "react-i18next"
import { InventoryModal } from "@/components/inventory/shared/inventory-modal"
import { inventoryApi, type Box } from "@/utils/api/inventory"

/** Asks whether the contents of a box are deleted with it or move to its parent. Closed while box is null. */
export function DeleteBoxDialog({ box, onClose, onDeleted }: {
  box: Box | null
  onClose: () => void
  onDeleted: () => Promise<void>
}) {
  const { t } = useTranslation()
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState("")

  function close() {
    setError("")
    onClose()
  }

  async function deleteBox(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!box) return
    const deleteContents = new FormData(event.currentTarget).get("delete-contents") === "with"
    setDeleting(true)
    setError("")
    try {
      await inventoryApi.remove("boxes", box.uuid, { delete_contents: deleteContents })
      close()
      await onDeleted()
      window.dispatchEvent(new Event("openinvento:inventory-moved"))
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("areas.detail.errors.delete"))
    } finally {
      setDeleting(false)
    }
  }

  return (
    <InventoryModal
      title={box ? t("areas.detail.deleteBoxTitle", { name: box.name }) : ""}
      open={box !== null}
      submitting={deleting}
      submitLabel={t("areas.detail.deleteBox")}
      submittingLabel={t("areas.detail.deleting")}
      onClose={close}
      onSubmit={deleteBox}
    >
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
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
  )
}
