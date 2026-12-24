import { useEffect, useRef, useState, type FormEvent } from 'react'
import { getApiBase } from '../api'
import { PlaceLink } from '../components/PlaceLink'
import { SheetClose, SheetHandle } from '../components/SheetControls'
import { costChange, stopPriceLabel } from '../lib/budget'
import { distanceText, signedDistance } from '../lib/country'
import { shortAddresses } from '../lib/placeAddress'
import { stopLine } from '../lib/questBuild'
import { STOP_KINDS } from '../lib/stopKinds'
import type { Stop, StopAlternative, StopKind } from '../types/quest'

function formatMinuteDelta(value: number): string {
  if (value === 0) return '0 min'
  return `${value > 0 ? '+' : ''}${value} min`
}

/** What adding a place does to the quest. Nothing here is better or worse than
 * the other, so the badges carry no colour. */
function AdditionBadges({ option }: { option: StopAlternative }) {
  const price = stopPriceLabel(option)
  const minutes = option.delta.time_change_minutes
  return (
    <span className="swap-delta-row">
      <span className="swap-delta-badge">
        {distanceText(option.place.distance_meters, option.place)} away
      </span>
      <span className="swap-delta-badge">
        {minutes === 0 ? 'Same end time' : `${formatMinuteDelta(minutes)} longer`}
      </span>
      {price && <span className="swap-delta-badge">{price}</span>}
    </span>
  )
}

function AlternativePhoto({
  placeId,
  name,
}: {
  placeId: string
  name: string
}) {
  const [failed, setFailed] = useState(false)
  const src = `${getApiBase()}/api/places/photo?place_id=${encodeURIComponent(placeId)}&max_width=400`

  if (failed || !placeId) {
    return (
      <div className="swap-alt-photo swap-alt-photo--placeholder" aria-hidden>
        <span>Place</span>
      </div>
    )
  }

  return (
    <img
      className="swap-alt-photo"
      src={src}
      alt={name}
      onError={() => setFailed(true)}
    />
  )
}

// Mirrors NAME_SEARCH_MIN_CHARS in backend/models.py.
const MIN_SEARCH_CHARS = 3

/** The box for asking for anything at all, above our own suggestions. */
function PlaceSearch({
  text,
  answered,
  busy,
  onText,
  onSearch,
  onClear,
}: {
  text: string
  /** What the results on show are for. */
  answered: string | null
  busy: boolean
  onText: (text: string) => void
  onSearch: (query: string) => void
  onClear: () => void
}) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [tooShort, setTooShort] = useState(false)

  const query = text.trim().replace(/\s+/g, ' ')

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (busy) return
    if (query.length < MIN_SEARCH_CHARS) {
      setTooShort(true)
      inputRef.current?.focus()
      return
    }
    // Puts a phone's keyboard away, so the results are not behind it.
    inputRef.current?.blur()
    onSearch(query)
  }

  return (
    <form className="swap-search" role="search" onSubmit={submit}>
      <div className="swap-search-box">
        <svg
          className="swap-search-icon"
          width="18"
          height="18"
          viewBox="0 0 18 18"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          aria-hidden
        >
          <circle cx="8" cy="8" r="5.25" />
          <path d="M12 12l3.5 3.5" />
        </svg>
        <input
          ref={inputRef}
          type="text"
          inputMode="search"
          enterKeyHint="search"
          aria-label="Search any place or craving"
          aria-describedby={tooShort ? 'swap-search-hint' : undefined}
          placeholder="Search any place or craving"
          value={text}
          maxLength={120}
          autoComplete="off"
          onChange={(event) => {
            setTooShort(false)
            onText(event.target.value)
            if (!event.target.value) onClear()
          }}
        />
        {text && (
          <>
            <button
              type="button"
              className="swap-search-clear"
              aria-label="Clear search"
              onClick={() => {
                setTooShort(false)
                onText('')
                onClear()
                inputRef.current?.focus()
              }}
            >
              <svg width="12" height="12" viewBox="0 0 14 14" fill="none" aria-hidden>
                <path
                  d="M3 3l8 8M11 3l-8 8"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                />
              </svg>
            </button>
            {(busy || query !== answered) && (
              <button type="submit" className="swap-search-go" disabled={busy}>
                Search
              </button>
            )}
          </>
        )}
      </div>
      {tooShort && (
        <p id="swap-search-hint" className="swap-search-hint" role="alert">
          Type at least {MIN_SEARCH_CHARS} letters.
        </p>
      )}
    </form>
  )
}

