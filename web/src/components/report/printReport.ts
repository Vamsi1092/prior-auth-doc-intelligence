/**
 * Print the report from a throwaway frame. `allow-modals` + `allow-same-origin` lets the app
 * call print(); there is still no `allow-scripts`, so nothing inside the report can run.
 */
export function printReportHtml(html: string) {
  const frame = document.createElement('iframe')
  frame.setAttribute('sandbox', 'allow-modals allow-same-origin')
  frame.setAttribute('aria-hidden', 'true')
  frame.tabIndex = -1
  frame.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0;'
  frame.srcdoc = html
  frame.onload = () => {
    try {
      frame.contentWindow?.focus()
      frame.contentWindow?.print()
    } finally {
      setTimeout(() => frame.remove(), 1000)
    }
  }
  document.body.appendChild(frame)
}
