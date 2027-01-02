import { useEffect, useRef, useState, type FormEvent } from "react"
import { Mic, MicOff, Sparkles } from "lucide-react"
import { useTranslation } from "react-i18next"
import { Button } from "@/components/ui/button"
import { ResponsivePopover, ResponsivePopoverContent, ResponsivePopoverTrigger } from "@/components/ui/responsive-popover"
import { getEnabledModules } from "@/utils/api/modules"
import { aiAssistantApi, type AIQuickCreationResult } from "./api"

interface SpeechRecognitionResultLike {
  0: { transcript: string }
  isFinal: boolean
}

interface SpeechRecognitionEventLike {
  resultIndex: number
  results: ArrayLike<SpeechRecognitionResultLike>
}

interface SpeechRecognitionLike {
  continuous: boolean
  interimResults: boolean
  lang: string
  onend: (() => void) | null
  onerror: (() => void) | null
  onresult: ((event: SpeechRecognitionEventLike) => void) | null
  start: () => void
  stop: () => void
}

type SpeechRecognitionConstructor = new () => SpeechRecognitionLike

export default function AIQuickCreation({
  inventoryUuid,
  onApply,
}: {
  inventoryUuid?: string
  onApply: (result: AIQuickCreationResult) => void
}) {
  const { t } = useTranslation()
  const [enabledInventory, setEnabledInventory] = useState<string | null>(null)
  const [expanded, setExpanded] = useState(false)
  const [prompt, setPrompt] = useState("")
  const [isListening, setIsListening] = useState(false)
  const [speechError, setSpeechError] = useState("")
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<{ inventoryUuid: string; message: string } | null>(null)
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null)
  const speechRecognitionConstructor = typeof window === "undefined"
    ? undefined
    : (window as Window & {
      SpeechRecognition?: SpeechRecognitionConstructor
      webkitSpeechRecognition?: SpeechRecognitionConstructor
    }).SpeechRecognition
      ?? (window as Window & { webkitSpeechRecognition?: SpeechRecognitionConstructor }).webkitSpeechRecognition
  const enabled = inventoryUuid !== undefined && enabledInventory === inventoryUuid
  const currentError = error && error.inventoryUuid === inventoryUuid ? error.message : ""

  useEffect(() => () => {
    recognitionRef.current?.stop()
  }, [])

  useEffect(() => {
    let active = true
    if (!inventoryUuid) return

    void getEnabledModules().then((modules) => {
      if (!active || !modules.includes("ai_assistant")) return null
      return aiAssistantApi.getSettings(inventoryUuid)
    }).then((settings) => {
      if (!settings) return
      if (active && settings.quick_creation_enabled && settings.quick_creation_provider) {
        setEnabledInventory(inventoryUuid)
      } else if (active) {
        setEnabledInventory(null)
      }
    }).catch((reason: unknown) => {
      if (active) {
        setError({
          inventoryUuid,
          message: reason instanceof Error ? reason.message : t("aiQuickCreation.error"),
        })
      }
    })

    return () => {
      active = false
    }
  }, [inventoryUuid, t])

  async function generate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!inventoryUuid || !prompt.trim() || loading) return

    recognitionRef.current?.stop()
    setLoading(true)
    setError(null)
    try {
      onApply(await aiAssistantApi.quickCreate(inventoryUuid, prompt.trim()))
    } catch (reason) {
      setError({
        inventoryUuid,
        message: reason instanceof Error ? reason.message : t("aiQuickCreation.error"),
      })
    } finally {
      setLoading(false)
    }
  }

  function toggleSpeechRecognition() {
    if (recognitionRef.current) {
      recognitionRef.current.stop()
      return
    }
    if (!speechRecognitionConstructor) return

    setSpeechError("")
    const recognition = new speechRecognitionConstructor()
    recognition.continuous = true
    recognition.interimResults = false
    recognition.lang = navigator.language
    recognition.onresult = (event) => {
      for (let index = event.resultIndex; index < event.results.length; index++) {
        const result = event.results[index]
        const transcript = result.isFinal ? result[0].transcript.trim() : ""
        if (transcript) {
          setPrompt((current) => `${current}${current && !/\s$/.test(current) ? " " : ""}${transcript}`)
        }
      }
    }
    recognition.onerror = () => setSpeechError(t("aiQuickCreation.speechError"))
    recognition.onend = () => {
      recognitionRef.current = null
      setIsListening(false)
    }
    recognitionRef.current = recognition

    try {
      recognition.start()
      setIsListening(true)
    } catch {
      recognitionRef.current = null
      setSpeechError(t("aiQuickCreation.speechError"))
    }
  }

  function closePrompt() {
    recognitionRef.current?.stop()
    setExpanded(false)
  }

  function handleOpenChange(open: boolean) {
    setExpanded(open)
    if (!open) recognitionRef.current?.stop()
  }

  if (!inventoryUuid || (!enabled && !currentError)) return null

  return (
    <div>
      {currentError && <p role="alert" className="text-sm text-destructive">{currentError}</p>}
      {enabled && (
        <ResponsivePopover open={expanded} onOpenChange={handleOpenChange}>
          <ResponsivePopoverTrigger
            render={
              <Button type="button" variant="outline" className="w-fit" aria-haspopup="dialog" aria-expanded={expanded}>
                <Sparkles /> {t("aiQuickCreation.open")}
              </Button>
            }
          />
          <ResponsivePopoverContent align="end" className="w-[min(28rem,calc(100vw-2rem))] p-4" title={t("aiQuickCreation.promptLabel")}>
            <form className="grid gap-3 pt-3" onSubmit={(event) => void generate(event)}>
              <label className="grid gap-1.5 text-sm font-medium">
                <span className="sr-only">{t("aiQuickCreation.promptLabel")}</span>
                <div className="relative">
                  <textarea
                    autoFocus
                    required
                    maxLength={4000}
                    rows={3}
                    value={prompt}
                    onChange={(event) => setPrompt(event.target.value)}
                    placeholder={t("aiQuickCreation.promptPlaceholder")}
                    className="w-full rounded-lg border border-input bg-background px-3 py-2 pr-12 text-sm font-normal outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
                  />
                  {speechRecognitionConstructor && (
                    <Button
                      type="button"
                      variant="outline"
                      size="icon"
                      className="absolute right-2 top-1/2 -translate-y-1/2 rounded-full shadow-sm aria-pressed:border-destructive aria-pressed:bg-destructive aria-pressed:text-destructive-foreground"
                      aria-label={t(isListening ? "aiQuickCreation.stopListening" : "aiQuickCreation.startListening")}
                      aria-pressed={isListening}
                      title={t(isListening ? "aiQuickCreation.stopListening" : "aiQuickCreation.startListening")}
                      onClick={toggleSpeechRecognition}
                    >
                      {isListening ? <MicOff /> : <Mic />}
                    </Button>
                  )}
                </div>
              </label>
              {speechError && <p role="alert" className="text-sm text-destructive">{speechError}</p>}
              <div className="flex flex-wrap gap-2">
                <Button type="submit" disabled={loading || !prompt.trim()}>
                  <Sparkles /> {loading ? t("aiQuickCreation.generating") : t("aiQuickCreation.generate")}
                </Button>
                <Button type="button" variant="ghost" disabled={loading} onClick={closePrompt}>
                  {t("actions.cancel")}
                </Button>
              </div>
            </form>
          </ResponsivePopoverContent>
        </ResponsivePopover>
      )}
    </div>
  )
}
