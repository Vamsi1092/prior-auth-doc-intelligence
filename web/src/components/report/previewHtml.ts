/** Reading comfort for the on-screen preview only (the stored bytes are never changed). */
// border-box keeps the padding inside the report's own max-width, and long unbroken values
// (UUIDs, SHA-256 hashes) wrap instead of pushing tables past the frame edge.
const PREVIEW_CSS =
  '<style>html{background:#fff}body{padding:0 2rem 2rem;box-sizing:border-box}' +
  'td,th,code,p,li{overflow-wrap:anywhere}</style>'

/** Adds side padding for the preview; falls back to a prefix when there is no `</head>`. */
export function withPreviewPadding(html: string): string {
  return html.includes('</head>')
    ? html.replace('</head>', `${PREVIEW_CSS}</head>`)
    : PREVIEW_CSS + html
}
