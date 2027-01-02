import { useMemo } from "react"
import { useTranslation } from "react-i18next"

import {
  Combobox,
  ComboboxCollection,
  ComboboxContent,
  ComboboxEmpty,
  ComboboxGroup,
  ComboboxInput,
  ComboboxItem,
  ComboboxLabel,
  ComboboxList,
} from "@/components/ui/combobox"

import type { Candidate } from "./api"

type EntryPickerProps = {
  candidates: Candidate[]
  value: Candidate | null
  onValueChange: (value: Candidate | null) => void
  disabled?: boolean
}

/** Picks one article or box, grouped by type. */
export default function EntryPicker({ candidates, value, onValueChange, disabled }: EntryPickerProps) {
  const { t } = useTranslation()
  const groups = useMemo(() => [
    { label: t("collections.articles"), items: candidates.filter((entry) => entry.type === "article") },
    { label: t("collections.boxes"), items: candidates.filter((entry) => entry.type === "box") },
  ].filter((group) => group.items.length > 0), [candidates, t])

  return (
    <Combobox<Candidate>
      items={groups}
      value={value}
      onValueChange={onValueChange}
      itemToStringValue={(entry) => entry.uuid}
      itemToStringLabel={(entry) => entry.name}
      disabled={disabled || candidates.length === 0}
    >
      <ComboboxInput className="h-9 w-full" placeholder={t("collections.pickEntry")} showClear />
      <ComboboxContent>
        <ComboboxEmpty>{t("collections.noCandidates")}</ComboboxEmpty>
        <ComboboxList>
          {(group) => <ComboboxGroup key={group.label} items={group.items}>
            <ComboboxLabel>{group.label}</ComboboxLabel>
            <ComboboxCollection>
              {(entry) => <ComboboxItem key={entry.uuid} value={entry}>{entry.name}</ComboboxItem>}
            </ComboboxCollection>
          </ComboboxGroup>}
        </ComboboxList>
      </ComboboxContent>
    </Combobox>
  )
}
