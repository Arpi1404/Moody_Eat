// A creator's manage key. There are no accounts: whoever holds the key can
// change the page. How a key is kept, and why, is in privateKey.ts; the names
// here must match the script in index.html for /manage.

import { createKeyStore } from './privateKey'

declare global {
  interface Window {
    /** Set by index.html when storage is unavailable. */
    __moodyeatNewKey?: string
  }
}

const store = createKeyStore({
  key: 'moodyeat:creator_key',
  freshKey: 'moodyeat:creator_key_new',
  windowName: '__moodyeatNewKey',
})

export const storedKey = store.storedKey
export const newKey = store.newKey
export const dropNewKey = store.dropNewKey
export const keepKey = store.keepKey
export const forgetKeys = store.forgetKeys
export const captureKeyFromAddress = store.captureKeyFromAddress
