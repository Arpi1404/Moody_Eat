import { useEffect, useRef, useState } from 'react'
import { drawStops, loadGoogleMaps, onMapsRefused } from '../lib/googleMaps'
import type { Stop } from '../types/quest'

const MAPS_KEY: string | undefined = import.meta.env.VITE_GOOGLE_MAPS_KEY

const mapOptions = (): google.maps.MapOptions => ({
  disableDefaultUI: true,
  // A phone has no use for the "Keyboard shortcuts" label, and little room.
  keyboardShortcuts: !matchMedia('(hover: none)').matches,
  // One finger scrolls the page past the map, two move the map.
  gestureHandling: 'cooperative',
  maxZoom: 18,
  // Only the plan's own places stand out, and only they were chosen.
  clickableIcons: false,
  styles: [{ featureType: 'poi.business', stylers: [{ visibility: 'off' }] }],
  backgroundColor: 'transparent',
})

/** The quest's stops on a map, numbered in order. Left out when there is no
 * key or Google does not draw it: each stop has its own directions.
 *
 * Google counts one map view for each `new Map`. Moving it, and changing the
 * stops, are free. */
export function QuestMap({ stops }: { stops: Stop[] }) {
  const box = useRef<HTMLDivElement>(null)
  const [shown, setShown] = useState<{
    maps: google.maps.MapsLibrary
    map: google.maps.Map
  } | null>(null)
  const [failed, setFailed] = useState(!MAPS_KEY)

  useEffect(() => {
    if (!MAPS_KEY || !box.current) return
    let left = false
    const fail = () => setFailed(true)
    const stopListening = onMapsRefused(box.current, fail)
    loadGoogleMaps(MAPS_KEY)
      .then((maps) => {
        if (left || !box.current) return
        setShown({ maps, map: new maps.Map(box.current, mapOptions()) })
      })
      .catch(fail)
    return () => {
      left = true
      stopListening()
    }
  }, [])

  // Text, so that the map moves only when a stop does.
  const points = JSON.stringify(
    stops.map(({ place }) => ({ lat: place.lat, lng: place.lng })),
  )
  useEffect(() => {
    if (shown) return drawStops(shown.maps, shown.map, JSON.parse(points))
  }, [shown, points])

  return failed ? null : <div className="qp-map-wrap" ref={box} />
}
