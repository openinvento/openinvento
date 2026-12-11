import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { Link, useNavigate } from "react-router"
import { ChevronDown, Download, Printer, ScanBarcode, ScanLine } from "lucide-react"

import Scanner from "@/components/qr-bar-code/Scanner"
import ScanMatchesModal from "@/components/inventory/ScanMatchesModal"
import ExternalBarcodeScannerModal from "@/components/qr-bar-code/ExternalBarcodeScannerModal"
import { Button } from "@/components/ui/button"
import BaseScreen from "@/layouts/BaseScreen"
import { ApiError } from "@/utils/api/base"
import { inventoryApi, type CodeLookupMatch, type CodePdfOptions, type LabelCodeGrouping, type LabelLayout, type LabelOptions, type QrCodeSettings, type UnprintableName } from "@/utils/api/inventory"
import { lookupScannedCode, openInventoryOfEntry } from "@/utils/scan-code"
import { LABEL_CODE_GROUPINGS, formatLabelCode, groupingPattern } from "@/utils/label-code"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { useSelectedInventory } from "@/hooks/use-selected-inventory"
import { useTranslation } from "react-i18next"
import { Input } from "@/components/ui/input"

type CodeItem = {
	uuid: string
	identifier: string
	label_code?: string | null
	name: string
	type: "area" | "shelf" | "box" | "article"
}

const codeTypes: CodePdfOptions["code_type"][] = [
	"qr",
	"barcode",
]

const contents: CodePdfOptions["content"][] = [
	"label_code",
	"identifier",
]

async function loadCodeItems(): Promise<CodeItem[]> {
	const [areas, shelves, boxes, articles] = await Promise.all([
		inventoryApi.listAreas(),
		inventoryApi.listShelves(),
		inventoryApi.listBoxes(),
		inventoryApi.listArticles(),
	])
	return [
		...areas.map((item) => ({ ...item, type: "area" as const })),
		...shelves.map((item) => ({ ...item, type: "shelf" as const })),
		...boxes.map((item) => ({ ...item, type: "box" as const })),
		...articles.map((item) => ({ ...item, type: "article" as const })),
	]
}

type Output = "sheet" | "tape"

// Preview scale: 36 mm tape comes out 80 px high.
const PREVIEW_PX_PER_MM = 2.2

type LabelPreview = { url: string; errorCorrection: string; lengthMm: number }

// A sheet whose print waits for the member's answer: the request that was checked, so Continue sends exactly that.
type PendingPrint = { print: boolean; request: CodePdfOptions; unprintable: UnprintableName[] }

// The server's error codes the page translates. Other errors show the server's English text.
const ERROR_CODES = ["label_name_unprintable", "invalid_parameter"]
// Names listed in the warning before it says "and N more".
const WARNING_NAMES = 10

