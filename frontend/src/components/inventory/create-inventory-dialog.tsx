import * as React from "react"
import { useTranslation } from "react-i18next"
import { useNavigate } from "react-router"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { inventoryApi, setAvailableInventories, setSelectedInventory, type Inventory } from "@/utils/api/inventory"

export function CreateInventoryDialog({
  open,
  onOpenChange,
  inventories,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  inventories: Inventory[]
}) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [inventoryName, setInventoryName] = React.useState("")
  const [creating, setCreating] = React.useState(false)
  const [createError, setCreateError] = React.useState<string | null>(null)

  async function createInventory(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setCreating(true)
    setCreateError(null)
    try {
      const created = await inventoryApi.createInventory(inventoryName)
      setAvailableInventories([...inventories, created])
      setSelectedInventory(created.uuid)
      onOpenChange(false)
      setInventoryName("")
      navigate(0)
    } catch (error) {
      setCreateError(error instanceof Error ? error.message : t("inventorySwitcher.createError"))
    } finally {
      setCreating(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <form onSubmit={createInventory}>
          <DialogHeader>
            <DialogTitle>{t("inventorySwitcher.createTitle")}</DialogTitle>
            <DialogDescription>{t("inventorySwitcher.createDescription")}</DialogDescription>
          </DialogHeader>
          <div className="grid gap-2 py-4">
            <Label htmlFor="inventory-name">{t("inventorySwitcher.name")}</Label>
            <Input id="inventory-name" value={inventoryName} onChange={(event) => setInventoryName(event.target.value)} maxLength={100} required autoFocus />
            {createError && <p role="alert" className="text-sm text-destructive">{createError}</p>}
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)} disabled={creating}>{t("actions.cancel")}</Button>
            <Button type="submit" disabled={creating || !inventoryName.trim()}>{creating ? t("inventorySwitcher.creating") : t("inventorySwitcher.create")}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
