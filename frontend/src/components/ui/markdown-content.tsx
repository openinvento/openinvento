import { lazy, Suspense } from "react"

const MarkdownRenderer = lazy(() => import("./markdown-content-renderer"))

export function MarkdownContent({ source }: { source: string }) {
  return (
    <Suspense fallback={<div className="whitespace-pre-wrap">{source}</div>}>
      <MarkdownRenderer source={source} />
    </Suspense>
  )
}
