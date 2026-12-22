/** Client-generated idempotency/event keys, e.g. `ui-review-3f2a...`. Create ONE per user intent. */
export function newKey(prefix: string): string {
  return `ui-${prefix}-${crypto.randomUUID().replace(/-/g, '')}`
}
