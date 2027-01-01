import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { useNavigate } from "react-router"
import { ScanBarcode, ScanLine } from "lucide-react"

import Scanner from "@/components/qr-bar-code/Scanner"
import { ScanMatchesModal } from "@/components/inventory/codes"
import ExternalBarcodeScannerModal from "@/components/qr-bar-code/ExternalBarcodeScannerModal"
import { Button } from "@/components/ui/button"
import BaseScreen from "@/layouts/BaseScreen"
import { inventoryApi, type CodeLookupMatch, type CodePdfOptions, type QrCodeSettings } from "@/utils/api/inventory"
import { lookupScannedCode, openInventoryOfEntry } from "@/utils/scan-code"
import { formatLabelCode, groupingPattern } from "@/utils/label-code"
import { CodeSheetPanel, type CodeSheetOptions } from "@/components/inventory/codes"
import { LabelPrinterPanel, type LabelSettings } from "@/components/inventory/codes"
import { useLabelPrinterOptions } from "@/hooks/use-label-printer-options"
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

export default function ManageCodesPage() {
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
	const [options, setOptions] = useState<CodeSheetOptions>({
		code_type: "qr",
		size: "a4",
		layout: "vertical",
		error_correction: "M",
		// Per print job, never stored: label codes stay valid when the identifier changes.
		content: "label_code",
		// Sheets print the name unless it is unticked, like the server's default. Labels for tape only print it when ticked.
		name: true,
	})

	const latestReload = useRef(0)

	const [output, setOutput] = useState<Output>("sheet")
	const labelOptions = useLabelPrinterOptions()
	const [labelSettings, setLabelSettings] = useState<LabelSettings>({ mediaId: "", layout: "large", printName: false })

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

	// The entry the tape preview shows: the first selected one.
	const firstSelectedId = selectedIds.values().next().value
	const previewItem = items.find((item) => item.uuid === firstSelectedId)

	function toggleSelected(uuid: string) {
		setSelectedIds((current) => {
			const next = new Set(current)
			if (next.has(uuid)) next.delete(uuid)
			else next.add(uuid)
			return next
		})
	}

	function toggleAll() {
		setSelectedIds((current) => current.size === items.length ? new Set() : new Set(items.map((item) => item.uuid)))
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
								<select className="h-9 w-full min-w-0 rounded-lg border bg-background px-2" value={output} onChange={(event) => setOutput(event.target.value as Output)}>
									<option value="sheet">{t("manageCodes.outputs.sheet")}</option>
									{/* Labels need the tapes from the server; without them only the PDF is offered. */}
									{labelOptions && <option value="tape">{t("manageCodes.outputs.tape")}</option>}
								</select>
							</label>
							<label className="grid gap-1.5 text-sm font-medium">
								{t("manageCodes.content")}
								<select className="h-9 w-full min-w-0 rounded-lg border bg-background px-2" value={options.content} onChange={(event) => setOptions({ ...options, content: event.target.value as CodePdfOptions["content"] })}>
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
							{output === "tape" && labelOptions ? (
								<LabelPrinterPanel
									settings={labelSettings}
									onSettingsChange={setLabelSettings}
									labelOptions={labelOptions}
									selectedIds={selectedIds}
									inventoryUuid={selectedInventory}
									previewItem={previewItem}
									content={options.content}
									grouping={grouping}
									selectedGrouping={options.grouping}
									defaultGrouping={defaultGrouping}
									onGroupingChange={(value: CodeSheetOptions["grouping"]) => setOptions({ ...options, grouping: value })}
									qrSettings={qrSettings}
									isGenerating={isGenerating}
									onGeneratingChange={setIsGenerating}
									onError={setError}
									onCodesCreated={() => void reloadItems()}
								/>
							) : (
								<CodeSheetPanel
									selectedIds={selectedIds}
									options={options}
									onOptionsChange={setOptions}
									defaultGrouping={defaultGrouping}
									qrSettings={qrSettings}
									isGenerating={isGenerating}
									onGeneratingChange={setIsGenerating}
									onError={setError}
									onCodesCreated={() => void reloadItems()}
								/>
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
