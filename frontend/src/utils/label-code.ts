import type { LabelCodeGrouping } from "@/utils/api/inventory"

const GROUP_SIZES: Record<LabelCodeGrouping, number[]> = {
  "4-4": [4, 4],
  "2-2-2-2": [2, 2, 2, 2],
  none: [8],
}

export const LABEL_CODE_GROUPINGS = Object.keys(GROUP_SIZES) as LabelCodeGrouping[]

/** A label code as printed for people to read, e.g. G65J-JKSJ. Same as format_label_code in the backend. */
export function formatLabelCode(code: string, grouping: LabelCodeGrouping = "4-4") {
  const groups: string[] = []
  let start = 0
  for (const size of GROUP_SIZES[grouping] ?? GROUP_SIZES["4-4"]) {
    groups.push(code.slice(start, start + size))
    start += size
  }
  return groups.join("-")
}

/** What a grouping looks like, for choosing one: XXXX-XXXX. */
export function groupingPattern(grouping: LabelCodeGrouping) {
  return formatLabelCode("XXXXXXXX", grouping)
}
