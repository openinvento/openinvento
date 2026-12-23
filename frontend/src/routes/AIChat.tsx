import { useEffect, useState } from "react"
import { RotateCcw, Send, Sparkles } from "lucide-react"
import { useTranslation } from "react-i18next"
import { useNavigate } from "react-router"
import BaseScreen from "@/layouts/BaseScreen"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { MarkdownContent } from "@/components/ui/markdown-content"
import { AreaCard, ArticleCard, BoxCard, ShelfCard } from "@/components/inventory/entity-cards"
import { aiAssistantApi, type AIAssistantEntry, type LLMChatMessage, type AIAssistantSettingsData } from "../../modules/ai_assistant/api"
import { useSelectedInventory } from "@/hooks/use-selected-inventory"

type ChatMessage = LLMChatMessage & { entries?: AIAssistantEntry[] }
type AssistantSettingsState = {
  inventoryUuid: string
  settings: AIAssistantSettingsData | null
}

export default function AIChatPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { selectedInventory } = useSelectedInventory()
  const [assistantSettingsState, setAssistantSettingsState] = useState<AssistantSettingsState | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [draft, setDraft] = useState("")
  const [sending, setSending] = useState(false)
  const [error, setError] = useState("")
  const selectedInventoryUuid = selectedInventory?.uuid

  useEffect(() => {
    if (!selectedInventoryUuid) return

    let active = true
    void aiAssistantApi.getSettings(selectedInventoryUuid)
      .then((settings) => {
        if (active) setAssistantSettingsState({ inventoryUuid: selectedInventoryUuid, settings })
      })
      .catch(() => {
        if (active) setAssistantSettingsState({ inventoryUuid: selectedInventoryUuid, settings: null })
      })

    return () => {
      active = false
    }
  }, [selectedInventoryUuid])

  const assistantSettings = assistantSettingsState?.inventoryUuid === selectedInventoryUuid
    ? assistantSettingsState?.settings
    : null

  async function sendMessage() {
    const text = draft.trim()
    if (!selectedInventory || !assistantSettings?.provider || !text || sending) return
    setDraft("")
    setError("")
    setSending(true)
    const history = [...messages]
    setMessages([...history, { role: "user", content: text }])

    try {
      const result = await aiAssistantApi.chat(
        selectedInventory.uuid,
        assistantSettings.provider,
        text,
        history.map(({ role, content }) => ({ role, content })),
      )
      setMessages((current) => [...current, { role: "assistant", content: result.reply, entries: result.entries }])
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : t("aiChat.error"))
    } finally { setSending(false) }
  }

  function clearConversation() {
    setMessages([])
    setError("")
  }

  return (
    <BaseScreen
      title={t("aiChat.title")}
      description={selectedInventory?.name}
      actions={
        <Button
          type="button"
          variant="outline"
          disabled={!messages.length || sending}
          onClick={clearConversation}
        >
          <RotateCcw />
          {t("aiChat.clear")}
        </Button>
      }
    >
      {!assistantSettings?.enabled || !assistantSettings.provider ? (
        <p className="rounded-lg border p-4 text-sm text-muted-foreground">
          {t("aiChat.notConfigured")}
        </p>
      ) : (
        <div className="flex h-[calc(100dvh-13rem)] max-h-[850px] min-h-[420px] w-full flex-col overflow-hidden rounded-xl bg-background">
          <div className="min-h-0 flex-1 space-y-5 overflow-y-auto p-4 md:p-6" aria-live="polite">
            {messages.length === 0 && (
              <div className="flex h-full min-h-64 flex-col items-center justify-center gap-3 text-center">
                <Sparkles className="size-8 text-primary" />
                <h2 className="text-xl font-semibold">{t("aiChat.welcome")}</h2>
                <p className="max-w-md text-sm text-muted-foreground">{t("aiChat.description")}</p>
              </div>
            )}
            {messages.map((message, index) => (
              <div
                key={`${index}-${message.role}`}
                className={`flex ${message.role === "user" ? "justify-end" : "justify-start"}`}
              >
                <div
                  className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm ${
                    message.role === "user"
                      ? "bg-primary text-primary-foreground"
                      : "bg-muted"
                  }`}
                >
                  {message.role === "assistant" ? (
                    <>
                      <MarkdownContent source={message.content} />
                      {!!message.entries?.length && (
                        <div className="mt-4 grid gap-2 sm:grid-cols-2">
                          {message.entries.map((entry) => {
                            const subtitle = `${entry.identifier} · ${t(`dashboard.types.${entry.type}`)}${
                              entry.type === "article" ? ` · ${t("search.quantity", { count: entry.quantity })}` : ""
                            }`
                            const onOpen = () => {
                              switch (entry.type) {
                                case "area":
                                  navigate(`/app/areas/${entry.uuid}`)
                                  break
                                case "shelf":
                                  if (entry.parent) navigate(`/app/areas/${entry.parent}`)
                                  break
                                case "box":
                                  navigate(`/app/boxes/${entry.uuid}`)
                                  break
                                case "article":
                                  navigate(`/app/articles/${entry.uuid}`)
                                  break
                              }
                            }
                            switch (entry.type) {
                              case "area":
                                return <AreaCard key={entry.uuid} name={entry.name} subtitle={subtitle} onOpen={onOpen} />
                              case "shelf":
                                return <ShelfCard key={entry.uuid} name={entry.name} subtitle={subtitle} onOpen={entry.parent ? onOpen : undefined} />
                              case "box":
                                return <BoxCard key={entry.uuid} name={entry.name} subtitle={subtitle} onOpen={onOpen} />
                              case "article":
                                return <ArticleCard key={entry.uuid} name={entry.name} subtitle={subtitle} articleIcon={entry.icon} articleImage={entry.image} onOpen={onOpen} />
                            }
                          })}
                        </div>
                      )}
                    </>
                  ) : (
                    <p className="whitespace-pre-wrap">{message.content}</p>
                  )}
                </div>
              </div>
            ))}
            {sending && <p className="text-sm text-muted-foreground">{t("aiChat.thinking")}</p>}
            {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          </div>
          <form
            className="mt-auto shrink-0 border-t p-3 md:p-4"
            onSubmit={(event) => {
              event.preventDefault()
              void sendMessage()
            }}
          >
            <div className="flex items-center gap-2">
              <Textarea
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault()
                    void sendMessage()
                  }
                }}
                rows={1}
                placeholder={t("aiChat.placeholder")}
                aria-label={t("aiChat.placeholder")}
                disabled={sending}
                className="max-h-40 min-h-11 resize-y py-2 leading-6"

              />
              <Button
                type="submit"
                size="icon-lg"
                aria-label={t("aiChat.send")}
                disabled={sending || !draft.trim()}
              >
                <Send />
              </Button>
            </div>
            <p className="mt-2 text-center text-xs text-muted-foreground">
              {t("aiChat.disclaimer")}
            </p>
          </form>
        </div>
      )}
    </BaseScreen>
  )
}
