import {
  type FormEvent,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from 'react'
import {
  Link,
  useLocation,
  useNavigate,
  useNavigationType,
  useSearchParams,
} from 'react-router-dom'
import { fetchCuratedQuests, generateQuest } from '../api'
import type { Quest } from '../types/quest'
import { CardDetails, OtherCards, PickedCard } from '../components/CardQuestion'
import { QuestCardButton } from '../components/CatalogueQuest'
import { LocationInput } from '../components/LocationInput'
import { PlanWait } from '../components/PlanWait'
import {
  BudgetField,
  OccasionField,
  StopsField,
  WhenField,
} from '../components/PlanFields'
import { GiftBand } from '../components/gift/GiftStrip'
import { QuestDeck } from '../components/QuestDeck'
import { SheetClose, SheetHandle } from '../components/SheetControls'
import { NewYearsEveBand } from '../components/NewYearsEve'
import { EmptyState, ErrorState, LoadingState } from '../components/states'
import { TourSheet, WelcomeNudge } from '../components/WelcomeTour'
import { useBackCloses } from '../hooks/useBackCloses'
import { track } from '../lib/analytics'
import { MAX_STOPS, type Start, maxStopsFor } from '../lib/startTime'
import { closedTodayLast, indiaWeekday } from '../lib/closedDays'
import { homeStrip } from '../lib/gift'
import { showsNewYearsEveBand } from '../lib/newYearsEve'
import { CONTACT_EMAIL, CONTACT_HANDLE, CONTACT_MAILTO, CONTACT_URL } from '../lib/contact'
import { OCCASIONS, type OccasionKey } from '../lib/occasions'
import {
  type Budget,
  DEFAULT_STOPS,
  resolvePlan,
  shortfallMessage,
  startOnShow,
} from '../lib/planOptions'
import type { PlanInTheMaking } from '../lib/planWait'
import {
  type CardInfo,
  CardNotPlayableError,
  type CardProblem,
  type Company,
  cardStart,
  startOffCard,
} from '../lib/questCards'
import {
  CURATED_CITIES,
  DEFAULT_CITY,
  type CityKey,
  type Coords,
  cityName,
  cityToShowFirst,
  isElsewhere,
  nearestCity,
  parseCityKey,
  rememberPosition,
  roughPosition,
  saveCity,
  savedCity,
} from '../lib/cities'
import {
  cacheCityQuests,
  cachedCityQuests,
  saveHomeView,
  takeHomeView,
} from '../lib/homeReturn'
import { hasQuestHistory, markTourSeen, tourSeen } from '../lib/onboarding'
import { onPanelStep } from '../lib/panelHistory'
import { PLAN_LINK_PARAMS, readPlanLink } from '../lib/planLink'
import { getRecentPlaceIds, recordQuestPlaces } from '../lib/questHistory'
import { shippedQuests } from '../lib/shippedQuests'
import { isTopPhotoDone, onTopPhotoDone } from '../lib/topPhoto'
import { onTouchScreen } from '../lib/touch'
import '../App.css'

// ── Static data ───────────────────────────────────────────────────────────────

const OCCASION_TINTS: Record<OccasionKey, string> = {
  date: 'rgba(199, 82, 42, 0.10)',
  friends: 'rgba(232, 176, 75, 0.16)',
  solo: 'rgba(92, 113, 72, 0.14)',
  family: 'rgba(199, 82, 42, 0.09)',
}

// ── Geolocation helpers ───────────────────────────────────────────────────────

type ReverseGeocode = {
  /** Neighbourhood-level name for the location field, e.g. "Gachibowli, Hyderabad". */
  label: string | null
}

// Shown in the location field when the area name couldn't be looked up; the
// coordinates still anchor the search.
const GEO_FALLBACK_LABEL = 'Current location'

async function reverseGeocode(lat: number, lng: number): Promise<ReverseGeocode> {
  // Uses OpenStreetMap Nominatim — no API key required for light/personal use.
  const res = await fetch(
    `https://nominatim.openstreetmap.org/reverse?lat=${lat}&lon=${lng}&format=json`,
    { headers: { 'Accept-Language': 'en' } },
  )
  if (!res.ok) throw new Error('Geocode failed')
  const data = await res.json()
  const a = data.address ?? {}
  const city: string | null =
    a.city ?? a.town ?? a.suburb ?? a.village ?? a.county ?? null
  const area: string | null =
    a.suburb ?? a.neighbourhood ?? a.town ?? a.village ?? null
  const label = area && city && area !== city ? `${area}, ${city}` : (area ?? city)
  return { label }
}

function wait(ms: number): Promise<void> {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms)
  })
}

// ── Component ─────────────────────────────────────────────────────────────────

