// Helpers for drag and drop

import i18n from "@/i18n"
import { inventoryApi, type Article, type Box, type Shelf } from "@/utils/api/inventory"

export type InventoryDndItem = {
  kind: "article" | "box" | "shelf"
  id: string
}

export type InventoryDndTarget = {
  kind: "area" | "shelf" | "box"
  id: string
}

type InventoryLocations = {
  articles: Article[]
  boxes: Box[]
  shelves: Shelf[]
}

async function moveBoxWithContents(
  boxId: string,
  area: string,
  shelf: string | null,
  parent: string | null,
) {
  await inventoryApi.update("boxes", boxId, {
    area,
    shelf,
    parent_box: parent,
  })

}

export async function moveInventoryItem(
  item: InventoryDndItem,
  target: InventoryDndTarget,
  locations: InventoryLocations,
) {
  if (item.kind === "article") {
    await moveArticle(item.id, target, locations)
    return
  }

  if (item.kind === "box") {
    await moveBox(item.id, target, locations)
    return
  }

  await moveShelf(item.id, target)
}

async function moveArticle(
  articleId: string,
  target: InventoryDndTarget,
  { boxes, shelves }: InventoryLocations,
) {
  if (target.kind === "area") {
    await inventoryApi.update("articles", articleId, {
      area: target.id,
      shelf: null,
      box: null,
    })
    return
  }

  if (target.kind === "shelf") {
    const shelf = shelves.find((entry) => entry.uuid === target.id)
    if (!shelf) throw new Error(i18n.t("inventoryMove.errors.destinationShelf"))

    await inventoryApi.update("articles", articleId, {
      area: shelf.area,
      shelf: shelf.uuid,
      box: null,
    })
    return
  }

  const box = boxes.find((entry) => entry.uuid === target.id)
  if (!box) throw new Error(i18n.t("inventoryMove.errors.destinationBox"))

  await inventoryApi.update("articles", articleId, {
    area: box.area,
    shelf: box.shelf,
    box: box.uuid,
  })
}

async function moveBox(
  boxId: string,
  target: InventoryDndTarget,
  locations: InventoryLocations,
) {
  const box = locations.boxes.find((entry) => entry.uuid === boxId)
  if (!box) throw new Error(i18n.t("inventoryMove.errors.box"))

  if (target.kind === "area") {
    await moveBoxWithContents(boxId, target.id, null, null)
    return
  }

  if (target.kind === "shelf") {
    const shelf = locations.shelves.find((entry) => entry.uuid === target.id)
    if (!shelf) throw new Error(i18n.t("inventoryMove.errors.destinationShelf"))

    await moveBoxWithContents(boxId, shelf.area, shelf.uuid, null)
    return
  }

  const parent = locations.boxes.find((entry) => entry.uuid === target.id)
  if (!parent) throw new Error(i18n.t("inventoryMove.errors.destinationBox"))
  if (parent.uuid === box.uuid) return

  await moveBoxWithContents(boxId, parent.area, parent.shelf, parent.uuid)
}

async function moveShelf(
  shelfId: string,
  target: InventoryDndTarget,
) {
  if (target.kind !== "area") return

  await inventoryApi.update("shelves", shelfId, { area: target.id })

}
