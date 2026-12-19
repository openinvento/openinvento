import { Link } from "react-router"
import { ChevronDown, Printer } from "lucide-react"
import { useTranslation } from "react-i18next"

import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { inventoryApi, type CodePdfOptions, type LabelCodeGrouping, type QrCodeSettings } from "@/utils/api/inventory"
import { LABEL_CODE_GROUPINGS, groupingPattern } from "@/utils/label-code"

export type CodeSheetOptions = Omit<CodePdfOptions, "uuids">

const codeTypes: CodePdfOptions["code_type"][] = [
	"qr",
	"barcode",
]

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

	async function openCodes(print: boolean) {
		if (selectedIds.size === 0) {
			onError(t("manageCodes.errors.selectItem"))
			return
		}

		onError("")
		onGeneratingChange(true)
		try {
			const pdf = await inventoryApi.generateCodesPdf({
				...options,
				uuids: [...selectedIds],
			})
			if (options.content === "label_code") onCodesCreated()
			const url = URL.createObjectURL(pdf)
			const pdfWindow = window.open(url, "_blank", "noopener,noreferrer")
			if (print && pdfWindow) {
				pdfWindow.addEventListener("load", () => pdfWindow.print(), { once: true })
			}
			window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
		} catch (reason) {
			onError(reason instanceof Error ? reason.message : t("manageCodes.errors.generate"))
		} finally {
			onGeneratingChange(false)
		}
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
					<option value="vertical">Vertical</option><option value="horizontal">Horizontal</option>
				</select>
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
			<div className="grid gap-2 pt-2">
				<Button variant="outline" onClick={() => void openCodes(true)} disabled={isGenerating || selectedIds.size === 0}>
					<Printer /> {t("manageCodes.print")}
				</Button>
			</div>
		</>
	)
}
