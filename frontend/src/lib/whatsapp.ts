// Sending a message to WhatsApp, which then asks who it is for.
//
// The message has a link in it that takes a network call to make, and a
// browser only opens a second window right inside a tap. So an empty window is
// opened first, and sent on once the message is there.
//
// Not inside another app, though. Instagram and others show a link in a small
// browser of their own that often has no second window to give: asking for one
// can blank the very page that asked. There WhatsApp takes the page's place,
// as it does for any WhatsApp link in a profile, and Back returns to it.

/** Whether this browser is one inside another app. `installed`: the site was
 * added to the home screen, which looks the same on an iPhone and is not. */
export function insideAnotherApp(agent: string, installed = false): boolean {
  if (installed) return false
  if (/Instagram|FBAN|FBAV|FB_IAB|Snapchat|LinkedInApp/.test(agent)) return true
  // Android calls a view inside an app "wv". On an iPhone such a view leaves
  // out the word that every browser there has.
  if (/Android/.test(agent)) return /; wv\)/.test(agent)
  return /iPhone|iPad|iPod/.test(agent) && !/Safari\//.test(agent)
}

export interface WhatsAppTap {
  /** False: WhatsApp is about to take this page's place. Nothing may step
   * through the history after `send` then (closing a panel does), or the
   * browser stays where it is. */
  ownWindow: boolean
  send: (text: string) => void
  /** There is no message after all: takes away the window that waited for it. */
  cancel: () => void
}

/** Call this inside the tap, and `send` once the message is ready. */
export function whatsAppFromTap(): WhatsAppTap {
  const inside = insideAnotherApp(
    navigator.userAgent,
    window.matchMedia('(display-mode: standalone)').matches,
  )
  const popup = inside ? null : window.open('about:blank', '_blank')
  if (popup) popup.opener = null
  return {
    ownWindow: popup !== null,
    send: (text) => {
      const url = `https://wa.me/?text=${encodeURIComponent(text)}`
      if (popup) popup.location.href = url
      else window.location.assign(url)
    },
    cancel: () => popup?.close(),
  }
}
