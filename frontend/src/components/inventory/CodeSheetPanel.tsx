import { useEffect, useRef, useState } from "react"
import { Link } from "react-router"
import { ChevronDown, Printer } from "lucide-react"
import { useTranslation } from "react-i18next"

import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { inventoryApi, type CodePdfOptions, type LabelCodeGrouping, type QrCodeSettings, type UnprintableName } from "@/utils/api/inventory"
import { codeErrorMessage } from "@/utils/code-errors"
import { LABEL_CODE_GROUPINGS, groupingPattern } from "@/utils/label-code"

export type CodeSheetOptions = Omit<CodePdfOptions, "uuids">

const codeTypes: CodePdfOptions["code_type"][] = [
	"qr",
	"barcode",
]

// A sheet whose print waits for the member's answer: the request that was checked, so Continue sends exactly that,
// and the selection and options it was built from.
type PendingPrint = { print: boolean; request: CodePdfOptions; unprintable: UnprintableName[]; selectedIds: Set<string>; options: CodeSheetOptions }

// Names listed in the warning before it says "and N more".
const WARNING_NAMES = 10

type Props = {
	selectedIds: Set<string>
	// Kept by the page, so the options survive a switch to the label printer and back.
	options: CodeSheetOptions
	onOptionsChange: (options: CodeSheetOptions) => void
	defaultGrouping: LabelCodeGrouping
	qrSettings: QrCodeSettings | null
	isGenerating: boolean
	onGeneratingChange: (value: boolean) => void
	onError: (message: string) => void
	// Called after a PDF that may have created label codes, so the list shows them.
	onCodesCreated: () => void
}

