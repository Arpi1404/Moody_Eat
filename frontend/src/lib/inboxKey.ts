// The key in the feedback inbox's private link (/inbox). The same kind of key
// as a creator's, kept the same way (see privateKey.ts) under names of its
// own, which must match the script in index.html for /inbox.

import { createKeyStore } from './privateKey'

declare global {
  interface Window {
    /** Set by index.html when storage is unavailable. */
    __moodyeatInboxKey?: string
  }
}

const store = createKeyStore({
  key: 'moodyeat:inbox_key',
  freshKey: 'moodyeat:inbox_key_new',
  windowName: '__moodyeatInboxKey',
})

export const storedKey = store.storedKey
export const newKey = store.newKey
export const dropNewKey = store.dropNewKey
export const keepKey = store.keepKey
export const forgetKeys = store.forgetKeys
export const captureKeyFromAddress = store.captureKeyFromAddress
