import ReactMarkdown, { type Components } from "react-markdown"
import remarkBreaks from "remark-breaks"
import remarkGfm from "remark-gfm"

type MarkdownNode = {
  type: string
  value?: string
  ordered?: boolean
  start?: number | null
  children?: MarkdownNode[]
}

function remarkPreserveLiteralPatterns() {
  return (tree: MarkdownNode) => {
    function transform(node: MarkdownNode) {
      if (!node.children) return
      node.children.forEach(transform)

      const children: MarkdownNode[] = []
      for (let index = 0; index < node.children.length; index += 1) {
        const child = node.children[index]
        const previous = children[children.length - 1]
        const next = node.children[index + 1]

        if (
          child.type === "emphasis"
          && child.children?.length === 1
          && child.children[0].type === "text"
          && /^\d+(?:\.\d+)?$/.test(child.children[0].value ?? "")
          && previous?.type === "text"
          && /\d$/.test(previous.value ?? "")
          && next?.type === "text"
          && /^\d/.test(next.value ?? "")
        ) {
          children.push({ type: "text", value: `*${child.children[0].value}*` })
          continue
        }

        if (
          child.type === "list"
          && child.ordered
          && (child.start ?? 1) >= 1000
          && child.children?.length === 1
          && child.children[0].children?.length === 1
          && child.children[0].children[0].type === "paragraph"
          && child.children[0].children[0].children
        ) {
          children.push({
            type: "paragraph",
            children: [
              { type: "text", value: `${child.start}. ` },
              ...child.children[0].children[0].children,
            ],
          })
          continue
        }

        children.push(child)
      }
      node.children = children
    }

    transform(tree)
  }
}

const components: Components = {
  a: ({ children, href }) => <a href={href} className="text-primary underline underline-offset-2">{children}</a>,
  blockquote: ({ children }) => <blockquote className="border-l-2 pl-3 text-muted-foreground">{children}</blockquote>,
  code: ({ children }) => <code className="rounded bg-muted px-1 py-0.5 font-mono text-[0.9em]">{children}</code>,
  h1: ({ children }) => <h1 className="text-xl font-semibold">{children}</h1>,
  h2: ({ children }) => <h2 className="text-lg font-semibold">{children}</h2>,
  h3: ({ children }) => <h3 className="font-semibold">{children}</h3>,
  h4: ({ children }) => <h4 className="font-semibold">{children}</h4>,
  h5: ({ children }) => <h5 className="font-semibold">{children}</h5>,
  h6: ({ children }) => <h6 className="font-semibold">{children}</h6>,
  hr: () => <hr className="border-border" />,
  img: () => null,
  ol: ({ children }) => <ol className="list-decimal pl-5">{children}</ol>,
  p: ({ children }) => <p>{children}</p>,
  pre: ({ children }) => <pre className="overflow-x-auto rounded-md bg-muted p-3">{children}</pre>,
  table: ({ children }) => (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-left">{children}</table>
    </div>
  ),
  td: ({ children }) => <td className="border px-2 py-1">{children}</td>,
  th: ({ children }) => <th className="border px-2 py-1 font-semibold">{children}</th>,
  ul: ({ children }) => <ul className="list-disc pl-5">{children}</ul>,
}

export default function MarkdownContentRenderer({ source }: { source: string }) {
  return (
    <div className="grid gap-3 text-sm leading-6">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkBreaks, remarkPreserveLiteralPatterns]}
        components={components}
      >
        {source}
      </ReactMarkdown>
    </div>
  )
}
