// A private key that lives in the address of a private link, for the pages
// that have no accounts: whoever holds the key can use the page, so it is
// treated like a password. It never goes to analytics, and the only place it
// is sent is our API, as a request header.
//
// It arrives after the "#" of the link, which browsers do not send to any
// server. The inline script in index.html moves it into storage and off the
// address bar before any other script (analytics included) can see it.
// captureKeyFromAddress is the same step for a link pasted into a tab that is
// already open, which loads no new page. Change one, change both.
//
// creatorKey.ts and inboxKey.ts each make one store of their own, with names
// that must match the script in index.html.

export interface KeyStoreNames {
  /** Where the key this browser has used successfully is kept. */
  key: string
  /** Where a key just taken from a link is kept, not yet accepted by the
   * server. Kept apart so that opening an old, replaced link cannot overwrite
   * one that works. */
  freshKey: string
  /** The window property index.html uses when storage is unavailable. */
  windowName: string
}

export interface KeyStore {
  /** The key this browser has used successfully, if any. */
  storedKey(): string | null
  newKey(): string | null
  dropNewKey(): void
  /** The server accepted this key: remember it. */
  keepKey(key: string): void
  forgetKeys(): void
  /** Take a key out of the address bar. True when there was one. */
  captureKeyFromAddress(): boolean
}

type WithKeys = Record<string, string | undefined>

export function createKeyStore(names: KeyStoreNames): KeyStore {
  const held = (): WithKeys => window as unknown as WithKeys

  const read = (name: string): string | null => {
    try {
      return localStorage.getItem(name)
    } catch {
      return null
    }
  }

  const remove = (name: string): void => {
    try {
      localStorage.removeItem(name)
    } catch {
      // Nothing was stored.
    }
  }

  const dropNewKey = (): void => {
    remove(names.freshKey)
    delete held()[names.windowName]
  }

  return {
    storedKey: () => read(names.key),

    newKey: () => read(names.freshKey) ?? held()[names.windowName] ?? null,

    dropNewKey,

    keepKey(key) {
      try {
        localStorage.setItem(names.key, key)
      } catch {
        // Private mode: it works until the tab is closed.
        held()[names.windowName] = key
        return
      }
      dropNewKey()
    },

    forgetKeys() {
      remove(names.key)
      dropNewKey()
    },

    captureKeyFromAddress() {
      const match = /^#k=([^&]+)/.exec(window.location.hash)
      if (!match) return false
      const key = match[1]
      try {
        localStorage.setItem(names.freshKey, key)
      } catch {
        held()[names.windowName] = key
      }
      window.history.replaceState(window.history.state, '', window.location.pathname)
      return true
    },
  }
}
