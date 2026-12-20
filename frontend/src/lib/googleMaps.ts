// The map on a quest page is Google's: their terms do not allow Google place
// data next to anyone else's map.
//
// Anyone can read the map key in the page. What protects it is its limits in
// Google Cloud: this site's addresses, and maps only. See HANDOFF.md item 29.

declare global {
  interface Window {
    moodyeatMapsReady?: () => void
    /** Google calls this when it refuses to draw a map. */
    gm_authFailure?: () => void
  }
}

let loading: Promise<google.maps.MapsLibrary> | null = null
let refused = false
const refusalListeners = new Set<() => void>()

function refuse() {
  refused = true
  refusalListeners.forEach((tell) => tell())
}

export function mapScriptUrl(key: string): string {
  const settings = new URLSearchParams({
    key,
    v: 'quarterly',
    loading: 'async',
    callback: 'moodyeatMapsReady',
    // Draws borders the way Indian law asks for.
    region: 'IN',
    // Google checks the page's address against the key. This sends it the
    // site's address only: a quest's link is private.
    auth_referrer_policy: 'origin',
  })
  return `https://maps.googleapis.com/maps/api/js?${settings}`
}

/** Google's map code, fetched the first time it is asked for. */
export function loadGoogleMaps(key: string): Promise<google.maps.MapsLibrary> {
  if (refused) return Promise.reject(new Error('Google refused the map.'))
  loading ??= new Promise<void>((resolve, reject) => {
    window.moodyeatMapsReady = resolve
    window.gm_authFailure = refuse
    const script = document.createElement('script')
    script.async = true
    script.src = mapScriptUrl(key)
    script.onerror = () => {
      script.remove()
      // So the next quest opened tries again.
      loading = null
      reject(new Error('The map script did not load.'))
    }
    document.head.append(script)
  }).then(() => google.maps.importLibrary('maps'))
  return loading
}

/** Calls `tell` if Google refuses to draw a map, which it can do after the
 * script has loaded. Returns a way to stop listening.
 *
 * Past a daily limit, or when a bill is not paid, Google may not refuse but
 * put a "can't load Google Maps correctly" pop-up over the map in `box`,
 * without telling the page. That counts as a refusal here. */
export function onMapsRefused(box: Element, tell: () => void): () => void {
  refusalListeners.add(tell)
  const watcher = new MutationObserver(() => {
    if (box.querySelector('.dismissButton, [role="alertdialog"]')) refuse()
  })
  watcher.observe(box, { childList: true, subtree: true })
  return () => {
    refusalListeners.delete(tell)
    watcher.disconnect()
  }
}

/** Draws numbered pins with a line between them and moves the map to show
 * them all. Returns a way to take them off again. */
export function drawStops(
  { OverlayView, Polyline }: google.maps.MapsLibrary,
  map: google.maps.Map,
  stops: google.maps.LatLngLiteral[],
): () => void {
  const line = new Polyline({
    map,
    path: stops,
    clickable: false,
    // A dashed line is drawn as a row of short strokes on an invisible one.
    strokeOpacity: 0,
    icons: [
      {
        icon: {
          path: 'M 0 0 0 6',
          scale: 1,
          strokeColor: '#38bdf8',
          strokeOpacity: 0.85,
          strokeWeight: 2.5,
        },
        repeat: '11px',
      },
    ],
  })

  const pins = stops.map((stop, i) => {
    const element = document.createElement('div')
    element.className = 'qp-map-marker'
    // The stops are listed in this order under the map.
    element.setAttribute('aria-hidden', 'true')
    element.textContent = String(i + 1)

    const pin = new OverlayView()
    pin.onAdd = () => {
      pin.getPanes()?.markerLayer.append(element)
    }
    pin.draw = () => {
      const spot = pin.getProjection().fromLatLngToDivPixel(stop)
      if (!spot) return
      element.style.left = `${spot.x}px`
      element.style.top = `${spot.y}px`
    }
    pin.onRemove = () => element.remove()
    pin.setMap(map)
    return pin
  })

  if (stops.length === 1) {
    map.setCenter(stops[0])
    map.setZoom(15)
  } else {
    const lats = stops.map((stop) => stop.lat)
    const lngs = stops.map((stop) => stop.lng)
    map.fitBounds(
      {
        north: Math.max(...lats),
        south: Math.min(...lats),
        east: Math.max(...lngs),
        west: Math.min(...lngs),
      },
      24,
    )
  }

  return () => {
    line.setMap(null)
    pins.forEach((pin) => pin.setMap(null))
  }
}
