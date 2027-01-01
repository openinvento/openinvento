import { useTranslation } from "react-i18next"
import { SearchableOptionPicker, type SearchableOption } from "@/components/inventory/shared/searchable-option-picker"
import type { Box, Shelf } from "@/utils/api/inventory"
import { getBoxOptions } from "@/utils/boxes"

type ArticleLocationPickerProps = {
  shelves: Shelf[]
  boxes: Box[]
  selectedShelf: string
  selectedBox: string
  onShelfChange: (shelfId: string) => void
  onBoxChange: (boxId: string) => void
}

export function ArticleLocationPicker({
  shelves,
  boxes,
  selectedShelf,
  selectedBox,
  onShelfChange,
  onBoxChange,
}: ArticleLocationPickerProps) {
  const { t } = useTranslation()
  const shelfOptions: SearchableOption[] = [
    { id: "", label: t("areas.detail.notOnShelf") },
    ...shelves.map((shelf) => ({ id: shelf.uuid, label: shelf.name })),
  ]
  const boxOptions: SearchableOption[] = [
    { id: "", label: t("areas.detail.noBox") },
    ...getBoxOptions(boxes).map(({ box, label }) => ({ id: box.uuid, label })),
  ]

  return (
    <>
      <SearchableOptionPicker
        label={t("areas.detail.fields.shelf")}
        placeholder={t("articles.page.searchShelvesPlaceholder")}
        emptyLabel={t("articles.page.noShelvesFound")}
        options={shelfOptions}
        value={selectedShelf}
        onChange={onShelfChange}
      />
      <SearchableOptionPicker
        label={t("areas.detail.fields.box")}
        placeholder={t("articles.page.searchBoxesPlaceholder")}
        emptyLabel={t("articles.page.noBoxesFound")}
        options={boxOptions}
        value={selectedBox}
        onChange={onBoxChange}
      />
    </>
  )
}
