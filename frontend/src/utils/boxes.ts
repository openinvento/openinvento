// Helpers for boxes inside boxes

import type { TFunction } from "i18next"
import type { Article, Box } from "@/utils/api/inventory"

// The box and the boxes around it, from the outermost to the box itself. Boxes missing from the list end the path.
function getBoxChain(box: Box, boxes: Box[]) {
  const byId = new Map(boxes.map((item) => [item.uuid, item]))
  const chain: Box[] = []
  let node: Box | undefined = box
  while (node && !chain.includes(node)) {
    chain.unshift(node)
    node = node.parent_box ? byId.get(node.parent_box) : undefined
  }
  return chain
}

/** Whether a box is the outer box itself or somewhere inside it. */
export function isBoxWithin(box: Box, outerBoxId: string, boxes: Box[]) {
  return getBoxChain(box, boxes).some((item) => item.uuid === outerBoxId)
}

/** Options for a box select. An inner box has its path as label, so boxes with the same name can be told apart. */
export function getBoxOptions(boxes: Box[]) {
  return boxes
    .map((box) => ({ box, label: getBoxChain(box, boxes).map((item) => item.name).join(" / ") }))
    .sort((a, b) => a.label.localeCompare(b.label, undefined, { numeric: true }))
}

/** What is directly in a box, for example "2 boxes · 5 articles". The boxes are only named if there are any. */
export function getBoxSummary(t: TFunction, boxId: string, boxes: Box[], articles: Article[]) {
  const boxCount = boxes.filter((box) => box.parent_box === boxId).length
  const articleCount = articles.filter((article) => article.box === boxId).length
  return [
    ...(boxCount > 0 ? [t("areas.detail.summaryBoxes", { count: boxCount })] : []),
    t("areas.detail.articleCount", { count: articleCount }),
  ].join(" · ")
}
