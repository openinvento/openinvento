import { useEffect, useState } from "react"
import { RotateCcw, Send, Sparkles } from "lucide-react"
import { useTranslation } from "react-i18next"
import BaseScreen from "@/layouts/BaseScreen"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { MarkdownContent } from "@/components/ui/markdown-content"
import { aiAssistantApi, type LLMChatMessage, type AIAssistantSettingsData } from "../../modules/ai_assistant/api"
import { useSelectedInventory } from "@/hooks/use-selected-inventory"

export default function AIChatPage() {
  const { t } = useTranslation()
  const { selectedInventory } = useSelectedInventory()
  const [assistantSettings, setAssistantSettings] = useState<AIAssistantSettingsData | null>(null)
  const [messages, setMessages] = useState<LLMChatMessage[]>([])
  const [draft, setDraft] = useState("")
  const [sending, setSending] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => {
    setAssistantSettings(null)
    if (selectedInventory) {
      void aiAssistantApi.getSettings(selectedInventory.uuid)
        .then(setAssistantSettings)
        .catch(() => setAssistantSettings(null))
    }
  }, [selectedInventory?.uuid])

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
        history,
      )
      setMessages((current) => [...current, { role: "assistant", content: result.reply }])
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
        <div className="mx-auto flex h-[min(72vh,850px)] w-full max-w-4xl flex-col overflow-hidden rounded-xl border bg-background">
          <div className="flex-1 space-y-5 overflow-y-auto p-4 md:p-6" aria-live="polite">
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
                    <MarkdownContent source={message.content} />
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
            className="border-t p-3 md:p-4"
            onSubmit={(event) => {
              event.preventDefault()
              void sendMessage()
            }}
          >
            <div className="flex items-end gap-2">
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
                className="max-h-40 min-h-11 resize-y"
              />
              <Button
                type="submit"
                size="icon"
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