export default function ManageCodes() {
    const { t } = useTranslation()
	const navigate = useNavigate()

	const [items, setItems] = useState<CodeItem[]>([])
	const [searchQuery, setSearchQuery] = useState("")
	// Derived, so the list reloaded after printing is filtered exactly like the one being searched.
	const filteredItems = useMemo(() => {
		const query = searchQuery.trim().toLowerCase()
		return query ? items.filter((item) => item.name.toLowerCase().includes(query)) : items
	}, [items, searchQuery])
	const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
	const [options, setOptions] = useState<Omit<CodePdfOptions, "uuids" | "name">>({
		code_type: "qr",
		size: "a4",
		layout: "vertical",
		error_correction: "M",
		// Per print job, never stored: label codes stay valid when the identifier changes.
		content: "label_code",
	})

	const latestReload = useRef(0)

	const [output, setOutput] = useState<Output>("sheet")
	const [labelOptions, setLabelOptions] = useState<LabelOptions | null>(null)
	const [labelMediaId, setLabelMediaId] = useState("")
	const [labelLayout, setLabelLayout] = useState<LabelLayout>("large")
	// Sheets print the name unless it is unticked, like the server's default. Labels for tape only print it when ticked.
	const [sheetName, setSheetName] = useState(true)
	const [tapeName, setTapeName] = useState(false)
	const [pendingPrint, setPendingPrint] = useState<PendingPrint | null>(null)
	// Counts changes to the selection and the sheet options, so a name check that was still
	// running when one happened knows its answer is stale.
	const nameCheck = useRef(0)
	const [labelPreview, setLabelPreview] = useState<{ key: string; labels: Partial<Record<LabelLayout, LabelPreview>> } | null>(null)

	const [isScannerOpen, setIsScannerOpen] = useState(false)
	const [matchChoices, setMatchChoices] = useState<CodeLookupMatch[] | null>(null)

	// A barcode scanner in keyboard (HID) mode types into the field of this dialog, like a person would.
	const [useExternalBarcodeScanner, setUseExternalBarcodeScanner] = useState(false)
	const [isLoading, setIsLoading] = useState(true)
	const [isGenerating, setIsGenerating] = useState(false)
	const [error, setError] = useState("")
	const [qrSettings, setQrSettings] = useState<QrCodeSettings | null>(null)
	const { selectedInventoryUuid: selectedInventory, selectedInventory: inventory } = useSelectedInventory()
	const defaultGrouping = inventory?.label_code_grouping ?? "4-4"
	// The grouping can suit the label size, so it can be changed per print job without changing the default.
	const grouping = options.grouping ?? defaultGrouping

	// Camera and external scanner both end up here, with a bare identifier, a scan URL or a product barcode.
	async function handleCodeDetected(code: string) {
		const { matches } = await lookupScannedCode(code.trim(), selectedInventory)
		if (matches.length === 1) return openMatch(matches[0])
		// The same product can be stored in several places, so opening the first match could pick the wrong one.
		setIsScannerOpen(false)
		setUseExternalBarcodeScanner(false)
		setMatchChoices(matches)
	}

	async function openMatch(match: CodeLookupMatch) {
		const target = await openInventoryOfEntry(match)
		if (!target) throw new Error(t("manageCodes.externalScanner.errors.lookup"))
		// The mounted layout only loads the selected inventory on load, like the inventory switcher.
		if (target.inventoryChanged) window.location.assign(target.path)
		else navigate(target.path)
	}

	useEffect(() => {
		// Only for the hint before printing, so a failure just leaves it out.
		inventoryApi.getQrCodeSettings().then(setQrSettings).catch(() => setQrSettings(null))
	}, [])
		

	// Also after printing with label codes, so codes created for the print show up in the list.
	const reloadItems = useCallback(() => {
		const reload = ++latestReload.current
		return loadCodeItems()
			.then((loaded) => {
				// An older reload can finish after a newer one, so only the newest response updates the list.
				if (reload === latestReload.current) setItems(loaded)
			})
			.catch((reason) => setError(reason instanceof Error ? reason.message : t("manageCodes.errors.load")))
			.finally(() => setIsLoading(false))
	}, [t])

	useEffect(() => {
		void reloadItems()
	}, [reloadItems])

	// The tapes the server renders labels for; without them the page offers only the PDF.
	useEffect(() => {
		inventoryApi.getCodeLabelOptions().then(setLabelOptions).catch(() => setLabelOptions(null))
	}, [])
	const labelMedia = labelOptions?.media.find((media) => media.id === (labelMediaId || labelOptions.default_media)) ?? labelOptions?.media[0]
	// A layout picked for another tape falls back to the first one that fits this tape.
	const activeLayout = labelMedia && !labelMedia.layouts.includes(labelLayout) ? labelMedia.layouts[0] : labelLayout

	// The preview shows the real label of the first selected entry in each layout of the tape.
	const firstSelectedId = selectedIds.values().next().value
	const previewItem = items.find((item) => item.uuid === firstSelectedId)
	const previewUuid = output === "tape" ? previewItem?.uuid : undefined
	// Content and grouping change the printed code; a label code created by a download replaces the sample code.
	const previewContent = options.content
	const previewLabelCode = previewItem?.label_code ?? ""
	// The printed name too, so a renamed entry gets a new preview after the list reloads.
	const previewName = tapeName ? previewItem?.name ?? "" : ""
	const previewKey = previewUuid && labelMedia ? `${previewUuid}|${labelMedia.id}|${tapeName}|${previewName}|${previewContent}|${grouping}|${previewLabelCode}` : ""
	const previewUsesSampleCode = previewContent === "label_code" && !previewLabelCode
	const labelPreviews = labelPreview && labelPreview.key === previewKey ? labelPreview.labels : {}
	useEffect(() => {
		if (!previewUuid || !labelMedia) return
		let cancelled = false
		let shown: Partial<Record<LabelLayout, LabelPreview>> | null = null
		const media = labelMedia
		void Promise.all(media.layouts.map(async (layout) => {
			const { image, errorCorrection } = await inventoryApi.generateCodeLabel({ uuid: previewUuid, media: media.id, layout, name: tapeName, content: previewContent, grouping: options.grouping, preview: true })
			const { width } = await createImageBitmap(image)
			// The image runs along the tape at the printer's resolution.
			return { layout, image, errorCorrection, lengthMm: Math.round(width / media.dpi * 25.4) }
		})).then((results) => {
			// Object URLs are only created for previews that are still wanted, so cleanup can revoke all of them.
			if (cancelled) return
			shown = Object.fromEntries(results.map(({ layout, image, ...label }) => [layout, { ...label, url: URL.createObjectURL(image) }]))
			setLabelPreview({ key: previewKey, labels: shown })
		}).catch(() => {
			// Only a preview: without it the layouts are still described in words.
		})
		return () => {
			cancelled = true
			const revoked = shown
			if (!revoked) return
			Object.values(revoked).forEach((label) => URL.revokeObjectURL(label.url))
			// Drop the revoked previews, unless a newer effect has replaced them already.
			setLabelPreview((current) => (current?.labels === revoked ? null : current))
		}
	}, [previewKey, previewUuid, labelMedia, tapeName, previewContent, options.grouping])

	// The warning belongs to the selection and options it was built from, so any change closes it
	// and drops the answer of a check that is still running.
	function closeWarning() {
		nameCheck.current += 1
		setPendingPrint(null)
	}

	function changeOptions(next: typeof options) {
		closeWarning()
		setOptions(next)
	}
	function toggleSelected(uuid: string) {
		closeWarning()
		setSelectedIds((current) => {
			const next = new Set(current)
			if (next.has(uuid)) next.delete(uuid)
			else next.add(uuid)
			return next
		})
	}

	function toggleAll() {
		closeWarning()
		setSelectedIds((current) => current.size === items.length ? new Set() : new Set(items.map((item) => item.uuid)))
	}

	// One checkbox per output, each with its own state and the hint of that output.
	function nameField(target: Output) {
		const checked = target === "tape" ? tapeName : sheetName
		return (
			<label className="flex items-start gap-2 text-sm">
				<input
					type="checkbox"
					className="mt-1"
					checked={checked}
					onChange={(event) => {
						if (target === "tape") {
							setTapeName(event.target.checked)
						} else {
							// The warning was made for the old setting.
							closeWarning()
							setSheetName(event.target.checked)
						}
					}}
				/>
				<span className="min-w-0">
					<span className="block font-medium">{t("manageCodes.printName")}</span>
					<span className="block text-xs text-muted-foreground">{t(target === "tape" ? "manageCodes.printNameHint" : "manageCodes.printNameSheetHint")}</span>
				</span>
			</label>
		)
	}

	// The server answers in English with a code and the characters; the page translates by code.
	function codeErrorMessage(reason: unknown, fallback: string) {
		if (!(reason instanceof Error)) return fallback
		const payload = reason instanceof ApiError && reason.payload && typeof reason.payload === "object" ? reason.payload as Record<string, unknown> : {}
		const code = typeof payload.code === "string" ? payload.code : ""
		if (!ERROR_CODES.includes(code)) return reason.message
		return t(`manageCodes.errors.${code}`, { characters: typeof payload.characters === "string" ? payload.characters : "" })
	}

	// Asks first which names the sheet would leave out, and prints once the member has seen them.
	async function openCodes(print: boolean) {
		if (selectedIds.size === 0) {
			setError(t("manageCodes.errors.selectItem"))
			return
		}

		setError("")
		closeWarning()
		const check = nameCheck.current
		const request: CodePdfOptions = { ...options, name: sheetName, uuids: [...selectedIds] }
		if (sheetName) {
			setIsGenerating(true)
			try {
				const { unprintable } = await inventoryApi.checkCodeNames(request)
				// The selection or an option changed during the check: print nothing for the old one.
				if (check !== nameCheck.current) return
				if (unprintable.length > 0) {
					setPendingPrint({ print, request, unprintable })
					return
				}
			} catch (reason) {
				if (check === nameCheck.current) setError(codeErrorMessage(reason, t("manageCodes.errors.generate")))
				return
			} finally {
				setIsGenerating(false)
			}
		}
		await createSheet(request, print)
	}

	async function createSheet(request: CodePdfOptions, print: boolean) {
		setError("")
		setIsGenerating(true)
		try {
			const pdf = await inventoryApi.generateCodesPdf(request)
			if (request.content === "label_code") void reloadItems()
			const url = URL.createObjectURL(pdf)
			const pdfWindow = window.open(url, "_blank", "noopener,noreferrer")
			if (print && pdfWindow) {
				pdfWindow.addEventListener("load", () => pdfWindow.print(), { once: true })
			}
			window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
		} catch (reason) {
			setError(codeErrorMessage(reason, t("manageCodes.errors.generate")))
		} finally {
			setIsGenerating(false)
		}
	}

	function continuePrint() {
		if (!pendingPrint) return
		const { request, print } = pendingPrint
		setPendingPrint(null)
		void createSheet(request, print)
	}

	async function downloadLabels() {
		if (selectedIds.size === 0) {
			setError(t("manageCodes.errors.selectItem"))
			return
		}
		if (labelOptions && selectedIds.size > labelOptions.max_labels) {
			setError(t("manageCodes.errors.tooManyLabels", { max: labelOptions.max_labels, count: selectedIds.size }))
			return
		}

		setError("")
		setIsGenerating(true)
		try {
			if (!labelMedia) return
			const file = await inventoryApi.generateCodeLabels({ uuids: [...selectedIds], media: labelMedia.id, layout: activeLayout, name: tapeName, content: options.content, grouping: options.grouping })
			const url = URL.createObjectURL(file)
			const link = document.createElement("a")
			link.href = url
			link.download = file.type === "application/zip" ? "openinvento-labels.zip" : `${previewItem?.identifier ?? "openinvento"}-label.png`
			link.click()
			window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
		} catch (reason) {
			setError(codeErrorMessage(reason, t("manageCodes.errors.label")))
		} finally {
			// Codes created for the download show up in the list and replace the preview's sample code.
			// Reloaded after a failure too, in case codes were stored before it.
			if (options.content === "label_code") void reloadItems()
			setIsGenerating(false)
		}
	}

	return (
		<BaseScreen
			fullWidth
			title={t("manageCodes.title")}
			description={t("manageCodes.description")}
		>
            <div className="mb-6 flex items-center justify-center gap-3">
                <Button className="flex-1 py-6 mb-5" onClick={() => setIsScannerOpen(true)}>
                    <ScanLine /> {t("manageCodes.scan")}
                </Button>
				<Button 
					variant="outline" size="icon" className="border-dashed py-6 mb-5 w-1/12" 
					onClick={() => setUseExternalBarcodeScanner(true)} title={t("manageCodes.useExternalBarcodeScanner")}
				>
					<ScanBarcode className="h-5 w-5 text-muted-foreground" />
				</Button>
            </div>
			{isScannerOpen ? (
				<Scanner onClose={() => setIsScannerOpen(false)} onCodeDetected={handleCodeDetected} />
			) : (
				<div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
					<section className="min-w-0 rounded-xl border bg-card">
						<div className="flex flex-wrap items-center justify-between gap-3 p-4 pb-0">
							<div>
								<h2 className="font-semibold">{t("manageCodes.inventoryItems")}</h2>
								<p className="text-sm text-muted-foreground">{t("manageCodes.selectedCount", { selected: selectedIds.size, total: items.length })}</p>
							</div>
							<Button variant="outline" size="sm" onClick={toggleAll} disabled={items.length === 0}>
								{selectedIds.size === items.length ? t("manageCodes.clearSelection") : t("manageCodes.selectAll")}
							</Button>
						</div>
						<div className="flex items-center justify-between gap-3 border-b p-4">
							<Input placeholder={t("manageCodes.searchPlaceholder")} value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} />
						</div>
						{error && <p className="border-b bg-destructive/10 p-3 text-sm text-destructive">{error}</p>}
						{isLoading ? (
							<p className="p-6 text-sm text-muted-foreground">{t("manageCodes.loading")}</p>
						) : items.length === 0 ? (
							<p className="p-6 text-sm text-muted-foreground">{t("manageCodes.noItems")}</p>
						) : (
							<div className="divide-y">
								{filteredItems.map((item) => (
									<label key={item.uuid} className="flex cursor-pointer items-center gap-3 p-4 transition-colors hover:bg-muted/50">
										<input type="checkbox" checked={selectedIds.has(item.uuid)} onChange={() => toggleSelected(item.uuid)} />
										<span className="min-w-0 flex-1">
											<span className="block truncate font-medium">{item.name}</span>
											<span className="block text-xs text-muted-foreground">
												{t(`manageCodes.types.${item.type}`)} · {item.identifier}
												{item.label_code && <> · <span className="font-mono">{formatLabelCode(item.label_code, grouping)}</span></>}
											</span>
										</span>
									</label>
								))}
							</div>
						)}
					</section>

					<aside className="min-w-0 h-fit rounded-xl border bg-card p-4">
						<h2 className="font-semibold">{t("manageCodes.options")}</h2>
						<div className="mt-4 grid min-w-0 gap-4">
							<label className="grid gap-1.5 text-sm font-medium">
								{t("manageCodes.output")}
								<select className="h-9 w-full min-w-0 rounded-lg border bg-background px-2" value={output} onChange={(event) => { closeWarning(); setOutput(event.target.value as Output) }}>
									<option value="sheet">{t("manageCodes.outputs.sheet")}</option>
									{/* Labels need the tapes from the server; without them only the PDF is offered. */}
									{labelOptions && <option value="tape">{t("manageCodes.outputs.tape")}</option>}
								</select>
							</label>
							<label className="grid gap-1.5 text-sm font-medium">
								{t("manageCodes.content")}
								<select className="h-9 w-full min-w-0 rounded-lg border bg-background px-2" value={options.content} onChange={(event) => changeOptions({ ...options, content: event.target.value as CodePdfOptions["content"] })}>
									{contents.map((content) => <option key={content} value={content}>{t(`manageCodes.contents.${content}`)}</option>)}
								</select>
							</label>
							{options.content === "label_code" ? (
								<p className="text-xs text-muted-foreground">
									{t("manageCodes.labelCodeHint", { grouping: groupingPattern(grouping) })}
								</p>
							) : (
								<p className="text-xs text-muted-foreground">{t("manageCodes.identifierHint")}</p>
							)}
							{output === "tape" ? (
								<>
									{labelOptions && labelMedia && (
										<label className="grid gap-1.5 text-sm font-medium">
											{t("manageCodes.labelMedia")}
											<select className="h-9 w-full min-w-0 rounded-lg border bg-background px-2" value={labelMedia.id} onChange={(event) => setLabelMediaId(event.target.value)}>
												{labelOptions.media.map((media) => (
													<option key={media.id} value={media.id}>{t("manageCodes.labelMediaName", { width: media.width_mm, dpi: media.dpi })}</option>
												))}
											</select>
										</label>
									)}
									<fieldset className="grid min-w-0 gap-2">
										<legend className="mb-1.5 text-sm font-medium">{t("manageCodes.labelLayout")}</legend>
										{(labelMedia?.layouts ?? []).map((layout) => (
											<label key={layout} className={`grid cursor-pointer gap-2 rounded-lg border p-3 transition-colors hover:bg-muted/50 ${activeLayout === layout ? "border-primary ring-1 ring-primary" : ""}`}>
												<span className="flex items-start gap-2">
													<input type="radio" name="label-layout" className="mt-1" checked={activeLayout === layout} onChange={() => setLabelLayout(layout)} />
													<span className="min-w-0">
														<span className="block text-sm font-medium">{t(`manageCodes.labelLayouts.${layout}.name`)}</span>
														<span className="block text-xs text-muted-foreground">{t(`manageCodes.labelLayouts.${layout}.description`)}</span>
														{labelPreviews[layout] && (
															<span className="block text-xs text-muted-foreground">
																{t("manageCodes.labelDetails", { length: labelPreviews[layout].lengthMm, level: labelPreviews[layout].errorCorrection })}
															</span>
														)}
													</span>
												</span>
												{labelPreviews[layout] && (
													// White tape around the printable part, which the printer can't reach.
													<span className="block w-fit max-w-full overflow-x-auto rounded-sm border bg-white px-1 py-[0.35rem]">
														<img
															src={labelPreviews[layout].url}
															alt={t("manageCodes.labelPreview", { identifier: previewItem?.identifier })}
															// As high as the tape is wide, so labels on different tapes compare, but legible on narrow tape.
															style={{ height: `${Math.max(labelMedia ? labelMedia.width_mm * PREVIEW_PX_PER_MM : 80, 40)}px` }}
															className="block w-auto max-w-none [image-rendering:pixelated]"
														/>
													</span>
												)}
											</label>
										))}
										<p className="text-xs text-muted-foreground">
											{previewItem ? t("manageCodes.labelPreview", { identifier: previewItem.identifier }) : t("manageCodes.labelPreviewEmpty")}
											{previewItem && previewUsesSampleCode && <> {t("manageCodes.labelPreviewSampleCode")}</>}
										</p>
									</fieldset>
									{nameField("tape")}
									{qrSettings?.include_url && (
										<p className="rounded-lg border bg-muted/40 p-3 text-xs text-muted-foreground">
											{t("manageCodes.urlHint", { url: qrSettings.base_url })}
										</p>
									)}
									{labelMedia && <p className="text-xs text-muted-foreground">{t("manageCodes.labelHint", { width: labelMedia.width_mm, dpi: labelMedia.dpi })}</p>}
									{options.content === "label_code" && (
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
																onChange={(event) => changeOptions({ ...options, grouping: (event.target.value || undefined) as LabelCodeGrouping | undefined })}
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
											</CollapsibleContent>
										</Collapsible>
									)}
									<div className="grid gap-2 pt-2">
										<Button variant="outline" onClick={() => void downloadLabels()} disabled={isGenerating || selectedIds.size === 0 || !labelMedia}>
											<Download /> {t("manageCodes.downloadLabels")}
										</Button>
									</div>
								</>
							) : (
								<>
									<label className="grid gap-1.5 text-sm font-medium">
										{t("manageCodes.codeType")}
										<select className="h-9 w-full min-w-0 rounded-lg border bg-background px-2" value={options.code_type} onChange={(event) => changeOptions({ ...options, code_type: event.target.value as CodePdfOptions["code_type"] })}>
											{codeTypes.map((type) => <option key={type} value={type}>{t(`manageCodes.codeTypes.${type}`)}</option>)}
										</select>
									</label>
									<label className="grid gap-1.5 text-sm font-medium">
										{t("manageCodes.paperSize")}
										<select className="h-9 w-full min-w-0 rounded-lg border bg-background px-2" value={options.size} onChange={(event) => changeOptions({ ...options, size: event.target.value as CodePdfOptions["size"] })}>
											<option value="a4">A4</option><option value="a5">A5</option><option value="letter">Letter</option>
										</select>
									</label>
									<label className="grid gap-1.5 text-sm font-medium">
										{t("manageCodes.layout")}
										<select className="h-9 w-full min-w-0 rounded-lg border bg-background px-2" value={options.layout} onChange={(event) => changeOptions({ ...options, layout: event.target.value as CodePdfOptions["layout"] })}>
											<option value="vertical">Vertical</option><option value="horizontal">Horizontal</option>
										</select>
									</label>
									{nameField("sheet")}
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
																onChange={(event) => changeOptions({ ...options, grouping: (event.target.value || undefined) as LabelCodeGrouping | undefined })}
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
														<select className="h-9 w-full min-w-0 rounded-lg border bg-background px-2" value={options.error_correction} onChange={(event) => changeOptions({ ...options, error_correction: event.target.value as CodePdfOptions["error_correction"] })}>
															<option value="M">{t("manageCodes.errorCorrections.M")}</option>
															<option value="L">{t("manageCodes.errorCorrections.L")}</option>
														</select>
													</label>
												)}
											</CollapsibleContent>
										</Collapsible>
									)}
									{pendingPrint && (
										<div role="alert" className="grid gap-2 rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm">
											<p className="font-medium">{t("manageCodes.nameWarningTitle")}</p>
											<p className="text-xs">{t("manageCodes.nameWarningBody", { count: pendingPrint.unprintable.length })}</p>
											<ul className="list-disc pl-5 text-xs">
												{pendingPrint.unprintable.slice(0, WARNING_NAMES).map((entry) => (
													<li key={entry.uuid} className="break-words">{t("manageCodes.nameWarningEntry", { name: entry.name, characters: entry.characters })}</li>
												))}
											</ul>
											{pendingPrint.unprintable.length > WARNING_NAMES && (
												<p className="text-xs">{t("manageCodes.nameWarningMore", { count: pendingPrint.unprintable.length - WARNING_NAMES })}</p>
											)}
											<div className="flex gap-2">
												<Button size="sm" onClick={continuePrint} disabled={isGenerating}>{t("manageCodes.nameWarningContinue")}</Button>
												<Button size="sm" variant="outline" onClick={closeWarning}>{t("manageCodes.nameWarningCancel")}</Button>
											</div>
										</div>
									)}
									<div className="grid gap-2 pt-2">
										<Button variant="outline" onClick={() => void openCodes(true)} disabled={isGenerating || selectedIds.size === 0}>
											<Printer /> {t("manageCodes.print")}
										</Button>
									</div>
								</>
							)}
						</div>
					</aside>
				</div>
			)}
			
			{useExternalBarcodeScanner && (
				<ExternalBarcodeScannerModal onClose={() => setUseExternalBarcodeScanner(false)} onSubmit={handleCodeDetected} />
			)}

			{matchChoices && <ScanMatchesModal matches={matchChoices} onClose={() => setMatchChoices(null)} onSelect={openMatch} />}
		</BaseScreen>
	)
}
