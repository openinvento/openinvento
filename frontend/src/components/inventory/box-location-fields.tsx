import { useEffect, useState } from "react"
import { useTranslation } from "react-i18next"
import { inventoryApi, type Area, type Box, type Shelf } from "@/utils/api/inventory"
import { getBoxOptions, isBoxWithin } from "@/utils/boxes"

export type BoxLocation = Pick<Box, "area" | "shelf" | "parent_box">

/** Selects for the area, shelf and outer box of an existing box. */
export function BoxLocationFields({ box, areas, value, onChange }: {
  box: Box
  areas: Area[]
  value: BoxLocation
  onChange: (location: BoxLocation) => void
}) {
  const { t } = useTranslation()
  const [loaded, setLoaded] = useState<{ area: string; shelves: Shelf[]; boxes: Box[] } | null>(null)
  const [failedArea, setFailedArea] = useState<string | null>(null)
  const { area } = value

  useEffect(() => {
    let active = true
    void Promise.all([
      inventoryApi.listShelves({ within: area }),
      inventoryApi.listBoxes({ within: area }),
    ]).then(([shelves, boxes]) => {
      if (!active) return
      setLoaded({ area, shelves, boxes })
      setFailedArea(null)
    }, () => {
      if (active) setFailedArea(area)
    })
    return () => { active = false }
  }, [area])

  const options = loaded?.area === area ? loaded : null
  // A box can't be moved into itself or into a box inside it.
  const outerBoxes = getBoxOptions(options?.boxes ?? []).filter((option) => !isBoxWithin(option.box, box.uuid, options?.boxes ?? []))
  // A long path must not make the dialog wider than it is.
  const selectClassName = "h-10 min-w-0 rounded-lg border bg-background px-3 font-normal"

  return (
    <>
      {/* The selects stay disabled then, and saving keeps the shelf and outer box. */}
      {failedArea === area && <p role="alert" className="text-sm text-destructive">{t("areas.detail.errors.load")}</p>}
      <label className="grid gap-1.5 text-sm font-medium">
        {t("areas.detail.fields.area")}
        <select
          name="area"
          value={area}
          onChange={(event) => onChange({ area: event.target.value, shelf: null, parent_box: null })}
          className={selectClassName}
        >
          {areas.map((option) => <option key={option.uuid} value={option.uuid}>{option.name}</option>)}
        </select>
      </label>
      <label className="grid gap-1.5 text-sm font-medium">
        {t("areas.detail.fields.shelf")}
        <select
          name="shelf"
          value={value.shelf ?? ""}
          disabled={!options}
          onChange={(event) => onChange({ area, shelf: event.target.value || null, parent_box: null })}
          className={selectClassName}
        >
          <option value="">{t("areas.detail.notOnShelf")}</option>
          {options?.shelves.map((shelf) => <option key={shelf.uuid} value={shelf.uuid}>{shelf.name}</option>)}
        </select>
      </label>
      <label className="grid gap-1.5 text-sm font-medium">
        {t("boxes.parentBox")}
        <select
          name="parent_box"
          value={value.parent_box ?? ""}
          disabled={!options}
          onChange={(event) => {
            const outerBox = outerBoxes.find((option) => option.box.uuid === event.target.value)?.box
            // The box is then where its outer box is.
            onChange({ area, shelf: outerBox ? outerBox.shelf : value.shelf, parent_box: outerBox?.uuid ?? null })
          }}
          className={selectClassName}
        >
          <option value="">{t("boxes.noParentBox")}</option>
          {outerBoxes.map(({ box: outerBox, label }) => <option key={outerBox.uuid} value={outerBox.uuid}>{label}</option>)}
        </select>
      </label>
    </>
  )
}
