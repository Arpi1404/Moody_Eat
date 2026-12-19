// Shows /offline.html when a page cannot be reached, and does nothing else.
// It keeps no other file on purpose: Google does not allow its place names,
// ratings or photos to be stored, and an old copy of the site must never hide
// a new one. Change offline.html? Raise the number so phones fetch it again.
//
// To switch this off, ship a version of this file that only unregisters itself
// (HANDOFF.md, item 28). Deleting the file is not enough: a missing address
// answers with the home page, so browsers would keep the copy they have.
const CACHE = 'offline-1'
const OFFLINE_PAGE = '/offline.html'

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.add(new Request(OFFLINE_PAGE, { cache: 'reload' })))
      .then(() => self.skipWaiting()),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) =>
        Promise.all(names.filter((name) => name !== CACHE).map((name) => caches.delete(name))),
      )
      // The page starts loading while this file is still waking up, which can
      // take a quarter of a second on a phone.
      .then(() => self.registration.navigationPreload?.enable())
      .then(() => self.clients.claim()),
  )
})

async function openPage(event) {
  try {
    return (await event.preloadResponse) ?? (await fetch(event.request))
  } catch {
    return (await caches.match(OFFLINE_PAGE)) ?? Response.error()
  }
}

self.addEventListener('fetch', (event) => {
  if (event.request.mode === 'navigate') event.respondWith(openPage(event))
})
