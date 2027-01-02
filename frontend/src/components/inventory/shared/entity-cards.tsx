import { useEffect, useRef, useState } from "react"
import { Archive, Box, DoorOpen, type LucideIcon } from "lucide-react"
import { EntityContextMenu } from "./entity-context-menu"
import { getArticleIcon } from "@/utils/article-icons"
import { getMediaUrl } from "@/utils/api/base"
import type { InventoryViewMode } from "@/hooks/use-inventory-view-mode"
import type { Tag } from "@/utils/api/inventory"

function ArticleImage({ src, alt, className, Icon, iconClass }: { src: string; alt: string; className: string; Icon: LucideIcon; iconClass: string }) {
  const [attempt, setAttempt] = useState(0)
  const [failed, setFailed] = useState(false)
  const retryTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => {
    setAttempt(0)
    setFailed(false)
    return () => {
      if (retryTimer.current !== null) clearTimeout(retryTimer.current)
    }
  }, [src])

  if (failed) return <Icon className={iconClass} />
  return (
    <img
      key={attempt}
      src={src}
      alt={alt}
      loading="lazy"
      decoding="async"
      className={className}
      onError={() => {
        if (attempt >= 2) {
          setFailed(true)
          return
        }
        retryTimer.current = setTimeout(() => setAttempt((current) => current + 1), 750 * (attempt + 1))
      }}
    />
  )
}

type CardProps = { name: string; subtitle?: string | null; icon: LucideIcon; onOpen?: () => void; onRename?: () => void; onDelete?: () => void; badge?: string; viewMode?: InventoryViewMode; tags?: Tag[]; showTags?: boolean }

function EntityCard({ name, subtitle = null, icon: Icon, onOpen, onRename, onDelete, badge, image, viewMode = "grid", tags = [], showTags = false }: CardProps & { image?: string | null }) {
  const imageUrl = getMediaUrl(image)
  const compact = viewMode === "compact"
  const list = viewMode !== "grid"
  
  return (
    <EntityContextMenu label={name} onRename={onRename} onDelete={onDelete}>
      <article onClick={onOpen} className={`group relative cursor-pointer transition ${compact ? "flex min-h-12 items-center gap-3 border-b px-2 py-2 last:border-b-0 hover:bg-muted/50" : list ? "flex min-h-16 items-center gap-3 rounded-2xl border bg-card p-3 hover:border-foreground/20" : "min-h-32 rounded-2xl border bg-card p-4 hover:border-foreground/20"}`}>
        <div className={list ? "flex shrink-0 items-center" : "mb-5 flex items-start justify-between"}>
          <span className={`grid place-items-center overflow-hidden bg-primary/10 text-primary ${compact ? "size-8 rounded-lg" : "size-10 rounded-xl"}`}>
            {imageUrl ? <ArticleImage src={imageUrl} alt="" className="size-full object-cover" Icon={Icon} iconClass={compact ? "size-4" : "size-5"} /> : <Icon className={compact ? "size-4" : "size-5"} />}
          </span>
          {badge && !list && <span className="rounded-full bg-muted px-2 py-0.5 text-xs font-medium">{badge}</span>}
        </div>
        <div className={list ? "min-w-0 flex-1 sm:flex sm:items-center sm:justify-between sm:gap-4" : ""}>
          <div className="min-w-0">
            <h3 className="truncate font-medium">{name}</h3>
            {subtitle && !compact && <p className={`${viewMode === "list" ? "" : "mt-1"} text-sm text-muted-foreground`}>{subtitle}</p>}
            {compact && <div className="flex flex-wrap items-center gap-x-3 gap-y-1">{subtitle && <span className="text-sm text-muted-foreground">{subtitle}</span>}{showTags && tags.map((tag) => <span key={tag.uuid} className="rounded-full border px-1.5 py-0.5 text-xs leading-4" style={{ borderColor: tag.color, backgroundColor: `${tag.color}18` }}>{tag.name}</span>)}</div>}
            {!compact && showTags && (tags.length > 0 || viewMode === "grid") && <div className={`flex flex-wrap gap-1 ${viewMode === "grid" ? "mt-1 min-h-3" : "mt-1"}`}>{tags.map((tag) => <span key={tag.uuid} className="rounded-full border px-1.5 py-0.5 text-[10px] leading-3" style={{ borderColor: tag.color, backgroundColor: `${tag.color}18` }}>{tag.name}</span>)}</div>}
          </div>
        </div>
        {badge && list && !compact && <span className="shrink-0 rounded-full bg-muted px-2 py-0.5 text-xs font-medium">{badge}</span>}
      </article>
    </EntityContextMenu>
  )
}
export const AreaCard = (props: Omit<CardProps, "icon">) => <EntityCard {...props} icon={DoorOpen} />
export const ArticleCard = ({ articleIcon, articleImage, ...props }: Omit<CardProps, "icon"> & { articleIcon?: string | null; articleImage?: string | null }) => <EntityCard {...props} image={articleImage} icon={getArticleIcon(articleIcon)} />
export const BoxCard = (props: Omit<CardProps, "icon">) => <EntityCard {...props} icon={Box} />
export const ShelfCard = (props: Omit<CardProps, "icon">) => <EntityCard {...props} icon={Archive} />