/** The sheet for swapping a stop, and for adding one after it. */
export function SwapSheet({
  mode,
  stop,
  planned,
  kind,
  query,
  searched,
  alternatives,
  selected,
  loading,
  error,
  onChooseKind,
  onSearch,
  onClearSearch,
  onPreview,
  onConfirm,
  onCancel,
}: {
  mode: 'swap' | 'add'
  /** The stop being replaced, or the one a new stop will follow. */
  stop: Stop
  /** The quest's stops as they are. A search can find one of them. */
  planned: Stop[]
  /** null: the same type as the stop now (swap), or nothing chosen yet (add). */
  kind: StopKind | null
  /** What was typed, while its results are the ones showing. */
  query: string | null
  /** False until a search has been asked for: adding starts with a choice. */
  searched: boolean
  alternatives: StopAlternative[]
  selected: StopAlternative | null
  loading: boolean
  error: string | null
  /** Also how a failed search is tried again: choose the same kind. */
  onChooseKind: (kind: StopKind | null) => void
  /** Also how a failed one is tried again: search for the same words. */
  onSearch: (query: string) => void
  onClearSearch: () => void
  onPreview: (alternative: StopAlternative) => void
  onConfirm: () => void
  onCancel: () => void
}) {
  const adding = mode === 'add'
  const stopName = stop.place.name
  // A note someone typed, which a swap would remove.
  const dropsNote = Boolean(stop.note_by_creator)
  const plural = STOP_KINDS.find((option) => option.key === kind)?.plural
  const settled = searched && !loading && !error
  const sheetRef = useRef<HTMLElement>(null)
  const [text, setText] = useState('')
  const typed = query != null
  const chooseKind = (wanted: StopKind | null) => {
    setText('')
    onChooseKind(wanted)
  }
  // Two branches can share a name: what was found by typing shows its address.
  const addresses = typed
    ? shortAddresses(alternatives.map((option) => option.place.address ?? ''))
    : []
  const plannedIds = new Set(planned.map(({ place }) => place.provider_id))

  // Take the keyboard into the sheet, and hand it back on the way out.
  useEffect(() => {
    const opener = document.activeElement
    sheetRef.current?.focus({ preventScroll: true })
    return () => {
      if (opener instanceof HTMLElement && opener.isConnected) {
        opener.focus({ preventScroll: true })
      }
    }
  }, [])

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onCancel()
    }
    document.addEventListener('keydown', onKeyDown)
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.body.style.overflow = ''
    }
  }, [onCancel])

  return (
    <>
      <button
        type="button"
        className="swap-sheet-overlay"
        aria-label={adding ? 'Cancel adding a stop' : 'Cancel stop swap'}
        onClick={onCancel}
      />
      <section
        ref={sheetRef}
        tabIndex={-1}
        className="swap-sheet"
        role="dialog"
        aria-modal="true"
        aria-labelledby="swap-sheet-title"
      >
        <SheetHandle className="swap-sheet-handle" onClose={onCancel} />
        <SheetClose onClose={onCancel} />
        <div className="swap-sheet-header">
          <p className="swap-sheet-eyebrow">
            {adding ? 'Add a stop' : 'Swap stop'}
          </p>
          <h2 id="swap-sheet-title">
            {adding ? 'After' : 'Replace'} {stopName}
          </h2>
          <p>
            {adding
              ? 'Search for anything, or pick a kind.'
              : 'Pick one of ours, or search for your own.'}
          </p>
          {dropsNote && !adding && (
            <p className="swap-sheet-lost-note">
              The personal note on this stop is about {stopName}. Swapping
              removes it.
            </p>
          )}
        </div>

        <PlaceSearch
          text={text}
          answered={query}
          busy={typed && loading}
          onText={setText}
          onSearch={onSearch}
          onClear={onClearSearch}
        />

        <div className="swap-kind-row" role="group" aria-label="Kind of stop">
          {!adding && (
            <button
              type="button"
              className={`swap-kind-chip${!typed && kind === null ? ' swap-kind-chip--active' : ''}`}
              aria-pressed={!typed && kind === null}
              onClick={() => chooseKind(null)}
            >
              Similar
            </button>
          )}
          {STOP_KINDS.map((option) => (
            <button
              key={option.key}
              type="button"
              className={`swap-kind-chip${!typed && kind === option.key ? ' swap-kind-chip--active' : ''}`}
              aria-pressed={!typed && kind === option.key}
              onClick={() => chooseKind(option.key)}
            >
              {option.label}
            </button>
          ))}
        </div>

        {!searched && (
          <p className="swap-sheet-status">
            We'll look for places near {stopName}.
          </p>
        )}

        {loading && (
          <div className="swap-sheet-status" role="status">
            {typed ? `Searching for “${query}”…` : 'Finding nearby places...'}
          </div>
        )}

        {!loading && error && (
          <div role="alert" className="swap-sheet-failed">
            <p className="swap-sheet-error">{error}</p>
            <button
              type="button"
              className="swap-sheet-retry"
              onClick={() => (typed ? onSearch(query) : onChooseKind(kind))}
            >
              Try again
            </button>
          </div>
        )}

        {settled && alternatives.length === 0 && (
          <p className="swap-sheet-status" role="status">
            {typed
              ? `Nothing found for “${query}” near ${stopName}. Check the spelling, or try fewer words. `
              : plural
                ? `No well-reviewed ${plural} found near ${adding ? stopName : 'here'}. `
                : 'No unused alternatives found for this stop. '}
            {adding
              ? 'Your quest is unchanged.'
              : `${stopName} stays as it is.`}
          </p>
        )}

        {settled && alternatives.length > 0 && (
          <div className="swap-alt-list">
            {typed && (
              <p className="swap-found" role="status">
                {alternatives.length}{' '}
                {alternatives.length === 1 ? 'place' : 'places'} for “{query}”
              </p>
            )}
            <p className="swap-sheet-note">
              Check opening hours on Google Maps before you go.
            </p>
            {alternatives.map((alternative, i) => {
              const active =
                selected?.place.provider_id === alternative.place.provider_id
              const { rating, user_ratings_total: reviews } = alternative.place
              const line = typed ? addresses[i] : stopLine(alternative)
              // Our own suggestions never repeat a stop; a search can.
              const already =
                typed && plannedIds.has(alternative.place.provider_id)
              const cost = costChange(stop, alternative, alternative.delta.cost_change)
              // The card is a wrapper, not a button, so the Google Maps link
              // can sit inside it: a link nested in a button is invalid HTML.
              return (
                <div
                  key={alternative.place.provider_id}
                  className={`swap-alt-card${active ? ' swap-alt-card--active' : ''}${already ? ' swap-alt-card--planned' : ''}`}
                >
                  <button
                    type="button"
                    className="swap-alt-select"
                    aria-pressed={active}
                    disabled={already}
                    onClick={() => onPreview(alternative)}
                  >
                    <AlternativePhoto
                      placeId={alternative.place.provider_id}
                      name={alternative.place.name}
                    />
                    <span className="swap-alt-body">
                      <span className="swap-alt-name">
                        {alternative.place.name}
                      </span>
                      {line && <span className="swap-alt-vibe">{line}</span>}
                      {rating != null && (
                        <span className="swap-alt-rating">
                          ★ {rating.toFixed(1)}
                          {reviews != null && ` (${reviews.toLocaleString()})`}
                        </span>
                      )}
                      {already ? (
                        <span className="swap-delta-row">
                          <span className="swap-delta-badge">
                            Already in your plan
                          </span>
                        </span>
                      ) : adding ? (
                        <AdditionBadges option={alternative} />
                      ) : (
                        <span className="swap-delta-row">
                          <span
                            className={`swap-delta-badge${alternative.delta.time_change_minutes > 0 ? ' swap-delta-badge--negative' : alternative.delta.time_change_minutes < 0 ? ' swap-delta-badge--positive' : ''}`}
                          >
                            {formatMinuteDelta(
                              alternative.delta.time_change_minutes,
                            )}
                          </span>
                          {cost && (
                            <span
                              className={`swap-delta-badge${cost.amount > 0 ? ' swap-delta-badge--negative' : ' swap-delta-badge--positive'}`}
                            >
                              {cost.label}
                            </span>
                          )}
                          <span
                            className={`swap-delta-badge${alternative.delta.distance_change_meters > 0 ? ' swap-delta-badge--negative' : alternative.delta.distance_change_meters < 0 ? ' swap-delta-badge--positive' : ''}`}
                          >
                            {signedDistance(
                              alternative.delta.distance_change_meters,
                              alternative.place,
                            )}
                          </span>
                        </span>
                      )}
                    </span>
                  </button>
                  <PlaceLink
                    place={alternative.place}
                    surface="swap"
                    className="swap-alt-link"
                  >
                    View on Google Maps
                  </PlaceLink>
                </div>
              )
            })}
            {/* Attribution Google requires for results shown without its map. */}
            {typed && (
              <p className="loc-suggest-credit" translate="no">
                Google Maps
              </p>
            )}
          </div>
        )}

        <button
          type="button"
          className="swap-confirm-btn"
          disabled={!selected}
          onClick={onConfirm}
        >
          {adding ? 'Add this stop' : 'Confirm swap'}
        </button>
      </section>
    </>
  )
}