export function HomePage() {
  const navigate = useNavigate()
  const navigationType = useNavigationType()
  const routeLocation = useLocation()
  const [searchParams, setSearchParams] = useSearchParams()
  // Where the visitor left this page for a quest, when they are coming back
  // by the browser's Back or the quest page's own Back. Taken once, here, so
  // a view saved earlier can never surface on an unrelated visit.
  const [returnView] = useState(() => {
    const view = takeHomeView()
    const back =
      navigationType === 'POP' ||
      (routeLocation.state as { restoreView?: boolean } | null)?.restoreView === true
    return back ? view : null
  })
  const pendingRestore = useRef(returnView)
  const restoreFrame = useRef(0)

  const [activeOccasion, setActiveOccasion] = useState<OccasionKey | null>(null)
  // The card being asked about, when a card opened the planner. The occasion
  // is then who is playing.
  const [card, setCard] = useState<CardInfo | null>(null)
  const [company, setCompany] = useState<Company>('date')
  const [cardDetails, setCardDetails] = useState(false)
  const [cardProblem, setCardProblem] = useState<CardProblem | null>(null)
  // Opened from this page, the planner is a step in the history and Back
  // closes it. Opened along with the page (a link to it, or ✦ on another
  // page), Back already leads to where they were.
  const [plannerIsStep, setPlannerIsStep] = useState(false)
  const [location, setLocation] = useState('')
  // Set while the location field holds a place with known coordinates — the
  // device's position (📍 button) or a picked suggestion. The quest is
  // searched around these coordinates and the field's text is only a
  // readable label. Typing in the field clears it.
  const [geoCoords, setGeoCoords] = useState<{
    lat: number
    lng: number
    source: 'device' | 'picked'
  } | null>(null)
  const [geoLoading, setGeoLoading] = useState(false)
  const [geoError, setGeoError] = useState<string | null>(null)
  const [budget, setBudget] = useState<Budget>('mid')
  const [stopCount, setStopCount] = useState(DEFAULT_STOPS)
  // null = the occasion's usual start, today (or tomorrow once it is past).
  const [startChoice, setStartChoice] = useState<Start | null>(null)
  // The card it was chosen on, if on one.
  const [startChosenOn, setStartChosenOn] = useState<CardInfo['key'] | null>(null)
  // The start and the stops came with a link, for the plan it opened only.
  const filledByLink = useRef(false)
  // First visit: 'nudge' is the small "New here?" card, 'open' the one-card
  // "How it works" sheet it leads to.
  const [tour, setTour] = useState<'hidden' | 'nudge' | 'open'>('hidden')
  // The plan being built, while its answer is on the way. The planner shows
  // the wait instead of the form.
  const [building, setBuilding] = useState<PlanInTheMaking | null>(null)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [curatedQuests, setCuratedQuests] = useState<Quest[]>([])
  // null until we know which city to show (a moment, on a first visit).
  const [curatedCity, setCuratedCity] = useState<CityKey | null>(null)
  const [curatedLoading, setCuratedLoading] = useState(true)
  const [curatedError, setCuratedError] = useState<string | null>(null)
  const picturesMayLoad = useSyncExternalStore(onTopPhotoDone, isTopPhotoDone)
  // /?city=bangalore opens on that city. Read once, at mount: the param is
  // cleared from the address bar straight after.
  const [linkedCity] = useState(() =>
    parseCityKey(new URLSearchParams(window.location.search).get('city')),
  )
  // A city the visitor chose, now or on an earlier visit, or a link chose.
  const [chosenCity, setChosenCity] = useState(() => linkedCity ?? savedCity())
  // Roughly where they are: null when it cannot be told, undefined until we
  // have looked.
  const [place, setPlace] = useState<Coords | null>()
  // Not in one of the curated cities. The page then says whose quests these
  // are and offers one near them.
  const awayFromCities = place !== undefined && isElsewhere(place, chosenCity)

  const sheetRef = useRef<HTMLDivElement>(null)
  const locationInputRef = useRef<HTMLInputElement>(null)
  // The planner as it stood when the form and the wait last changed places.
  const sheetBefore = useRef({ height: 0, formScroll: 0 })
  // Goes up when the planner closes or the page is left: a quest that is
  // ready after that does not open by itself.
  const buildRun = useRef(0)
  const curatedScrollRef = useRef<HTMLDivElement>(null)
  const deckRef = useRef<HTMLDivElement>(null)
  const curatedRequest = useRef(0)
  // The plan at the top suits the time they arrived, so it does not change
  // under them while the page is open.
  const [arrivedAt, setArrivedAt] = useState(() => new Date())
  // Coming back to a page left open for a while is arriving again: it must not
  // offer a plan for a "tonight" that has gone by.
  useEffect(() => {
    const onShown = () => {
      if (document.hidden) return
      setArrivedAt((was) => (Date.now() - was.getTime() > 30 * 60_000 ? new Date() : was))
    }
    document.addEventListener('visibilitychange', onShown)
    return () => document.removeEventListener('visibilitychange', onShown)
  }, [])

  const scrollCurated = useCallback((direction: 'prev' | 'next') => {
    const el = curatedScrollRef.current
    if (!el) return
    const card = el.querySelector<HTMLElement>('.curated-quest-card')
    const step = (card?.offsetWidth ?? 296) + 16 // card + gap
    el.scrollBy({
      left: direction === 'next' ? step : -step,
      behavior: 'smooth',
    })
  }, [])

  /** Show one city's hand-made quests. Cities already fetched switch
   * instantly; for the others the list that came with the site stands in until
   * the server answers. A slower earlier request never overwrites a newer one. */
  const showCity = useCallback(async (city: CityKey) => {
    const request = ++curatedRequest.current
    setCuratedCity(city)
    setCuratedError(null)

    const cached = cachedCityQuests(city)
    if (cached) {
      setCuratedQuests(cached)
      setCuratedLoading(false)
      return
    }

    setCuratedLoading(true)
    let answered = false
    const standIn = shippedQuests(city).then((quests) => {
      if (!answered && quests.length > 0 && request === curatedRequest.current) {
        setCuratedQuests(quests)
        setCuratedLoading(false)
      }
      return quests.length > 0
    })
    try {
      const quests = await fetchCuratedQuests(city)
      answered = true
      cacheCityQuests(city, quests)
      if (request === curatedRequest.current) setCuratedQuests(quests)
    } catch (err) {
      const standsIn = await standIn
      if (!standsIn && request === curatedRequest.current) {
        setCuratedQuests([])
        setCuratedError(
          err instanceof Error ? err.message : 'Could not load curated quests.',
        )
      }
    } finally {
      if (request === curatedRequest.current) setCuratedLoading(false)
    }
  }, [])

  // Which city first? A ?city= link, then the visitor's own earlier pick,
  // then wherever they roughly are — worked out without a location prompt.
  useEffect(() => {
    let cancelled = false
    const returnCity = parseCityKey(returnView?.city ?? null)
    const preset = returnCity ?? linkedCity ?? savedCity()
    if (preset) {
      // Coming back is not the city being shown to the visitor afresh.
      if (!returnCity) {
        track('curated_city_shown', { city: preset, source: linkedCity ? 'link' : 'saved' })
      }
      void showCity(preset)
    }
    void roughPosition().then((pos) => {
      if (cancelled) return
      const near = pos ? nearestCity(pos) : null
      setPlace(pos)
      if (preset) return
      const closest = pos ? cityToShowFirst(pos) : null
      const city = closest ?? DEFAULT_CITY
      track('curated_city_shown', {
        city,
        source: near ? pos!.source : closest ? 'region' : 'default',
      })
      void showCity(city)
    })
    return () => {
      cancelled = true
    }
  }, [showCity, linkedCity, returnView])

  // Coming back from a quest: draw the saved city's row before the first
  // paint when its list is still kept, so there is no loading state to land
  // in. Not saveCity: this is not the visitor choosing a city.
  useLayoutEffect(() => {
    const city = parseCityKey(returnView?.city ?? null)
    if (city && cachedCityQuests(city)) void showCity(city)
  }, [returnView, showCity])

  // Once the row has rendered, put the page and the row back where they were.
  // Done twice, the second time a frame later, so it wins over the browser's
  // own attempt at restoring the scroll.
  useLayoutEffect(() => {
    const view = pendingRestore.current
    if (!view || curatedLoading) return
    pendingRestore.current = null
    // The sections fade in as they scroll into view; here they must already
    // be there, or the visitor lands on one that is still fading in.
    document
      .querySelectorAll<HTMLElement>('[data-fade]')
      .forEach((el) => el.classList.add('fade-up--visible'))
    const apply = () => {
      window.scrollTo({ top: view.scrollY, left: 0, behavior: 'instant' })
      const row = curatedScrollRef.current
      if (row) row.scrollTo({ left: view.rowScrollLeft, behavior: 'instant' })
      deckRef.current?.scrollTo({ left: view.deckScrollLeft ?? 0, behavior: 'instant' })
    }
    apply()
    restoreFrame.current = window.requestAnimationFrame(apply)
  }, [curatedLoading, curatedQuests])
  useEffect(
    () => () => {
      if (restoreFrame.current) window.cancelAnimationFrame(restoreFrame.current)
    },
    [],
  )

  const chooseCity = useCallback(
    (city: CityKey) => {
      if (city === curatedCity) return
      saveCity(city)
      setChosenCity(city)
      track('curated_city_changed', { city })
      void showCity(city)
    },
    [curatedCity, showCity],
  )

  const tryGeolocation = useCallback(() => {
    if (!navigator.geolocation) {
      setGeoError('Geolocation not supported')
      return
    }
    setGeoLoading(true)
    setGeoError(null)
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        const { latitude: lat, longitude: lng } = pos.coords
        let label: string | null = null
        try {
          label = (await reverseGeocode(lat, lng)).label
        } catch {
          // The area name is cosmetic — the coordinates still anchor the search.
        }
        setLocation(label ?? GEO_FALLBACK_LABEL)
        setGeoCoords({ lat, lng, source: 'device' })
        setSubmitError(null)
        setCardProblem(null)
        setGeoLoading(false)
        // A real position beats the IP guess the page opened with: follow it,
        // unless they have picked a city themselves.
        rememberPosition({ lat, lng }, 'device')
        const near = nearestCity({ lat, lng })
        setPlace({ lat, lng })
        if (near && !savedCity()) void showCity(near)
      },
      () => {
        setGeoLoading(false)
        setGeoError("We can't see where you are. Type an area or city.")
      },
      { timeout: 8_000 },
    )
  }, [showCity])

  useEffect(() => {
    return () => {
      buildRun.current += 1
    }
  }, [])

  // Auto-open the occasion sheet when arriving with ?plan=<occasion>, and with
  // the day, time and stops the link gives, if any (see lib/planLink.ts).
  useEffect(() => {
    const link = readPlanLink(searchParams, new Date())
    if (link) {
      setCard(null)
      setActiveOccasion(link.occasion)
      if (link.start) {
        setStartChoice(link.start)
        setStartChosenOn(null)
      }
      if (link.stopCount) setStopCount(link.stopCount)
      filledByLink.current = Boolean(link.start || link.stopCount)
      // ✦ on this page replaces the address; anything else came to the page.
      // In a new tab there is nothing before the page for Back to return to.
      setPlannerIsStep(
        navigationType === 'REPLACE' || window.history.length === 1,
      )
      setSubmitError(null)
      const next = new URLSearchParams(searchParams)
      PLAN_LINK_PARAMS.forEach((name) => next.delete(name))
      setSearchParams(next, { replace: true })
    }
  }, [navigationType, searchParams, setSearchParams])

  // First visit: offer the tour a moment after the page has settled. It is
  // only ever an offer — the page stays fully usable around it.
  useEffect(() => {
    if (tourSeen() || hasQuestHistory()) return
    const timer = window.setTimeout(() => {
      setTour((state) => (state === 'hidden' ? 'nudge' : state))
    }, 1500)
    return () => window.clearTimeout(timer)
  }, [])

  // The ?city= param has done its job once the page has opened on it.
  useEffect(() => {
    if (!searchParams.has('city')) return
    const next = new URLSearchParams(searchParams)
    next.delete('city')
    setSearchParams(next, { replace: true })
  }, [searchParams, setSearchParams])

  // "How it works" in the footer links to /?tour=1.
  useEffect(() => {
    if (!searchParams.has('tour')) return
    track('tour_opened', { source: 'link' })
    setTour('open')
    const next = new URLSearchParams(searchParams)
    next.delete('tour')
    setSearchParams(next, { replace: true })
  }, [searchParams, setSearchParams])

  const closeTour = useCallback((completed: boolean) => {
    markTourSeen()
    track('tour_closed', { completed })
    setTour('hidden')
  }, [])
  useBackCloses(tour === 'open', () => closeTour(false))

  // Fade sections in as they enter the viewport
  useEffect(() => {
    if (typeof window === 'undefined' || typeof IntersectionObserver === 'undefined') {
      return
    }
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const els = Array.from(document.querySelectorAll<HTMLElement>('[data-fade]'))
    if (reduced) {
      els.forEach((el) => el.classList.add('fade-up--visible'))
      return
    }
    const obs = new IntersectionObserver(
      (entries) => {
        entries.forEach((e) => {
          if (e.isIntersecting) {
            e.target.classList.add('fade-up--visible')
            obs.unobserve(e.target)
          }
        })
      },
      { threshold: 0.12 },
    )
    els.forEach((el) => obs.observe(el))
    return () => obs.disconnect()
  }, [curatedLoading, curatedError, curatedQuests.length])

  const showPlanner = useCallback((occasion: OccasionKey) => {
    setActiveOccasion(occasion)
    setPlannerIsStep(true)
    setSubmitError(null)
    // No location question here: only the pin in the location box asks.
    // Once the sheet is in, the keyboard starts in the location box. On a
    // phone that would pull the on-screen keyboard up over the form, so
    // there only the sheet takes focus.
    setTimeout(() => {
      // A quick tap may already be in one of its boxes.
      if (sheetRef.current?.contains(document.activeElement)) return
      if (onTouchScreen()) sheetRef.current?.focus({ preventScroll: true })
      else locationInputRef.current?.focus()
    }, 320)
  }, [])

  const openSheet = useCallback(
    (key: OccasionKey, from: 'button' | 'tile' | 'row') => {
      track('home_tile_tapped', { occasion: key, from })
      setCard(null)
      showPlanner(key)
    },
    [showPlanner],
  )

  const openCard = useCallback(
    (picked: CardInfo) => {
      track('quest_card_picked', { card: picked.key, from: 'card' })
      setCard(picked)
      showPlanner(company)
    },
    [showPlanner, company],
  )

  // Another card in place of one that cannot be played there. The area stays.
  const switchCard = (picked: CardInfo) => {
    track('quest_card_picked', { card: picked.key, from: 'switch' })
    setCard(picked)
    setSubmitError(null)
    setCardProblem(null)
    sheetRef.current?.focus({ preventScroll: true })
  }

  const closeSheet = useCallback(() => {
    buildRun.current += 1
    setActiveOccasion(null)
    setCard(null)
    setCardDetails(false)
    setCardProblem(null)
    setBuilding(null)
    setSubmitError(null)
    if (filledByLink.current) {
      filledByLink.current = false
      setStartChoice(null)
      setStopCount(DEFAULT_STOPS)
    }
  }, [])
  useBackCloses(activeOccasion !== null && plannerIsStep, closeSheet)

  // The planner folds down around the wait. If the plan fails, it opens up
  // again with the form where it was.
  const isBuilding = building !== null
  useLayoutEffect(() => {
    const sheet = sheetRef.current
    const { height, formScroll } = sheetBefore.current
    if (!sheet || !height) return
    if (!isBuilding) {
      sheet.scrollTop = formScroll
      sheet.focus({ preventScroll: true })
    }
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    sheet.animate(
      [
        { height: `${height}px`, overflow: 'hidden' },
        { height: `${sheet.offsetHeight}px`, overflow: 'hidden' },
      ],
      { duration: 300, easing: 'cubic-bezier(0.32, 0.72, 0, 1)' },
    )
  }, [isBuilding])

  // Close on Escape; lock body scroll while sheet is open
  useEffect(() => {
    if (!activeOccasion) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') closeSheet()
    }
    document.addEventListener('keydown', onKey)
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = ''
    }
  }, [activeOccasion, closeSheet])

  // The start on show in the sheet: as chosen, or the occasion's usual
  // part of the day, today or (once that is over) tomorrow. Read from the
  // clock at each render, so a time that passes while the sheet is open moves
  // on.
  const now = new Date()
  const start: Start | null = !activeOccasion
    ? null
    : card
      ? cardStart(now, card, startChoice, startChosenOn)
      : startOnShow(
          now,
          activeOccasion,
          startOffCard(now, activeOccasion, startChoice, startChosenOn),
        )
  const stopsMax =
    activeOccasion && start ? maxStopsFor(activeOccasion, start.time) : MAX_STOPS
  const stopsShown = Math.min(stopCount, stopsMax)

  const leaveForQuest = useCallback(() => {
    saveHomeView({
      city: curatedCity ?? DEFAULT_CITY,
      scrollY: window.scrollY,
      rowScrollLeft: curatedScrollRef.current?.scrollLeft ?? 0,
      deckScrollLeft: deckRef.current?.scrollLeft ?? 0,
    })
  }, [curatedCity])

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    if (!activeOccasion || !location.trim() || building) return
    const run = ++buildRun.current
    setSubmitError(null)
    setCardProblem(null)

    // The day and time as chosen, moved on if they passed while the sheet
    // was open. The server checks again at the place's own clock.
    const sentAt = new Date()
    const plan = resolvePlan(sentAt, {
      occasion: activeOccasion,
      budget,
      stopCount,
      start: card
        ? cardStart(sentAt, card, startChoice, startChosenOn)
        : startOffCard(sentAt, activeOccasion, startChoice, startChosenOn),
    })
    const typedLocation = location.trim()
    const request = {
      // A 📍 or picked location is searched around its coordinates, not
      // around the centre of whatever the area is called — "Hyderabad"
      // resolves to a point 14 km from Gachibowli. Rounded to ~100 m: ample
      // for a 3 km search without sending an exact device position.
      location: geoCoords
        ? `${geoCoords.lat.toFixed(3)},${geoCoords.lng.toFixed(3)}`
        : typedLocation,
      // Names the quest ("… in Gachibowli") so coordinates never show up in
      // a title or a shared link.
      ...(geoCoords && typedLocation !== GEO_FALLBACK_LABEL
        ? { location_label: typedLocation }
        : {}),
      ...plan.fields,
      // A card says for itself how many stops there are.
      ...(card && { card: card.key, stop_count: undefined }),
      // Avoid repeating places from recent quests (soft exclusion).
      exclude_place_ids: getRecentPlaceIds(),
    }
    sheetBefore.current = {
      height: sheetRef.current?.offsetHeight ?? 0,
      formScroll: sheetRef.current?.scrollTop ?? 0,
    }
    setBuilding({
      occasion: activeOccasion,
      area: typedLocation === GEO_FALLBACK_LABEL ? null : typedLocation,
      dayPart: plan.dayPart,
      time: plan.start.time,
      stops: plan.stops,
      ...(card && { card }),
    })

    try {
      // One that fails at once, as with no signal, would only make the panel
      // blink: the wait is seen before the form comes back.
      const seen = wait(900)
      const [quest] = await Promise.all([
        generateQuest(request).catch(async (error) => {
          await seen
          throw error
        }),
        wait(200),
      ])
      track('quest_generated', {
        occasion: activeOccasion,
        budget,
        day_part: plan.dayPart,
        // How many days ahead and the hour: never a date or anything typed.
        day_offset: plan.start.offset,
        start_hour: Number(plan.start.time.slice(0, 2)),
        ...(card ? { card: card.key } : { stops_requested: plan.stops }),
        stop_count: quest.stops.length,
      })
      if (run !== buildRun.current) return
      // Only flag a shortfall against what the user actually asked for — a
      // 1- or 2-stop quest is a deliberate choice now, not a failure. Nobody
      // asks a card for a number of stops.
      const softMessage = card
        ? undefined
        : shortfallMessage(quest.stops.length, plan.stops, plan.start.time)
      recordQuestPlaces(quest)
      // They found their way to a quest; no need to offer the tour again.
      markTourSeen()
      localStorage.setItem(`quest_${quest.id}`, JSON.stringify(quest))
      leaveForQuest()
      navigate(`/quest/${quest.id}`, {
        state: { quest, softMessage, justCreated: true, request, direct: true },
        replace: onPanelStep(),
      })
    } catch (err) {
      if (run !== buildRun.current) return
      if (card && err instanceof CardNotPlayableError) {
        track('quest_card_not_playable', { card: card.key, code: err.problem })
        setCardProblem(err.problem)
        // Another time may do: the times are there to pick from.
        if (err.problem === 'card_shut_then') setCardDetails(true)
      }
      setSubmitError(
        err instanceof Error ? err.message : 'Something went wrong.',
      )
      sheetBefore.current.height = sheetRef.current?.offsetHeight ?? 0
      setBuilding(null)
    }
  }

  const openCuratedQuest = useCallback(
    (quest: Quest, from: 'row' | 'tour') => {
      track('curated_quest_tapped', {
        quest_id: quest.id,
        city: curatedCity ?? DEFAULT_CITY,
        from,
      })
      sessionStorage.setItem(`quest_${quest.id}`, JSON.stringify(quest))
      leaveForQuest()
      navigate(`/quest/preview/${quest.id}`, {
        state: { quest, direct: true },
        replace: onPanelStep(),
      })
    },
    [navigate, curatedCity, leaveForQuest],
  )

  const activeData = OCCASIONS.find((o) => o.key === activeOccasion) ?? null

  // Quests with a stop shut today stay in the row, at the end of it.
  const today = indiaWeekday()
  const rowQuests = closedTodayLast(curatedQuests, today)

  const browseQuests = useCallback(() => {
    document
      .getElementById('curated-quests')
      ?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [])

  return (
    <>
      <main className="home-page">
        <header className="home-hero">
          <h1 className="home-hero-title">
            Pick a quest.<br />
            <em>We'll find the places.</em>
          </h1>
          {/* The full sentence takes three lines on a phone and pushes the
              button off the first screen, so a phone gets a one-line version.
              Only one of the two is ever displayed. */}
          <p className="home-hero-sub">
            <span className="home-hero-sub-wide">
              Every card is an outing with one rule. Tell us where, and we'll
              find real places to play it, mapped and timed.
            </span>
            <span className="home-hero-sub-phone">
              Real places near you, mapped and timed.
            </span>
          </p>
          <QuestDeck rowRef={deckRef} dealt={!returnView} onPlay={openCard} />
          <div className="home-cta-row">
            <button
              type="button"
              className="home-cta-primary"
              aria-haspopup="dialog"
              onClick={() => openSheet('date', 'button')}
            >
              Build my quest <span aria-hidden>→</span>
            </button>
            <button type="button" className="home-hero-more" onClick={browseQuests}>
              Or see a ready-made quest <span aria-hidden>↓</span>
            </button>
            <span className="home-hero-note">
              Any mood, any budget · free, no sign-up
            </span>
          </div>
          {/* In the page on a phone, where a fixed bar covered the button
              above; CSS floats it in a corner on wide screens. */}
          {tour === 'nudge' && !activeOccasion && (
            <WelcomeNudge
              onOpen={() => {
                track('tour_opened', { source: 'nudge' })
                setTour('open')
              }}
              onDismiss={() => {
                markTourSeen()
                track('tour_nudge_dismissed')
                setTour('hidden')
              }}
            />
          )}
        </header>

        <section data-fade className="fade-up">
          <div className="home-section-header">
            <h2 className="home-section-title">Or tell us the occasion</h2>
          </div>
          <div className="home-grid">
            {OCCASIONS.map((o) => (
              <button
                key={o.key}
                type="button"
                className={`occasion-tile occasion-tile--${o.key}`}
                onClick={() => openSheet(o.key, 'tile')}
                aria-haspopup="dialog"
                aria-label={`${o.label}: ${o.desc}`}
              >
                <span
                  className="occasion-tile-photo"
                  style={{
                    backgroundImage: picturesMayLoad ? `url(${o.photo})` : undefined,
                    backgroundPosition: o.focus,
                  }}
                  aria-hidden
                />
                <span className="occasion-tile-arrow" aria-hidden>
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none">
                    <path
                      d="M7 17 17 7M9 7h8v8"
                      stroke="currentColor"
                      strokeWidth="2"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  </svg>
                </span>
                <span className="occasion-tile-title">{o.label}</span>
                <span className="occasion-tile-desc">{o.desc}</span>
              </button>
            ))}
          </div>
          <Link
            to="/create"
            className="home-build-own"
            onClick={() => track('build_own_tapped')}
          >
            Know your spots? Build your own quest
            <span aria-hidden> →</span>
          </Link>
        </section>

        {/* One of the two at a time, and the night that is nearly here first. */}
        {showsNewYearsEveBand(arrivedAt) ? (
          <NewYearsEveBand />
        ) : (
          <GiftBand {...homeStrip(arrivedAt)} onClick={() => track('gift_band_tapped')} />
        )}

        <section
          className="curated-quests-section fade-up"
          id="curated-quests"
          data-fade
        >
          <div className="home-section-header curated-header">
            <h2 className="home-section-title">We made these for you</h2>
            <div className="city-toggle" role="group" aria-label="City">
              {CURATED_CITIES.map((c) => (
                <button
                  key={c.key}
                  type="button"
                  className={`city-toggle-btn${curatedCity === c.key ? ' city-toggle-btn--active' : ''}`}
                  aria-pressed={curatedCity === c.key}
                  onClick={() => chooseCity(c.key)}
                >
                  {c.name}
                </button>
              ))}
            </div>
          </div>
          {awayFromCities && (
            <p className="curated-elsewhere">
              Not in one of these cities?{' '}
              <button type="button" onClick={() => openSheet('date', 'row')}>
                We'll build a quest wherever you are <span aria-hidden>→</span>
              </button>
            </p>
          )}
          {curatedLoading ? (
            <LoadingState message="Loading curated quests..." />
          ) : curatedError ? (
            <ErrorState
              title="Could not load pre-made quests"
              description="Check your connection and try again."
              onRetry={() => void showCity(curatedCity ?? DEFAULT_CITY)}
            />
          ) : curatedQuests.length === 0 ? (
            <EmptyState
              icon=""
              title="No pre-made quests here yet"
              description="You can still make one from any occasion above."
            />
          ) : (
            <div className="curated-quests-outer">
              <button
                type="button"
                className="curated-nav curated-nav--prev"
                aria-label="Scroll quests left"
                onClick={() => scrollCurated('prev')}
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden>
                  <path
                    d="M15 6l-6 6 6 6"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
              </button>
              <button
                type="button"
                className="curated-nav curated-nav--next"
                aria-label="Scroll quests right"
                onClick={() => scrollCurated('next')}
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden>
                  <path
                    d="M9 6l6 6-6 6"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
              </button>
              <div
                ref={curatedScrollRef}
                className="curated-quests-row"
                role="group"
                aria-label={`Curated quests in ${cityName(curatedCity ?? DEFAULT_CITY)}`}
              >
                {rowQuests.map((quest) => (
                  <QuestCardButton
                    key={quest.id}
                    quest={quest}
                    today={today}
                    onOpen={() => openCuratedQuest(quest, 'row')}
                  />
                ))}
              </div>
            </div>
          )}
        </section>

        {/* Phones have no footer, so the way to reach us is here too. */}
        <p className="home-contact">
          Questions or feedback? Contact us at{' '}
          <a
            href={CONTACT_MAILTO}
            onClick={() => track('contact_email_tapped', { surface: 'home' })}
          >
            {CONTACT_EMAIL}
          </a>
          <span className="home-contact-instagram">
            DM us on Instagram:{' '}
            <a
              href={CONTACT_URL}
              target="_blank"
              rel="noreferrer noopener"
              onClick={() => track('contact_instagram_tapped', { surface: 'home' })}
            >
              {CONTACT_HANDLE}
            </a>
          </span>
        </p>
      </main>

      {activeOccasion && activeData && (
        <>
          {/* Backdrop. During the wait more of it shows, and a stray tap
              would throw away a plan that is nearly there. */}
          <div
            className="sheet-overlay"
            aria-hidden
            onClick={building ? undefined : closeSheet}
          />

          {/* Bottom sheet */}
          <div
            ref={sheetRef}
            role="dialog"
            aria-modal="true"
            aria-label={card ? `Play ${card.title}` : `Plan a quest: ${activeData.label}`}
            className="sheet sheet--foot"
            tabIndex={-1}
          >
            <SheetHandle className="sheet-handle" onClose={closeSheet} />
            <SheetClose onClose={closeSheet} />

            {building && <PlanWait plan={building} />}

            {card ? (
              <PickedCard card={card} company={company} hidden={isBuilding} />
            ) : (
              <div
                className="sheet-occasion-badge"
                hidden={isBuilding}
                style={{
                  background: OCCASION_TINTS[activeData.key],
                  borderColor: 'transparent',
                }}
              >
                {activeData.label}
              </div>
            )}

            <form
              className={`sheet-fields${card ? ' sheet-fields--card' : ''}`}
              hidden={isBuilding}
              onSubmit={handleSubmit}
            >
              {!card && (
                <OccasionField value={activeOccasion} onChange={setActiveOccasion} />
              )}

              {/* Location */}
              <div>
                <label className="sheet-field-label" htmlFor="sheet-location">
                  Where?
                </label>
                <div className="sheet-location-wrap">
                  <LocationInput
                    inputRef={locationInputRef}
                    id="sheet-location"
                    className="sheet-location-input"
                    placeholder="City, neighbourhood, or area"
                    value={location}
                    onChange={(text) => {
                      setLocation(text)
                      setGeoCoords(null)
                      // Both were about the last try, or about not typing.
                      setGeoError(null)
                      setSubmitError(null)
                      setCardProblem(null)
                    }}
                    onResolve={({ lat, lng }) =>
                      setGeoCoords({ lat, lng, source: 'picked' })
                    }
                    required
                  />
                  <button
                    type="button"
                    className="sheet-geo-btn"
                    aria-label="Use my current location"
                    disabled={geoLoading}
                    onClick={tryGeolocation}
                  >
                    {geoLoading ? (
                      <span className="sheet-geo-spinner" aria-hidden />
                    ) : (
                      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden>
                        <path
                          d="M12 21s-6.5-5.6-6.5-10.5a6.5 6.5 0 0 1 13 0C18.5 15.4 12 21 12 21Z"
                          stroke="currentColor"
                          strokeWidth="1.8"
                          strokeLinejoin="round"
                        />
                        <circle cx="12" cy="10.5" r="2.2" stroke="currentColor" strokeWidth="1.8" />
                      </svg>
                    )}
                  </button>
                </div>
                {/* Not an error: saying no to the location prompt is fine. */}
                {geoError && (
                  <p className="sheet-geo-status" role="status">
                    {geoError}
                  </p>
                )}
                {geoCoords?.source === 'device' && !geoError && (
                  <p className="sheet-geo-status">
                    Searching around your current location
                  </p>
                )}
              </div>

              {card && start ? (
                <CardDetails
                  now={now}
                  start={start}
                  company={company}
                  budget={budget}
                  open={cardDetails}
                  onOpen={() => setCardDetails(true)}
                  onStart={(chosen) => {
                    setStartChoice(chosen)
                    setStartChosenOn(card.key)
                  }}
                  onCompany={(value) => {
                    setCompany(value)
                    setActiveOccasion(value)
                  }}
                  onBudget={setBudget}
                />
              ) : (
                <>
                  {start && (
                    <WhenField
                      now={now}
                      occasion={activeOccasion}
                      start={start}
                      onChange={(chosen) => {
                        setStartChoice(chosen)
                        setStartChosenOn(null)
                      }}
                    />
                  )}
                  <BudgetField value={budget} onChange={setBudget} />
                  <StopsField
                    shown={stopsShown}
                    max={stopsMax}
                    onChange={setStopCount}
                  />
                </>
              )}

              {/* What happened, right above the button that tries again. On a
                  phone this part stays on screen while the form scrolls. */}
              <div className="sheet-foot">
                {submitError && (
                  <ErrorState
                    title={
                      cardProblem === 'card_not_here'
                        ? "This one won't work there"
                        : cardProblem === 'card_shut_then'
                          ? "This one won't work then"
                          : 'Could not plan that quest'
                    }
                    description={submitError}
                  />
                )}
                {card && cardProblem && <OtherCards card={card} onPick={switchCard} />}

                <button
                  type="submit"
                  className="sheet-submit"
                  disabled={!location.trim()}
                >
                  {card ? 'Find our places' : 'Build my quest'} <span aria-hidden>✦</span>
                </button>
              </div>
            </form>
          </div>
        </>
      )}

      {tour === 'open' && (
        <TourSheet
          onClose={closeTour}
          onExample={
            rowQuests.length > 0
              ? () => {
                  closeTour(true)
                  openCuratedQuest(rowQuests[0], 'tour')
                }
              : undefined
          }
        />
      )}
    </>
  )
}
