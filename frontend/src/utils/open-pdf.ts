// Opens a PDF in a new tab, or downloads it where the browser blocks tabs that open after a request.
export function openPdf(pdf: Blob, filename: string) {
  const url = URL.createObjectURL(pdf)
  if (!window.open(url, "_blank")) {
    const link = document.createElement("a")
    link.href = url
    link.download = filename
    link.click()
  }
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
}
