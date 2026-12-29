import { useEffect, useMemo, useState } from "react"
import { Link } from "react-router"
import { ChevronDown, Download } from "lucide-react"
import { useTranslation } from "react-i18next"

import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import Slot from "@/slots/Slot"
import { inventoryApi, type CodePdfOptions, type LabelCodeGrouping, type LabelLayout, type LabelOptions, type QrCodeSettings } from "@/utils/api/inventory"
import { codeErrorMessage } from "@/utils/code-errors"
import { LABEL_CODE_GROUPINGS, groupingPattern } from "@/utils/label-code"

// Preview scale: 36 mm tape comes out 80 px high.
const PREVIEW_PX_PER_MM = 2.2

type LabelPreview = { url: string; errorCorrection: string; lengthMm: number }

type PreviewItem = { uuid: string; identifier: string; name: string; label_code?: string | null }

// Kept by the page, so they survive switching to the sheet options or opening the scanner.
export type LabelSettings = {
	mediaId: string
	layout: LabelLayout
	printName: boolean
}

type Props = {
	settings: LabelSettings
	onSettingsChange: (settings: LabelSettings) => void
	labelOptions: LabelOptions
	selectedIds: Set<string>
	inventoryUuid: string | null
	// The first selected entry, whose real label the preview shows.
	previewItem: PreviewItem | undefined
	content: CodePdfOptions["content"]
	// The grouping in effect, and the one picked for this print job (undefined: the default of the inventory).
	grouping: LabelCodeGrouping
	selectedGrouping: LabelCodeGrouping | undefined
	defaultGrouping: LabelCodeGrouping
	onGroupingChange: (value: LabelCodeGrouping | undefined) => void
	qrSettings: QrCodeSettings | null
	isGenerating: boolean
	onGeneratingChange: (value: boolean) => void
	onError: (message: string) => void
	// Called after a download that may have created label codes, so the list shows them.
	onCodesCreated: () => void
}