// The options and the PDF of code sheets for regular printers (A4, A5, Letter).
export default function CodeSheetPanel({ selectedIds, options, onOptionsChange, defaultGrouping, qrSettings, isGenerating, onGeneratingChange, onError, onCodesCreated }: Props) {
	const { t } = useTranslation()
	const [pendingPrint, setPendingPrint] = useState<PendingPrint | null>(null)
	// The warning belongs to the selection and options it was built from. Every change makes a new set or
	// options object, so any change closes it.
	const warning = pendingPrint && pendingPrint.selectedIds === selectedIds && pendingPrint.options === options ? pendingPrint : null
	// The selection and options of the latest render, so a name check that was still running when one of
	// them changed, or when the panel went away, knows its answer is stale.
	const latest = useRef<{ selectedIds: Set<string>; options: CodeSheetOptions } | null>(null)
	useEffect(() => {
		latest.current = { selectedIds, options }
		return () => { latest.current = null }
	}, [selectedIds, options])

	// Asks first which names the sheet would leave out, and prints once the member has seen them.
	async function openCodes(print: boolean) {
		if (selectedIds.size === 0) {
			onError(t("manageCodes.errors.selectItem"))
			return
		}

		onError("")
		setPendingPrint(null)
		const request: CodePdfOptions = { ...options, uuids: [...selectedIds] }
		const isCurrent = () => latest.current?.selectedIds === selectedIds && latest.current.options === options
		if (options.name) {
			onGeneratingChange(true)
			try {
				const { unprintable } = await inventoryApi.checkCodeNames(request)
				// The selection or an option changed during the check: print nothing for the old one.
				if (!isCurrent()) return
				if (unprintable.length > 0) {
					setPendingPrint({ print, request, unprintable, selectedIds, options })
					return
				}
			} catch (reason) {
				if (isCurrent()) onError(codeErrorMessage(t, reason, t("manageCodes.errors.generate")))
				return
			} finally {
				onGeneratingChange(false)
			}
		}
		await createSheet(request, print)
	}

	async function createSheet(request: CodePdfOptions, print: boolean) {
		onError("")
		onGeneratingChange(true)
		try {
			const pdf = await inventoryApi.generateCodesPdf(request)
			if (request.content === "label_code") onCodesCreated()
			const url = URL.createObjectURL(pdf)
			const pdfWindow = window.open(url, "_blank", "noopener,noreferrer")
			if (print && pdfWindow) {
				pdfWindow.addEventListener("load", () => pdfWindow.print(), { once: true })
			}
			window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
		} catch (reason) {
			onError(codeErrorMessage(t, reason, t("manageCodes.errors.generate")))
		} finally {
			onGeneratingChange(false)
		}
	}

	function continuePrint() {
		if (!warning) return
		const { request, print } = warning
		setPendingPrint(null)
		void createSheet(request, print)
	}

	return (
		<>
			<label className="grid gap-1.5 text-sm font-medium">
				{t("manageCodes.codeType")}
				<select className="h-9 w-full min-w-0 rounded-lg border bg-background px-2" value={options.code_type} onChange={(event) => onOptionsChange({ ...options, code_type: event.target.value as CodePdfOptions["code_type"] })}>
					{codeTypes.map((type) => <option key={type} value={type}>{t(`manageCodes.codeTypes.${type}`)}</option>)}
				</select>
			</label>
			<label className="grid gap-1.5 text-sm font-medium">
				{t("manageCodes.paperSize")}
				<select className="h-9 w-full min-w-0 rounded-lg border bg-background px-2" value={options.size} onChange={(event) => onOptionsChange({ ...options, size: event.target.value as CodePdfOptions["size"] })}>
					<option value="a4">A4</option><option value="a5">A5</option><option value="letter">Letter</option>
				</select>
			</label>
			<label className="grid gap-1.5 text-sm font-medium">
				{t("manageCodes.layout")}
				<select className="h-9 w-full min-w-0 rounded-lg border bg-background px-2" value={options.layout} onChange={(event) => onOptionsChange({ ...options, layout: event.target.value as CodePdfOptions["layout"] })}>
					<option value="vertical">{t("manageCodes.layoutVertical")}</option><option value="horizontal">{t("manageCodes.layoutHorizontal")}</option>
				</select>
			</label>
			<label className="flex items-start gap-2 text-sm">
				<input type="checkbox" className="mt-1" checked={options.name} onChange={(event) => onOptionsChange({ ...options, name: event.target.checked })} />
				<span className="min-w-0">
					<span className="block font-medium">{t("manageCodes.printName")}</span>
					<span className="block text-xs text-muted-foreground">{t("manageCodes.printNameSheetHint")}</span>
				</span>
			</label>
			{options.code_type === "qr" && qrSettings?.include_url && (
				<p className="rounded-lg border bg-muted/40 p-3 text-xs text-muted-foreground">
					{t("manageCodes.urlHint", { url: qrSettings.base_url })}
				</p>
			)}
			{(options.content === "label_code" || options.code_type === "qr") && (
				<Collapsible className="grid gap-3">
					<CollapsibleTrigger className="group flex items-center gap-1 text-sm font-medium text-muted-foreground hover:text-foreground">
						<ChevronDown className="size-4 transition-transform group-data-[panel-open]:rotate-180" />
						{t("manageCodes.advanced")}
					</CollapsibleTrigger>
					<CollapsibleContent className="grid gap-4">
						{options.content === "label_code" && (
							<div className="grid gap-1.5">
								<label className="grid gap-1.5 text-sm font-medium">
									{t("manageCodes.grouping")}
									<select
										className="h-9 w-full min-w-0 rounded-lg border bg-background px-2 font-mono"
										value={options.grouping ?? ""}
										onChange={(event) => onOptionsChange({ ...options, grouping: (event.target.value || undefined) as LabelCodeGrouping | undefined })}
									>
										<option value="">{t("manageCodes.defaultGrouping", { grouping: groupingPattern(defaultGrouping) })}</option>
										{LABEL_CODE_GROUPINGS.map((value) => <option key={value} value={value}>{groupingPattern(value)}</option>)}
									</select>
								</label>
								<p className="text-xs text-muted-foreground">
									{t("manageCodes.groupingHint")}{" "}
									<Link to="/app/inventory-settings#label-codes" className="underline underline-offset-2">{t("manageCodes.changeDefaultGrouping")}</Link>
								</p>
							</div>
						)}
						{options.code_type === "qr" && (
							<label className="grid gap-1.5 text-sm font-medium">
								{t("manageCodes.errorCorrection")}
								<select className="h-9 w-full min-w-0 rounded-lg border bg-background px-2" value={options.error_correction} onChange={(event) => onOptionsChange({ ...options, error_correction: event.target.value as CodePdfOptions["error_correction"] })}>
									<option value="M">{t("manageCodes.errorCorrections.M")}</option>
									<option value="L">{t("manageCodes.errorCorrections.L")}</option>
								</select>
							</label>
						)}
					</CollapsibleContent>
				</Collapsible>
			)}
			{warning && (
				<div role="alert" className="grid gap-2 rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm">
					<p className="font-medium">{t("manageCodes.nameWarningTitle")}</p>
					<p className="text-xs">{t("manageCodes.nameWarningBody", { count: warning.unprintable.length })}</p>
					<ul className="list-disc pl-5 text-xs">
						{warning.unprintable.slice(0, WARNING_NAMES).map((entry) => (
							<li key={entry.uuid} className="break-words">{t("manageCodes.nameWarningEntry", { name: entry.name, characters: entry.characters })}</li>
						))}
					</ul>
					{warning.unprintable.length > WARNING_NAMES && (
						<p className="text-xs">{t("manageCodes.nameWarningMore", { count: warning.unprintable.length - WARNING_NAMES })}</p>
					)}
					<div className="flex gap-2">
						<Button size="sm" onClick={continuePrint} disabled={isGenerating}>{t("manageCodes.nameWarningContinue")}</Button>
						<Button size="sm" variant="outline" onClick={() => setPendingPrint(null)}>{t("manageCodes.nameWarningCancel")}</Button>
					</div>
				</div>
			)}
			<div className="grid gap-2 pt-2">
				<Button variant="outline" onClick={() => void openCodes(true)} disabled={isGenerating || selectedIds.size === 0}>
					<Printer /> {t("manageCodes.print")}
				</Button>
			</div>
		</>
	)
}
