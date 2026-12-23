import type { Quest } from '../types/quest'
import { OCCASION_LABELS } from './occasions'
import { storeQuestForShare } from '../api'
import { base64UrlToBytes, bytesToBase64Url } from './base64url'
import { durationText } from './catalogue'
import { type GiftWrap, encodeWrap } from './gift'

// Share links are short server-stored URLs (/q/<shortId>): the backend keeps
// the quest in SQLite, counts views, and gives crawlers real OG previews.
// The original mechanism — the full quest deflate-compressed into a #q=
// fragment — remains as the fallback when the store API is unreachable, and
// old fragment links keep decoding forever.

const FRAGMENT_PREFIX = '#q='

async function pipeBytes(
  bytes: Uint8Array,
  transform: CompressionStream | DecompressionStream,
): Promise<Uint8Array> {
  const stream = new Blob([bytes as BlobPart]).stream().pipeThrough(transform)
  return new Uint8Array(await new Response(stream).arrayBuffer())
}

/** Encode a quest as a URL fragment payload. */
export async function encodeQuestForUrl(quest: Quest): Promise<string> {
  const json = new TextEncoder().encode(JSON.stringify(quest))
  if (typeof CompressionStream === 'undefined') {
    return `j${bytesToBase64Url(json)}`
  }
  const packed = await pipeBytes(json, new CompressionStream('deflate-raw'))
  return `d${bytesToBase64Url(packed)}`
}

/** Decode a fragment payload produced by encodeQuestForUrl. Null when invalid. */
export async function decodeQuestFromUrl(payload: string): Promise<Quest | null> {
  try {
    const kind = payload[0]
    const bytes = base64UrlToBytes(payload.slice(1))
    let json: Uint8Array
    if (kind === 'd') {
      if (typeof DecompressionStream === 'undefined') return null
      json = await pipeBytes(bytes, new DecompressionStream('deflate-raw'))
    } else if (kind === 'j') {
      json = bytes
    } else {
      return null
    }
    const quest = JSON.parse(new TextDecoder().decode(json)) as Quest
    if (typeof quest.id !== 'string' || !Array.isArray(quest.stops)) return null
    return quest
  } catch {
    return null
  }
}

/** Read a shared quest out of the current URL, if one is embedded. */
export async function readQuestFromLocationHash(): Promise<Quest | null> {
  const hash = window.location.hash
  if (!hash.startsWith(FRAGMENT_PREFIX)) return null
  return decodeQuestFromUrl(hash.slice(FRAGMENT_PREFIX.length))
}

// Link previews read "Date · 3 stops · 4h" — the same one-word names the
// app uses everywhere else.
const OCCASION_SHARE_LABELS: Record<string, string> = OCCASION_LABELS

function shareDescription(quest: Quest): string {
  const duration = durationText(quest.total_duration_minutes)
  const occasion = OCCASION_SHARE_LABELS[quest.occasion] ?? 'Quest'
  return `${occasion} · ${quest.stops.length} stops · ${duration}`
}

/** Legacy share URL: the full quest in the #q= fragment (client-only), with
 * st/sd query params for link-preview crawlers (fragments never reach the
 * server, so api/quest-og.js reads these to render per-quest og tags). */
export async function makeFragmentShareUrl(quest: Quest): Promise<string> {
  const payload = await encodeQuestForUrl(quest)
  const meta = new URLSearchParams({
    st: quest.title.slice(0, 90),
    sd: shareDescription(quest),
  })
  return `${window.location.origin}/quest/${quest.id}?${meta}${FRAGMENT_PREFIX}${payload}`
}

/** Build a share URL for the quest on the current origin.
 *
 * Prefers a short server-stored link (repeat calls with the same content are
 * deduped server-side, so this is safe to call per share tap). Falls back to
 * the self-contained fragment URL when the API is unreachable — a share must
 * never fail because the backend is down. */
export async function makeQuestShareUrl(quest: Quest): Promise<string> {
  try {
    const shortId = await storeQuestForShare(quest)
    return `${window.location.origin}/q/${shortId}`
  } catch {
    return makeFragmentShareUrl(quest)
  }
}

/** The link to a plan wrapped as a present. The names and the note go after
 * the "#", which a browser never sends to any server: keep them there. The
 * plan itself travels in the link too when the store cannot be reached. */
export async function makeGiftUrl(quest: Quest, wrap: GiftWrap): Promise<string> {
  const origin = window.location.origin
  const tag = `#w=${encodeWrap(wrap)}`
  try {
    return `${origin}/g/${await storeQuestForShare(quest)}${tag}`
  } catch {
    return `${origin}/g/x${tag}&q=${await encodeQuestForUrl(quest)}`
  }
}