// The options and the download of labels for dedicated label printers (P-touch tape and similar).
export default function LabelPrinterPanel({ settings, onSettingsChange, labelOptions, selectedIds, inventoryUuid, previewItem, content, grouping, selectedGrouping, defaultGrouping, onGroupingChange, qrSettings, isGenerating, onGeneratingChange, onError, onCodesCreated }: Props) {
	const { t } = useTranslation()
	const { mediaId: labelMediaId, layout: labelLayout, printName } = settings
	const [labelPreview, setLabelPreview] = useState<{ key: string; labels: Partial<Record<LabelLayout, LabelPreview>> } | null>(null)

	const labelMedia = labelOptions?.media.find((media) => media.id === (labelMediaId || labelOptions.default_media)) ?? labelOptions?.media[0]
	// A layout picked for another tape falls back to the first one that fits this tape.
	const activeLayout = labelMedia && !labelMedia.layouts.includes(labelLayout) ? labelMedia.layouts[0] : labelLayout

	// The preview shows the real label of the first selected entry in each layout of the tape.
	const previewUuid = previewItem?.uuid
	// Content and grouping change the printed code; a label code created by a download replaces the sample code.
	const previewContent = content
	const previewLabelCode = previewItem?.label_code ?? ""
	// Part of the key, so a reload that brings a changed identifier also renders the label again.
	const previewIdentifier = previewItem?.identifier ?? ""
	// The printed name too, so a renamed entry gets a new preview after the list reloads.
	const previewName = printName ? previewItem?.name ?? "" : ""
	const previewKey = previewUuid && labelMedia ? `${previewUuid}|${labelMedia.id}|${printName}|${previewName}|${previewContent}|${grouping}|${previewLabelCode}|${previewIdentifier}` : ""
	const previewUsesSampleCode = previewContent === "label_code" && !previewLabelCode
	const labelPreviews = labelPreview && labelPreview.key === previewKey ? labelPreview.labels : {}
	useEffect(() => {
		if (!previewUuid || !labelMedia) return
		let cancelled = false
		let shown: Partial<Record<LabelLayout, LabelPreview>> | null = null
		const media = labelMedia
		void Promise.all(media.layouts.map(async (layout) => {
			const { image, errorCorrection } = await inventoryApi.generateLabelPrinterPreview({ uuid: previewUuid, media: media.id, layout, name: printName, content: previewContent, grouping: selectedGrouping, preview: true })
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
	}, [previewKey, previewUuid, labelMedia, printName, previewContent, selectedGrouping])

	// What modules that print get from the print-actions slot: the same as the download sends.
	const entryUuids = useMemo(() => [...selectedIds], [selectedIds])
	const mediaId = labelMedia?.id
	const printOptions = useMemo(
		() => (mediaId ? { media: mediaId, layout: activeLayout, name: printName, content, grouping: selectedGrouping } : null),
		[mediaId, activeLayout, printName, content, selectedGrouping],
	)

	async function downloadLabels() {
		if (selectedIds.size === 0) {
			onError(t("manageCodes.errors.selectItem"))
			return
		}
		if (labelOptions && selectedIds.size > labelOptions.max_labels) {
			onError(t("manageCodes.errors.tooManyLabels", { max: labelOptions.max_labels, count: selectedIds.size }))
			return
		}

		onError("")
		onGeneratingChange(true)
		try {
			if (!labelMedia) return
			const file = await inventoryApi.generateLabelPrinterLabels({ uuids: [...selectedIds], media: labelMedia.id, layout: activeLayout, name: printName, content, grouping: selectedGrouping })
			const url = URL.createObjectURL(file)
			const link = document.createElement("a")
			link.href = url
			link.download = file.type === "application/zip" ? "openinvento-labels.zip" : `${previewItem?.identifier ?? "openinvento"}-label.png`
			link.click()
			window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
		} catch (reason) {
			onError(codeErrorMessage(t, reason, t("manageCodes.errors.label")))
		} finally {
			// Codes created for the download show up in the list and replace the preview's sample code.
			// Reloaded after a failure too, in case codes were stored before it.
			if (content === "label_code") onCodesCreated()
			onGeneratingChange(false)
		}
	}

	return (
		<>
			{labelOptions && labelMedia && (
				<label className="grid gap-1.5 text-sm font-medium">
					{t("manageCodes.labelMedia")}
					<select className="h-9 w-full min-w-0 rounded-lg border bg-background px-2" value={labelMedia.id} onChange={(event) => onSettingsChange({ ...settings, mediaId: event.target.value })}>
						{labelOptions.media.map((media) => (
							<option key={media.id} value={media.id}>
								{media.name ?? t("manageCodes.labelMediaName", { width: media.width_mm, dpi: media.dpi })}
							</option>
						))}
					</select>
				</label>
			)}
			<fieldset className="grid min-w-0 gap-2">
				<legend className="mb-1.5 text-sm font-medium">{t("manageCodes.labelLayout")}</legend>
				{(labelMedia?.layouts ?? []).map((layout) => (
					<label key={layout} className={`grid cursor-pointer gap-2 rounded-lg border p-3 transition-colors hover:bg-muted/50 ${activeLayout === layout ? "border-primary ring-1 ring-primary" : ""}`}>
						<span className="flex items-start gap-2">
							<input type="radio" name="label-layout" className="mt-1" checked={activeLayout === layout} onChange={() => onSettingsChange({ ...settings, layout })} />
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
			<label className="flex items-start gap-2 text-sm">
				<input type="checkbox" className="mt-1" checked={printName} onChange={(event) => onSettingsChange({ ...settings, printName: event.target.checked })} />
				<span className="min-w-0">
					<span className="block font-medium">{t("manageCodes.printName")}</span>
					<span className="block text-xs text-muted-foreground">{t("manageCodes.printNameHint")}</span>
				</span>
			</label>
			{qrSettings?.include_url && (
				<p className="rounded-lg border bg-muted/40 p-3 text-xs text-muted-foreground">
					{t("manageCodes.urlHint", { url: qrSettings.base_url })}
				</p>
			)}
			{labelMedia && <p className="text-xs text-muted-foreground">{t("manageCodes.labelHint", { width: labelMedia.width_mm, dpi: labelMedia.dpi })}</p>}
			{content === "label_code" && (
				<Collapsible className="grid gap-3">
					<CollapsibleTrigger className="group flex items-center gap-1 text-sm font-medium text-muted-foreground hover:text-foreground">
						<ChevronDown className="size-4 transition-transform group-data-[panel-open]:rotate-180" />
						{t("manageCodes.advanced")}
					</CollapsibleTrigger>
					<CollapsibleContent className="grid gap-4">
						{content === "label_code" && (
							<div className="grid gap-1.5">
								<label className="grid gap-1.5 text-sm font-medium">
									{t("manageCodes.grouping")}
									<select
										className="h-9 w-full min-w-0 rounded-lg border bg-background px-2 font-mono"
										value={selectedGrouping ?? ""}
										onChange={(event) => onGroupingChange((event.target.value || undefined) as LabelCodeGrouping | undefined)}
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
				{inventoryUuid && printOptions && (
					<Slot
						name="print-actions"
						className="gap-2"
						entryUuids={entryUuids}
						inventoryUuid={inventoryUuid}
						options={printOptions}
						onMediaChange={(media) => onSettingsChange({ ...settings, mediaId: media })}
						onPrinted={onCodesCreated}
					/>
				)}
				<Button variant="outline" onClick={() => void downloadLabels()} disabled={isGenerating || selectedIds.size === 0 || !labelMedia}>
					<Download /> {t("manageCodes.downloadLabels")}
				</Button>
			</div>
					
		</>
	)
}
