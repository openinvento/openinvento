import BaseScreen from "@/layouts/BaseScreen"
import { useEffect, useState, type FormEvent } from "react"
import { LoaderCircle, Search } from "lucide-react"
import { useTranslation } from "react-i18next"
import { useNavigate, useSearchParams } from "react-router"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { inventoryApi, type SearchResult } from "@/utils/api/inventory"
import { useSelectedInventory } from "@/hooks/use-selected-inventory"
import { ArticleCard, BoxCard } from "@/components/inventory/entity-cards"

export default function SearchPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const { inventories, selectedInventoryUuid: selectedInventoryId } = useSelectedInventory()
  const initialQuery = searchParams.get("q")?.trim() ?? ""
  const [inventoryId, setInventoryId] = useState(selectedInventoryId ?? "")
  const [query, setQuery] = useState(initialQuery)
  const [results, setResults] = useState<SearchResult[]>([])
  const [searching, setSearching] = useState(false)
  const [error, setError] = useState("")

  // The chosen inventory follows the selected one when that changes (adjusted during render, not in an effect).
  const [followedInventoryId, setFollowedInventoryId] = useState(selectedInventoryId)
  if (followedInventoryId !== selectedInventoryId) {
    setFollowedInventoryId(selectedInventoryId)
    setInventoryId(selectedInventoryId ?? "")
  }
  // A query in the URL is searched once per query and inventory. Until it settles the page shows the loading state.
  const initialSearch = initialQuery && selectedInventoryId ? `${selectedInventoryId}:${initialQuery}` : null
  const [settledSearch, setSettledSearch] = useState<string | null>(null)
  const loading = initialSearch !== null && settledSearch !== initialSearch
  useEffect(() => {
    if (!initialQuery || !selectedInventoryId) return
    const search = `${selectedInventoryId}:${initialQuery}`
    let active = true
    inventoryApi.searchInventory(initialQuery, selectedInventoryId)
      .then((found) => { if (active) setResults(found) })
      .catch((reason) => { if (active) setError(reason instanceof Error ? reason.message : t("search.errors.load")) })
      .finally(() => { if (active) setSettledSearch(search) })
    return () => { active = false }
  }, [initialQuery, selectedInventoryId, t])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmedQuery = query.trim()
    if (!trimmedQuery || !inventoryId) return

    setSearching(true)
    setError("")
    try {
      setResults(await inventoryApi.searchInventory(trimmedQuery, inventoryId))
    } catch (reason) {
      setResults([])
      setError(reason instanceof Error ? reason.message : t("search.errors.search"))
    } finally {
      setSearching(false)
    }
  }

  return (
    <BaseScreen title={t("search.searchTitle")} description={t("search.searchDescription")}>
      <form onSubmit={submit} className="flex flex-col gap-3 sm:flex-row">
        <div className="relative min-w-0 flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={t("search.placeholder")}
            aria-label={t("search.placeholder")}
            className="h-10 pl-9"
            disabled={loading || inventories.length === 0}
          />
        </div>
        {inventories.length > 1 && (
          <select
            value={inventoryId}
            onChange={(event) => { setInventoryId(event.target.value); setResults([]) }}
            className="h-10 rounded-lg border bg-background px-3 text-sm"
            aria-label={t("search.inventory")}
          >
            {inventories.map((inventory) => <option key={inventory.uuid} value={inventory.uuid}>{inventory.name}</option>)}
          </select>
        )}
        <Button type="submit" disabled={searching || loading || !query.trim() || !inventoryId}>
          {searching || loading ? <LoaderCircle className="animate-spin" /> : <Search />}
          {t("search.submit")}
        </Button>
      </form>

      {error && <p className="mt-4 rounded-lg bg-destructive/10 p-3 text-sm text-destructive">{error}</p>}
      {loading ? (
        <p className="mt-10 text-center text-sm text-muted-foreground">{t("search.loading")}</p>
      ) : inventories.length === 0 ? (
        <p className="mt-10 text-center text-sm text-muted-foreground">{t("search.noInventory")}</p>
      ) : results.length > 0 ? (
        <div className="mt-6 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {results.map((article) => (
            article.type === "box" ? (
              <BoxCard
                key={`${article.type}-${article.uuid}`}
                name={article.name}
                subtitle={`${article.identifier} · ${t("search.box")}`}
                onOpen={() => navigate(`/app/boxes/${article.uuid}`)}
              />
            ) : (
              <ArticleCard
                key={`${article.type}-${article.uuid}`}
                name={article.name}
                subtitle={`${article.identifier} · ${t("search.quantity", { count: article.quantity })}`}
                articleIcon={article.icon}
                articleImage={article.image}
                onOpen={() => navigate(`/app/articles/${article.uuid}`)}
              />
            )
          ))}
        </div>
      ) : query.trim() ? (
        <p className="mt-10 text-center text-sm text-muted-foreground">{t("search.empty")}</p>
      ) : (
        <p className="mt-10 text-center text-sm text-muted-foreground">{t("search.prompt")}</p>
      )}
    </BaseScreen>
  )
}
