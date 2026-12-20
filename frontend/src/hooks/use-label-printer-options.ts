import { useEffect, useState } from "react"

import { inventoryApi, type LabelOptions } from "@/utils/api/inventory"

// The tapes the server renders labels for. Null until they are loaded, and when there are none: the page then offers only the PDF.
export function useLabelPrinterOptions() {
	const [labelOptions, setLabelOptions] = useState<LabelOptions | null>(null)
	useEffect(() => {
		inventoryApi.getLabelPrinterOptions().then(setLabelOptions).catch(() => setLabelOptions(null))
	}, [])
	return labelOptions
}
