/**
 * Shorten a chunk/document UUID for display. The prototype used short opaque
 * ids; the live backend returns full UUIDs, so we show the leading segment
 * (still unique enough to eyeball) to keep the rail compact.
 */
export function shortId(id: string): string {
  const head = id.split('-')[0]
  return head ?? id
}
