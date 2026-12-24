import { type MouseEvent, useCallback, useEffect, useRef, useState } from 'react'
import {
  Link,
  useLocation,
  useNavigate,
  useNavigationType,
  useParams,
} from 'react-router-dom'
import type { Quest, QuestGenerationRequest, Stop } from '../types/quest'
import type { JournalEntry } from '../types/journal'
import {
  fetchCuratedQuest,
  fetchStoredQuest,
  generateQuest,
  storeQuestForShare,
} from '../api'
import {
  newFeedbackId,
  sendFeedback,
  sendVisitFeedback,
  visitFeedbackPayload,
  type VisitSendStatus,
} from '../lib/questFeedback'
import { isSavedQuestId, useSavedQuests } from '../hooks/useSavedQuests'
import { useBackCloses } from '../hooks/useBackCloses'
import { useGiftWrap } from '../hooks/useGiftWrap'
import { ReportSheet } from '../components/ReportSheet'
import { useJournal } from '../hooks/useJournal'
import { useQuestHints } from '../hooks/useQuestHints'
import { ChangePlanSheet } from '../components/ChangePlanSheet'
import { CoachMark } from '../components/CoachMark'
import { PageBackBar } from '../components/PageBackBar'
import { PlanCard, type PlanChoice } from '../components/PlanCard'
import { SheetClose, SheetHandle } from '../components/SheetControls'
import {
  ChatIcon,
  GiftIcon,
  LinkIcon,
  MoreIcon,
  PictureIcon,
} from '../components/ShareIcons'
import { QuestFeedback } from '../components/QuestFeedback'
import { GiftPlanStrip } from '../components/gift/GiftStrip'
import { WrapSheet } from '../components/gift/WrapSheet'
import { VoteSheet } from '../components/vote/VoteSheet'
import { ErrorState, LoadingState } from '../components/states'
import { track } from '../lib/analytics'
import { backMode, backTarget } from '../lib/backMode'
import { budgetLabel, costsLess, questPriceLabel } from '../lib/budget'
import { drawCard } from '../lib/cardPicture'
import { lengthText } from '../lib/catalogue'
import { copyToClipboard } from '../lib/clipboard'
import { closedNotice, indiaWeekday } from '../lib/closedDays'
import { addMyQuest, CreatorError, isDeadKey } from '../lib/creatorApi'
import { forgetKeys, storedKey } from '../lib/creatorKey'
import { defaultPaper } from '../lib/gift'
import { withoutLinks } from '../lib/creatorText'
import { OCCASION_LABELS } from '../lib/occasions'
import { onPanelStep } from '../lib/panelHistory'
import { planLine } from '../lib/planLine'
import {
  type PlanChange,
  cheaperFields,
  laterFields,
  shortfallMessage,
} from '../lib/planOptions'
import { stopLine } from '../lib/questBuild'
import { placesToAvoid, recordQuestPlaces } from '../lib/questHistory'
import { makeQuestShareUrl, readQuestFromLocationHash } from '../lib/questShare'
import {
  readEditedQuest,
  samePlaces,
  samePlan,
  storeEditedQuest,
  storeSharedQuest,
} from '../lib/questStorage'
import { shareCardFontEmbedCss } from '../lib/shareFonts'
import { onPhoneScreen, onTouchScreen } from '../lib/touch'
import { introParts, narrativeAfterEdit } from '../lib/narrative'
import { whatsAppFromTap } from '../lib/whatsapp'
import { JournalSheet } from './JournalSheet'
import { QuestCard } from './QuestCard'
import { specialDayNote } from '../lib/specialDays'
import { clockText, questDayLabel, shownTimes } from '../lib/startTime'
import { QuestIntro } from './QuestIntro'
import { ShareableQuestCard } from './ShareableQuestCard'
import '../App.css'

const ACTIVE_QUEST_KEY = 'moodyeat:active_quest'
const LEGACY_ACTIVE_QUEST_KEY = 'moodyeat:activeQuest'

interface Undo {
  to: Quest
  /** Bring back the title that quest had, not just its stops. */
  restoreTitle?: boolean
  /** Analytics event for taking the change back. */
  event?: string
}

/** The older kind of link carries the whole plan after its #. Chat apps
 * sometimes cut a long one short. */
const CUT_SHORT =
  'Part of this link is missing. Ask whoever sent it to share the quest again.'

/** /quest/<id> is the page as its maker sees it: the plan itself is kept in
 * their browser. Someone sent that address needs the link Share makes. */
const ONLY_WHERE_MADE =
  'This link only opens in the browser the quest was made in. Ask whoever sent it to open the quest, tap Share, and send you that link.'

/** The router's name for the page on screen. A plan that is ready after the
 * visitor has gone back does not open by itself. */
const pageEntry = (): unknown => window.history.state?.key

/** The server's own words when it gave any: at the limit it says how long to
 * wait. */
const drawingFailed = (err: unknown): string =>
  err instanceof Error && err.message
    ? err.message
    : "Couldn't draw a new plan. Try again."

interface ActiveQuest extends Quest {
  started_at: string
  completedStopIndexes?: number[]
}

function makePngFileName(title: string): string {
  const slug = title
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/(^-|-$)/g, '')
    .slice(0, 48)

  return `moodyeat-${slug || 'quest'}.png`
}

function makeQuestTextSummary(quest: Quest, url: string): string {
  // The title and the notes can be anyone's words: no links from them in chat.
  const stops = quest.stops
    .map((stop, index) => {
      const why = withoutLinks(stopLine(stop))
      return `${index + 1}. ${stop.place.name}${why && ` - ${why}`}`
    })
    .join('\n')

  return `${withoutLinks(quest.title)}\n${quest.occasion} quest · ${lengthText(quest)}\n\n${stops}\n\nPlan yours at ${url}`
}

function nextPaint(): Promise<void> {
  return new Promise((resolve) => {
    window.requestAnimationFrame(() => {
      window.requestAnimationFrame(() => resolve())
    })
  })
}

function wait(ms: number): Promise<void> {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms)
  })
}

async function waitForShareCardAssets(node: HTMLElement): Promise<void> {
  await document.fonts.ready.catch(() => undefined)

  const images = Array.from(node.querySelectorAll('img'))
  await Promise.all(
    images.map(async (image) => {
      if (image.complete && image.naturalWidth > 0) return
      await Promise.race([image.decode().catch(() => undefined), wait(1700)])
    }),
  )

  await nextPaint()
}

function downloadPng(dataUrl: string, fileName: string) {
  const anchor = document.createElement('a')
  anchor.href = dataUrl
  anchor.download = fileName
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
}

// iPhone/iPad browsers mostly ignore <a download> (in-app browsers drop it,
// Safari files it under Files → Downloads), so those devices get the native
// share sheet instead — it has "Save Image" and the Instagram/WhatsApp
// targets. Every other platform keeps the plain download above.
function isIosDevice(): boolean {
  if (/iPad|iPhone|iPod/.test(navigator.userAgent)) return true
  // iPadOS reports itself as a Mac; a touch-capable "Mac" is an iPad.
  return navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1
}

function canShareFile(file: File): boolean {
  try {
    return (
      typeof navigator.share === 'function' &&
      typeof navigator.canShare === 'function' &&
      navigator.canShare({ files: [file] })
    )
  } catch {
    return false
  }
}

function shareCardCaptureOptions(fontEmbedCSS: string) {
  return {
    backgroundColor: '#1c1310',
    cacheBust: true,
    fontEmbedCSS,
    // Photo URLs differ only in ?place_id=; without this, html-to-image
    // caches by path and every stop gets the first stop's photo.
    includeQueryParams: true,
    pixelRatio: 1,
    skipFonts: true,
    width: 1080,
    height: 1920,
  }
}

/** What the prepared iOS image was rendered from — a reopened share sheet
 *  reuses the image unless the title or the stops changed in between. */
function iosShareImageKey(quest: Quest): string {
  const stops = quest.stops.map((stop) => stop.place.provider_id ?? stop.place.name)
  return [quest.id, quest.title, ...stops].join('|')
}

type IosShareImage =
  | { status: 'idle' }
  | { status: 'preparing' }
  | { status: 'ready'; file: File }
  | { status: 'error' }

const noPictureText = (copied: boolean): string =>
  copied
    ? "Couldn't make the picture, so we copied the plan instead."
    : "Couldn't make the picture. Try sending the link."

/** The phone's own share menu: Messages, Instagram, whatever is installed.
 * Laptops have one too, but a short and unfamiliar one. */
function hasShareMenu(): boolean {
  return typeof navigator.share === 'function' && onTouchScreen()
}

function readActiveQuest(): ActiveQuest | null {
  try {
    const raw =
      localStorage.getItem(ACTIVE_QUEST_KEY) ??
      localStorage.getItem(LEGACY_ACTIVE_QUEST_KEY)
    if (!raw) return null
    const value = JSON.parse(raw) as Partial<ActiveQuest>
    if (typeof value.id !== 'string' || !Array.isArray(value.stops)) return null
    return {
      ...(value as Quest),
      started_at:
        typeof value.started_at === 'string'
          ? value.started_at
          : new Date().toISOString(),
      completedStopIndexes: Array.isArray(value.completedStopIndexes)
        ? value.completedStopIndexes.filter((item): item is number => typeof item === 'number')
        : [],
    }
  } catch {
    return null
  }
}

function writeActiveQuest(quest: Quest, completedStopIndexes: number[]) {
  const current = readActiveQuest()
  const started_at =
    current?.id === quest.id ? current.started_at : new Date().toISOString()
  localStorage.setItem(
    ACTIVE_QUEST_KEY,
    JSON.stringify({ ...quest, started_at, completedStopIndexes }),
  )
  localStorage.removeItem(LEGACY_ACTIVE_QUEST_KEY)
}

function clearActiveQuest() {
  localStorage.removeItem(ACTIVE_QUEST_KEY)
  localStorage.removeItem(LEGACY_ACTIVE_QUEST_KEY)
}

// ── QuestPage ─────────────────────────────────────────────────────────────────

export function QuestPage({ preview = false }: { preview?: boolean }) {
  const { id, shortId } = useParams<{ id: string; shortId: string }>()
  const navigate = useNavigate()
  const { state } = useLocation() as {
    state: {
      quest?: Quest
      softMessage?: string
      justCreated?: boolean
      from?: string
      fromLabel?: string
      /** Set by the pages that open a quest by pushing a history entry:
       * Back can then step back to the very entry the visitor left. */
      direct?: boolean
      /** Present only right after generation — enables "Shuffle". */
      request?: QuestGenerationRequest
      /** Opened from a present: no prices. */
      gift?: boolean
    } | null
  }
  const backTo = state?.from ?? '/'
  const backLabel = state?.fromLabel ?? 'Home'
  const direct = state?.direct
  // Carried along when this entry is replaced by another quest, because the
  // entry before it is still the page the visitor came from.
  const cameFrom = { direct, from: state?.from, fromLabel: state?.fromLabel }
  const { saveQuest, removeQuest, replaceSavedQuest, isQuestSaved } = useSavedQuests()
  const { addEntry } = useJournal()
  const [quest, setQuest] = useState<Quest | null>(null)
  const [title, setTitle] = useState('')
  // The page's own title field, which the back bar watches.
  const [titleEl, setTitleEl] = useState<HTMLTextAreaElement | null>(null)
  const [questLoading, setQuestLoading] = useState(true)
  const [questError, setQuestError] = useState<string | null>(null)
  const [questNotice, setQuestNotice] = useState<string | null>(null)
  const [justSaved, setJustSaved] = useState(false)
  // Set while a short link shows a plan that this browser has its own, changed
  // version of: that version, waiting for a choice.
  const [ownVersion, setOwnVersion] = useState<Quest | null>(null)
  const [activeQuestId, setActiveQuestId] = useState<string | null>(null)
  const [completedStopIndexes, setCompletedStopIndexes] = useState<number[]>([])
  const [journalOpen, setJournalOpen] = useState(false)
  const [sharing, setSharing] = useState(false)
  const [addingToPage, setAddingToPage] = useState(false)
  const [shareMenuOpen, setShareMenuOpen] = useState(false)
  const [reportOpen, setReportOpen] = useState(false)
  const [showShareCard, setShowShareCard] = useState(false)
  const [toast, setToast] = useState<{
    message: string
    actionLabel?: string
    onAction?: () => void
    /** What the action puts back: the quest from before a removal, or the
     * edited version that was just replaced. */
    undo?: Undo
    /** A quest that was in progress a moment ago, to carry on with. */
    resume?: ActiveQuest
    /** Put the keyboard on the action, for someone who got here with it. */
    focusAction?: boolean
    durationMs: number
  } | null>(null)
  const [createdBanner, setCreatedBanner] = useState(false)
  // A button on the plan's card, while the plan it asked for is drawn.
  const [cardWorking, setCardWorking] = useState<{
    choice: PlanChoice
    text: string
  } | null>(null)
  // The plan that nothing cheaper was found for: it stops offering "Cheaper".
  const [cheapestId, setCheapestId] = useState<string | null>(null)
  // "More" on the card: the planner's questions again, without leaving the quest.
  const [changePlanOpen, setChangePlanOpen] = useState(false)
  const [redrawing, setRedrawing] = useState(false)
  const [redrawError, setRedrawError] = useState<string | null>(null)
  // Goes up when Back closes Change plan: a plan that arrives after that is
  // not opened.
  const redrawRun = useRef(0)
  const [swapSheetOpen, setSwapSheetOpen] = useState(false)
  // Set once a memory is saved: the moment to point at Share.
  const [sharePrompt, setSharePrompt] = useState(false)
  const [iosShareImage, setIosShareImage] = useState<IosShareImage>({
    status: 'idle',
  })
  const [sharePreviewUrl, setSharePreviewUrl] = useState<string | null>(null)
  // The way of sharing that is waiting for its link.
  const [linking, setLinking] = useState<'whatsapp' | 'copy' | 'more' | null>(null)
  const shareRun = useRef(0)
  const shareCardRef = useRef<HTMLDivElement | null>(null)
  const gift = useGiftWrap()
  // "Let them choose": this plan and others, put to their group.
  const [votingOpen, setVotingOpen] = useState(false)
  const shareButtonRef = useRef<HTMLButtonElement>(null)
  const iosShareImageKeyRef = useRef<string | null>(null)
  const sharePreviewUrlRef = useRef<string | null>(null)
  const toastTimer = useRef<number | null>(null)
  // Which toast came last, counted up with each one. A late "we've got your
  // rating" gives way to anything newer; a late failure never does.
  const toastSeq = useRef(0)
  const mounted = useRef(true)
  const createdBannerTimer = useRef<number | null>(null)

  useBackCloses(changePlanOpen, () => {
    redrawRun.current += 1
    setRedrawing(false)
    closeChangePlan()
  })
  useBackCloses(journalOpen, () => setJournalOpen(false))
  useBackCloses(shareMenuOpen, () => closeShareMenu())
  useBackCloses(shareMenuOpen && sharePreviewUrl !== null, () =>
    closeSharePreview(),
  )

  const savedToCollection = quest ? isQuestSaved(quest.id) : false
  // Until the choice is made, nothing on this page may write over their
  // version: no edits, no Save, no Start.
  const choosingVersion = quest != null && ownVersion?.id === quest.id
  const active = quest ? activeQuestId === quest.id && !choosingVersion : false

  useEffect(() => {
    let cancelled = false

    async function loadQuest() {
      setQuestLoading(true)
      setQuestError(null)

      try {
        // A plan that was just built is already here, and its wait is over.
        if (!state?.justCreated && !state?.request) await wait(200)
        let nextQuest: Quest | null = null
        let changedCopy: Quest | null = null
        // A reload keeps the history entry, which still holds the quest as it
        // was when the page was first opened. If its stops were changed since,
        // the stored copy is the real one, and the generator's note about
        // missing stops no longer describes it. A curated preview that is not
        // saved is always shown as it was made.
        const edited =
          state?.quest && (!preview || isSavedQuestId(state.quest.id))
            ? readEditedQuest(state.quest.id)
            : null
        const softMessage = edited ? null : (state?.softMessage ?? null)

        if (state?.quest) {
          nextQuest = edited ?? state.quest
        } else if (shortId) {
          // Short share link (/q/<shortId>): the quest lives in the
          // server-side store. The fetch also counts a view — the receiving
          // side of the share loop.
          nextQuest = await fetchStoredQuest(shortId)
          // The link keeps the plan as it was shared. Show that, but never
          // write it over a copy this browser has since changed: offer it.
          const mine = readEditedQuest(nextQuest.id)
          if (!mine) {
            storeSharedQuest(nextQuest)
          } else if (!samePlan(mine, nextQuest)) {
            changedCopy = mine
          }
          track('shared_quest_opened', { short_id: shortId })
        } else if (id) {
          const raw =
            localStorage.getItem(`quest_${id}`) ??
            sessionStorage.getItem(`quest_${id}`)
          if (raw) nextQuest = JSON.parse(raw) as Quest
        }

        if (!nextQuest) {
          // Share links embed the full quest in the URL fragment — this is
          // how a recipient without any local copy can open it.
          const sharedQuest = await readQuestFromLocationHash()
          if (sharedQuest && (!id || sharedQuest.id === id)) {
            nextQuest = sharedQuest
            localStorage.setItem(`quest_${sharedQuest.id}`, JSON.stringify(sharedQuest))
          }
        }

        if (!nextQuest && preview && id) {
          // A curated quest opened from a link on a device that never loaded
          // it from the home page: the server still has it.
          nextQuest = await fetchCuratedQuest(id).catch(() => null)
        }

        if (!nextQuest) {
          throw new Error(
            !id || preview
              ? 'Quest not found — it may have expired.'
              : window.location.hash.startsWith('#q=')
                ? CUT_SHORT
                : ONLY_WHERE_MADE,
          )
        }

        // No derived shortfall guess here: with the stops stepper, a 1- or
        // 2-stop quest is a deliberate choice. Only the generator flow (which
        // knows what was requested) passes a softMessage.

        if (!cancelled) {
          setQuest(nextQuest)
          setTitle(nextQuest.title)
          setQuestNotice(softMessage)
          setOwnVersion(changedCopy)
          setCardWorking(null)
        }
      } catch (err) {
        if (!cancelled) {
          setQuest(null)
          setQuestError(
            err instanceof Error
              ? err.message
              : 'Quest not found — it may have expired.',
          )
        }
      } finally {
        if (!cancelled) setQuestLoading(false)
      }
    }

    void loadQuest()
    return () => {
      cancelled = true
    }
  }, [id, shortId, state, preview])

  useEffect(() => {
    if (!quest) return
    const activeQuest = readActiveQuest()
    if (activeQuest?.id === quest.id) {
      setActiveQuestId(activeQuest.id)
      setCompletedStopIndexes(activeQuest.completedStopIndexes ?? [])
    } else {
      setActiveQuestId(null)
      setCompletedStopIndexes([])
    }
  }, [quest])

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      if (toastTimer.current) window.clearTimeout(toastTimer.current)
      if (createdBannerTimer.current)
        window.clearTimeout(createdBannerTimer.current)
      if (sharePreviewUrlRef.current)
        URL.revokeObjectURL(sharePreviewUrlRef.current)
    }
  }, [])

  useEffect(() => {
    if (!shareMenuOpen) return
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = ''
    }
  }, [shareMenuOpen])

  const hideToastAfter = useCallback((durationMs: number) => {
    if (toastTimer.current) window.clearTimeout(toastTimer.current)
    toastTimer.current = window.setTimeout(() => setToast(null), durationMs)
  }, [])

  const showToast = useCallback(
    (
      message: string,
      options?: {
        actionLabel?: string
        onAction?: () => void
        undo?: Undo
        resume?: ActiveQuest
        focusAction?: boolean
        durationMs?: number
        /** Stays until another toast replaces it: for something still
         * happening. */
        sticky?: boolean
      },
    ): number => {
      const { sticky, ...shown } = options ?? {}
      const durationMs = shown.durationMs ?? 2600
      toastSeq.current += 1
      setToast({ ...shown, message, durationMs })
      if (sticky) {
        if (toastTimer.current) window.clearTimeout(toastTimer.current)
      } else {
        hideToastAfter(durationMs)
      }
      return toastSeq.current
    },
    [hideToastAfter],
  )

  // Keyed on the id: changing a stop must not bring the banner back. Nor must
  // a refresh, or coming back to the page: both arrive as "POP".
  const questId = quest?.id
  const arrivedNow = useNavigationType() !== 'POP'
  const justCreated = Boolean(state?.justCreated) && arrivedNow
  useEffect(() => {
    if (!questId || !justCreated) return
    // On a phone the card would push the first stop off the screen, and the
    // page would jump when it goes.
    if (onPhoneScreen()) {
      showToast('Your quest is ready ✦')
      return
    }
    setCreatedBanner(true)
    if (createdBannerTimer.current)
      window.clearTimeout(createdBannerTimer.current)
    createdBannerTimer.current = window.setTimeout(
      () => setCreatedBanner(false),
      5200,
    )
  }, [questId, showToast, justCreated])

  // Curated previews are read-only until saved.
  const readOnly = preview && !savedToCollection
  const stopCount = quest?.stops.length ?? 0
  const fromGift = Boolean(state?.gift)
  const { hint, dismissHint, hintUsed } = useQuestHints(
    { share: sharePrompt, checkoff: active && stopCount > 0 },
    // One thing at a time: hints wait for sheets and toasts to clear.
    questLoading ||
      swapSheetOpen ||
      journalOpen ||
      shareMenuOpen ||
      changePlanOpen ||
      gift.opened != null ||
      votingOpen ||
      toast != null ||
      // A present comes without instructions.
      fromGift,
  )

  // The back control, on the phone bar and on the pill. Stepping back in the
  // browser's history keeps it true and returns the visitor to the very entry
  // they left; anything less certain goes to the named page as a link, asking
  // the home page to put the visitor back where they were.
  const handleBack =
    (surface: 'bar' | 'pill') => (event: MouseEvent<HTMLAnchorElement>) => {
      const idx: unknown = window.history.state?.idx
      const via = backMode({
        direct,
        historyIndex: typeof idx === 'number' ? idx : undefined,
      })
      track('quest_back_tapped', { surface, to: backTarget(backTo), via })
      // A new-tab click or a modified click keeps the link's own behaviour.
      if (
        via !== 'history' ||
        event.defaultPrevented ||
        event.button !== 0 ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey
      ) {
        return
      }
      event.preventDefault()
      navigate(-1)
    }
  const backLinkState = backTo === '/' ? { restoreView: true } : undefined

  const backBar = (
    <PageBackBar
      to={backTo}
      linkState={backLinkState}
      label={backLabel}
      title={title}
      titleEl={titleEl}
      onBack={handleBack('bar')}
    />
  )

  if (questLoading) {
    return (
      <main className="qp-page qp-page--bar">
        {backBar}
        <div className="qp-inner">
          <LoadingState message="Loading quest..." />
        </div>
      </main>
    )
  }

  if (!quest) {
    return (
      <main className="qp-page qp-page--bar">
        {backBar}
        <div className="qp-inner">
          <ErrorState
            title={
              questError === ONLY_WHERE_MADE
                ? "This quest can't open here"
                : 'Quest unavailable'
            }
            description={questError ?? 'Quest not found — it may have expired.'}
            retryLabel="Back home"
            onRetry={() => navigate('/')}
          />
        </div>
      </main>
    )
  }

  const totalEstimateLabel = questPriceLabel(quest)
  // Neither is offered on a plan someone else sent.
  const canWrap = !shortId && !fromGift && !choosingVersion
  const canVote = canWrap && quest.occasion !== 'solo' && quest.stops.length > 0
  const barWraps = canWrap && gift.intent

  const daysNotice = closedNotice(quest, indiaWeekday())

  const openOwnVersion = () => {
    if (!ownVersion) return
    navigate(`/quest/${ownVersion.id}`, {
      replace: true,
      state: { quest: ownVersion, ...cameFrom },
    })
  }

  const pointToOwnVersion = () =>
    showToast('You have an edited version of this quest.', {
      actionLabel: 'Open it',
      onAction: openOwnVersion,
      durationMs: 5000,
    })

  const handleSave = () => {
    if (choosingVersion) {
      pointToOwnVersion()
      return
    }
    if (savedToCollection) {
      removeQuest(quest.id)
      // An unsaved preview is read-only again, so nothing may be undone on it.
      if (preview) setToast((current) => (current?.undo ? null : current))
      track('quest_unsaved', { quest_id: quest.id })
      setJustSaved(false)
      return
    }
    const titledQuest = { ...quest, title }
    saveQuest(titledQuest)
    localStorage.setItem(`quest_${titledQuest.id}`, JSON.stringify(titledQuest))
    track('quest_saved', { quest_id: titledQuest.id })
    setJustSaved(true)
    setTimeout(() => setJustSaved(false), 2000)
  }

  /** Make this the quest, on screen and everywhere this browser keeps it. */
  const persistQuest = (nextQuest: Quest, nextTitle: string = title) => {
    const titledQuest = { ...nextQuest, title: nextTitle }
    setQuest(titledQuest)
    setTitle(nextTitle)
    storeEditedQuest(titledQuest)
    if (isQuestSaved(titledQuest.id)) {
      saveQuest(titledQuest)
    }
    // A short link still holds the plan as it was shared. This one is no
    // longer that plan, so give it its own address: a reload keeps the change.
    if (shortId) {
      window.history.replaceState(
        window.history.state,
        '',
        `/quest/${titledQuest.id}`,
      )
    }
  }

  const handleQuestChange = (nextQuest: Quest) => {
    persistQuest({ ...nextQuest, narrative: narrativeAfterEdit(quest, nextQuest) })
    setQuestNotice(null)
    // Undoing an older removal now would throw this change away.
    setToast((current) => (current?.undo ? null : current))
  }

  const handleStopRemoved = (
    next: Quest,
    removed: Stop,
    byKeyboard: boolean,
  ) => {
    const previous = quest
    handleQuestChange(next)
    // A note someone typed goes with its stop: say so while Undo can bring
    // both back.
    const lost = removed.note_by_creator ? ' and the note on it' : ''
    showToast(`Removed ${removed.place.name}${lost}.`, {
      actionLabel: 'Undo',
      undo: { to: previous, event: 'stop_removal_undone' },
      focusAction: byKeyboard,
      durationMs: 8000,
    })
  }

  // Puts back exactly what was there, narrative included.
  const applyUndo = ({ to, restoreTitle, event }: Undo) => {
    if (to.id !== quest.id) return
    if (event) track(event, { stop_count: to.stops.length })
    persistQuest(to, restoreTitle ? to.title : title)
  }

  // The one way an edited version is given up, and it can be taken back.
  const replaceOwnVersion = () => {
    if (!ownVersion) return
    const mine = ownVersion
    setOwnVersion(null)
    persistQuest(quest)
    showToast('Replaced your edited version.', {
      actionLabel: 'Undo',
      undo: { to: mine, restoreTitle: true },
      durationMs: 8000,
    })
  }

  const generationRequest = state?.request ?? null

  const showDrawingFailed = (err: unknown) =>
    showToast(drawingFailed(err), { durationMs: 6000 })

  // Started while a new plan was being drawn: they have made up their mind.
  const startedMeanwhile = () => readActiveQuest()?.id === quest.id

  /** Another plan in the place of this one, from its top. Between two quest
   * pages the router would keep the scroll position. */
  const openPlan = (plan: Quest, state: object, replace = false) => {
    window.scrollTo(0, 0)
    navigate(`/quest/${plan.id}`, { state: { quest: plan, ...state }, replace })
  }

  // This and handlePlanChange say whether a new plan was opened.
  const handleShuffle = async (): Promise<boolean> => {
    if (!generationRequest) return false
    const here = pageEntry()
    try {
      const nextQuest = await generateQuest({
        ...generationRequest,
        variety_seed: Math.floor(Math.random() * 2 ** 31),
        // Without these, one plan in four came back as it was.
        exclude_place_ids: placesToAvoid([quest]),
      })
      track('quest_reshuffled', {
        occasion: generationRequest.occasion,
        budget: generationRequest.cost_estimate,
      })
      if (pageEntry() !== here || startedMeanwhile()) return false
      // A small town may have no others. Opened as a new plan, it would look
      // as if the button had done nothing.
      if (nextQuest.stops.length === 0 || samePlaces(nextQuest, quest)) {
        track('quest_plan_kept', { choice: 'shuffle' })
        showToast("We couldn't find other places for this plan here.", {
          durationMs: 5000,
        })
        return false
      }
      recordQuestPlaces(nextQuest)
      localStorage.setItem(`quest_${nextQuest.id}`, JSON.stringify(nextQuest))
      const handEdited = readEditedQuest(quest.id)
      // A saved plan stays saved as what is on screen, so Saved (and a link
      // shared from there) never opens the plan this one replaced.
      const wasSaved = replaceSavedQuest(quest.id, nextQuest)
      if (wasSaved) track('saved_quest_redrawn', { source: 'shuffle' })
      // Under an open panel the new plan takes the place of the panel's step,
      // and the last plan, not the page they came from, is one step back.
      const came = { ...cameFrom, direct: direct && !onPanelStep() }
      const softMessage = shortfallMessage(
        nextQuest.stops.length,
        generationRequest.stop_count ?? nextQuest.stops.length,
        generationRequest.start_time ?? '',
      )
      openPlan(nextQuest, { request: generationRequest, softMessage, ...came }, true)
      // A new plan replaces this one on screen. Someone who had changed this
      // one by hand needs a way back to it.
      if (wasSaved) {
        showToast('New plan drawn. Saved has this one now.', {
          actionLabel: 'Undo',
          onAction: () => {
            replaceSavedQuest(nextQuest.id, wasSaved)
            openPlan(wasSaved, { request: generationRequest, ...came }, true)
          },
          durationMs: 8000,
        })
      } else if (handEdited) {
        showToast('New plan drawn.', {
          actionLabel: 'Back to my edit',
          onAction: () =>
            openPlan(handEdited, { request: generationRequest, ...came }, true),
          durationMs: 8000,
        })
      }
      return true
    } catch (err) {
      showDrawingFailed(err)
      return false
    }
  }

  const openChangePlan = () => {
    setRedrawError(null)
    setChangePlanOpen(true)
  }

  const closeChangePlan = () => {
    setChangePlanOpen(false)
    setRedrawError(null)
  }

  // The same area, drawn again for other answers. The quest on screen stays
  // one step back in the browser's history, so nothing is lost by looking.
  // `tapped` is the card's button that asked for it, when the sheet did not.
  const handlePlanChange = async (
    nextRequest: QuestGenerationRequest,
    changed: PlanChange[],
    tapped?: 'cheaper' | 'later',
  ): Promise<boolean> => {
    if (redrawing) return false
    if (!tapped) setRedrawing(true)
    setRedrawError(null)
    const run = ++redrawRun.current
    const here = pageEntry()
    try {
      const nextQuest = await generateQuest(nextRequest)
      if (run !== redrawRun.current || pageEntry() !== here || startedMeanwhile()) {
        return false
      }
      const wanted = nextRequest.stop_count ?? nextQuest.stops.length
      // An empty plan is no plan: stay on this one and say so in the sheet.
      if (nextQuest.stops.length === 0) {
        track('quest_plan_change_empty', {
          occasion: nextRequest.occasion,
          budget: nextRequest.cost_estimate,
        })
        const none =
          "We couldn't find places for that plan here. Try another time of day or budget."
        if (tapped) showToast(none, { durationMs: 6000 })
        else setRedrawError(none)
        return false
      }
      const saves = costsLess(nextQuest, quest)
      if (
        tapped === 'cheaper' &&
        (saves === false || samePlaces(nextQuest, quest))
      ) {
        track('quest_plan_kept', { choice: tapped })
        setCheapestId(quest.id)
        showToast("We couldn't find a cheaper plan here.", { durationMs: 5000 })
        return false
      }
      track('quest_plan_changed', {
        occasion: nextRequest.occasion,
        budget: nextRequest.cost_estimate,
        // Which answers changed, never the answers typed anywhere.
        changed: changed.join('+'),
        source: tapped ? 'card' : 'sheet',
        stops_requested: wanted,
        stop_count: nextQuest.stops.length,
      })
      recordQuestPlaces(nextQuest)
      localStorage.setItem(`quest_${nextQuest.id}`, JSON.stringify(nextQuest))
      // As for a shuffle: Saved keeps up with the plan on screen.
      const wasSaved = replaceSavedQuest(quest.id, nextQuest)
      if (wasSaved) track('saved_quest_redrawn', { source: 'plan_change' })
      setChangePlanOpen(false)
      const softMessage = shortfallMessage(
        nextQuest.stops.length,
        wanted,
        nextRequest.start_time ?? '',
      )
      openPlan(
        nextQuest,
        {
          request: nextRequest,
          softMessage,
          from: state?.from,
          fromLabel: state?.fromLabel,
        },
        onPanelStep(),
      )
      const fresh = changed.includes('occasion')
        ? `Here's your ${OCCASION_LABELS[nextRequest.occasion]} plan.`
        : tapped === 'cheaper' && saves
          ? "Here's a cheaper plan."
          : tapped === 'later'
            ? `This one starts at ${clockText(shownTimes(nextQuest.stops[0]).start)}.`
            : "Here's your new plan."
      showToast(wasSaved ? `${fresh} Saved has this one now.` : fresh, {
        actionLabel: 'Back to the last one',
        onAction: () => {
          if (wasSaved) replaceSavedQuest(nextQuest.id, wasSaved)
          navigate(onPanelStep() ? -2 : -1)
        },
        durationMs: 8000,
      })
      return true
    } catch (err) {
      if (run !== redrawRun.current) return false
      if (tapped) showDrawingFailed(err)
      else setRedrawError(drawingFailed(err))
      return false
    } finally {
      if (run === redrawRun.current) setRedrawing(false)
    }
  }

  // What the card offers: only on a plan drawn in this visit, which still has
  // its request, and not once it is under way.
  const cardRequest = !preview && !active && !choosingVersion ? generationRequest : null
  const cheaper =
    cardRequest &&
    cheapestId !== quest.id &&
    cheaperFields(new Date(), cardRequest, quest.total_cost_estimate)
  const later =
    cardRequest &&
    quest.stops.length > 0 &&
    laterFields(new Date(), cardRequest, shownTimes(quest.stops[0]).start)
  const cardChoices: PlanChoice[] = cardRequest
    ? [
        ...(cheaper ? (['cheaper'] as const) : []),
        ...(later ? (['later'] as const) : []),
        'shuffle',
        'more',
      ]
    : []

  const handleCardChoice = async (choice: PlanChoice) => {
    track('plan_card_tapped', { choice })
    if (choice === 'more') {
      openChangePlan()
      return
    }
    const working = {
      choice,
      text:
        choice === 'cheaper'
          ? 'Looking for a cheaper plan…'
          : choice === 'later' && later
            ? `Looking for a plan from ${clockText(later.start_time)}…`
            : 'Looking for other places…',
    }
    setCardWorking(working)
    // "Couldn't reach MoodyEat" is out of date once it tries again. A message
    // with a button stays: it may be the way back to the last plan.
    setToast((current) => (current?.actionLabel ? current : null))
    const opened =
      choice === 'cheaper' && cheaper
        ? await handlePlanChange({ ...generationRequest!, ...cheaper }, ['budget'], choice)
        : choice === 'later' && later
          ? await handlePlanChange({ ...generationRequest!, ...later }, ['when'], choice)
          : await handleShuffle()
    // Opening a plan clears it too (loadQuest). Cleared here first, the last
    // plan's buttons would come back for a moment.
    if (!opened) setCardWorking((now) => (now === working ? null : now))
  }

  const iosDevice = isIosDevice()
  const shareMenu = hasShareMenu()

  const closeSharePreview = () => {
    if (sharePreviewUrlRef.current) {
      URL.revokeObjectURL(sharePreviewUrlRef.current)
      sharePreviewUrlRef.current = null
    }
    setSharePreviewUrl(null)
  }

  // iOS only allows navigator.share() directly inside a tap, and rendering
  // the card takes a few seconds — so the image is rendered as soon as the
  // share sheet opens and the button enables once it is ready.
  const prepareIosShareImage = async () => {
    const titledQuest = { ...quest, title: title.trim() || quest.title }
    const key = iosShareImageKey(titledQuest)
    if (iosShareImageKeyRef.current === key && iosShareImage.status !== 'error') return
    iosShareImageKeyRef.current = key
    const isCurrent = () => iosShareImageKeyRef.current === key

    setIosShareImage({ status: 'preparing' })
    setShowShareCard(true)
    try {
      await nextPaint()

      const node = shareCardRef.current
      if (!node) throw new Error('Share card was not ready.')

      await waitForShareCardAssets(node)

      const fontEmbedCSS = await shareCardFontEmbedCss().catch(() => '')
      const canvas = await drawCard(node, shareCardCaptureOptions(fontEmbedCSS))
      const blob = await new Promise<Blob | null>((resolve) =>
        canvas.toBlob(resolve, 'image/png'),
      )
      if (!blob) throw new Error('Share card produced no image.')

      const file = new File([blob], makePngFileName(titledQuest.title), {
        type: 'image/png',
      })
      if (isCurrent()) setIosShareImage({ status: 'ready', file })
    } catch {
      if (isCurrent()) setIosShareImage({ status: 'error' })
    } finally {
      if (isCurrent()) setShowShareCard(false)
    }
  }

  const handleShare = () => {
    hintUsed('share')
    if (sharing) return
    setShareMenuOpen(true)
    if (iosDevice) {
      closeSharePreview()
      void prepareIosShareImage()
    }
  }

  const iosImagePreparing =
    iosDevice &&
    (iosShareImage.status === 'preparing' || iosShareImage.status === 'idle')

  /** Another way of sharing was chosen, or the panel closed: the link that
   * was being made for a row is no longer wanted. */
  const dropLink = () => {
    shareRun.current += 1
    setLinking(null)
  }

  const closeShareMenu = () => {
    dropLink()
    setShareMenuOpen(false)
    closeSharePreview()
  }

  const openSharePreview = (file: File) => {
    closeSharePreview()
    const url = URL.createObjectURL(file)
    sharePreviewUrlRef.current = url
    setSharePreviewUrl(url)
  }

  const handleIosShareImage = async () => {
    if (iosShareImage.status === 'preparing' || iosShareImage.status === 'idle') return

    const titledQuest = { ...quest, title: title.trim() || quest.title }

    if (iosShareImage.status === 'error') {
      const copied = await copyToClipboard(
        makeQuestTextSummary(titledQuest, await makeQuestShareUrl(titledQuest)),
      )
      track('quest_shared', {
        quest_id: titledQuest.id,
        share_method: 'clipboard_fallback',
      })
      closeShareMenu()
      showToast(noPictureText(copied))
      return
    }

    const { file } = iosShareImage

    // No file sharing here (some in-app browsers): show the image so it can
    // be saved with a long-press.
    if (!canShareFile(file)) {
      openSharePreview(file)
      track('share_image_preview_shown', {
        quest_id: titledQuest.id,
        reason: 'share_unsupported',
      })
      return
    }

    try {
      // Must stay the first await: Safari rejects share() once the tap that
      // triggered it is no longer the current user gesture.
      await navigator.share({ files: [file] })
      track('quest_shared', {
        quest_id: titledQuest.id,
        share_method: 'native_share',
      })
      closeShareMenu()
    } catch (err) {
      // The person closed the share sheet — leave the menu as it was.
      if (err instanceof DOMException && err.name === 'AbortError') return
      openSharePreview(file)
      track('share_image_preview_shown', {
        quest_id: titledQuest.id,
        reason: 'share_failed',
      })
    }
  }

  const handleShareWhatsApp = async () => {
    const whatsApp = whatsAppFromTap()
    const run = ++shareRun.current
    setLinking('whatsapp')
    const titledQuest = { ...quest, title: title.trim() || quest.title }
    const url = await makeQuestShareUrl(titledQuest)
    // Closed in the meantime: a change of mind. A window that is open already
    // still gets its message.
    const wanted = run === shareRun.current
    if (!wanted && !whatsApp.ownWindow) return
    if (wanted) setLinking(null)
    track('quest_shared', {
      quest_id: titledQuest.id,
      share_method: 'whatsapp',
    })
    whatsApp.send(`${withoutLinks(titledQuest.title)} — here's the plan 👇\n${url}`)
    // Left open when WhatsApp takes the page's place (see lib/whatsapp.ts).
    if (whatsApp.ownWindow && wanted) setShareMenuOpen(false)
  }

  // Making the link can take a few seconds. The row that was tapped says so,
  // and a panel closed in the meantime is taken as a change of mind.
  const linkFor = async (row: 'copy' | 'more') => {
    const run = ++shareRun.current
    setLinking(row)
    const titledQuest = { ...quest, title: title.trim() || quest.title }
    const url = await makeQuestShareUrl(titledQuest)
    if (run !== shareRun.current) return null
    setLinking(null)
    return { titledQuest, url }
  }

  const handleCopyShareLink = async () => {
    const link = await linkFor('copy')
    if (!link) return
    const copy = async () => {
      if (!(await copyToClipboard(link.url))) return false
      track('quest_shared', {
        quest_id: link.titledQuest.id,
        share_method: 'clipboard_fallback',
      })
      return true
    }
    const copied = await copy()
    closeShareMenu()
    if (copied) {
      showToast('Link copied.')
      return
    }
    // A browser only lets a page copy or share right after a tap, and the
    // link took longer than that. It is here now: one more tap does it.
    showToast('Your link is ready.', {
      actionLabel: 'Copy',
      onAction: async () => {
        if (await copy()) showToast('Link copied.')
        else window.prompt('Copy this link:', link.url)
      },
      durationMs: 12000,
    })
  }

  // The phone's own list of apps.
  const handleShareMore = async () => {
    const link = await linkFor('more')
    if (!link) return
    const open = async () => {
      await navigator.share({
        title: withoutLinks(link.titledQuest.title),
        url: link.url,
      })
      track('quest_shared', {
        quest_id: link.titledQuest.id,
        share_method: 'phone_menu',
      })
    }
    try {
      await open()
      closeShareMenu()
    } catch (err) {
      // They closed the phone's menu: ours is still there behind it.
      if (err instanceof DOMException && err.name === 'AbortError') return
      closeShareMenu()
      showToast('Your link is ready.', {
        actionLabel: 'Share',
        onAction: () => {
          open().catch(() => undefined)
        },
        durationMs: 12000,
      })
    }
  }

  // Only offered in a browser that has opened a creator's manage link.
  const handleAddToMyPage = async () => {
    const key = storedKey()
    if (!key || addingToPage) return
    dropLink()
    setAddingToPage(true)
    const titledQuest = { ...quest, title: title.trim() || quest.title }
    try {
      // Stored as any share is; the page then lists that link.
      const shortId = await storeQuestForShare(titledQuest)
      const { added, page } = await addMyQuest(key, shortId)
      track('creator_quest_added', {
        source: 'share_sheet',
        result: added ? 'added' : 'already',
      })
      closeShareMenu()
      showToast(added ? 'Added to your page.' : "It's already on your page.", {
        actionLabel: 'View',
        onAction: () => navigate(`/by/${page.handle}`),
        durationMs: 6000,
      })
    } catch (err) {
      track('creator_quest_added', { source: 'share_sheet', result: 'failed' })
      // A replaced key is no use any more: stop offering the button.
      if (isDeadKey(err)) forgetKeys()
      closeShareMenu()
      showToast(
        err instanceof CreatorError
          ? err.message
          : "Couldn't add it to your page. Try again.",
        { durationMs: 6000 },
      )
    } finally {
      setAddingToPage(false)
    }
  }

  const handleDownloadShareImage = async () => {
    dropLink()
    if (iosDevice) return handleIosShareImage()
    if (sharing) return

    const titledQuest = { ...quest, title: title.trim() || quest.title }
    const shareUrl = await makeQuestShareUrl(titledQuest)
    setSharing(true)
    setShowShareCard(true)

    try {
      await nextPaint()

      const node = shareCardRef.current
      if (!node) throw new Error('Share card was not ready.')

      await waitForShareCardAssets(node)

      // Fall back to '' (system serif) rather than failing the whole export.
      const fontEmbedCSS = await shareCardFontEmbedCss().catch(() => '')
      const canvas = await drawCard(node, shareCardCaptureOptions(fontEmbedCSS))
      const dataUrl = canvas.toDataURL('image/png')
      const fileName = makePngFileName(titledQuest.title)
      setShowShareCard(false)

      downloadPng(dataUrl, fileName)
      track('quest_shared', {
        quest_id: titledQuest.id,
        share_method: 'download',
      })
      setShareMenuOpen(false)
      showToast('Picture saved.')
    } catch {
      const copied = await copyToClipboard(
        makeQuestTextSummary(titledQuest, shareUrl),
      )
      track('quest_shared', {
        quest_id: titledQuest.id,
        share_method: 'clipboard_fallback',
      })
      setShareMenuOpen(false)
      showToast(noPictureText(copied))
    } finally {
      setShowShareCard(false)
      setSharing(false)
    }
  }

  const handleStart = () => {
    if (choosingVersion) {
      pointToOwnVersion()
      return
    }
    if (active) {
      const ended = readActiveQuest()
      clearActiveQuest()
      setActiveQuestId(null)
      setCompletedStopIndexes([])
      track('quest_stopped', { quest_id: quest.id })
      // One tap ends it, so one tap brings it back, ticks and all.
      showToast('Quest stopped.', {
        ...(ended ? { actionLabel: 'Undo', resume: ended } : {}),
        durationMs: 8000,
      })
      return
    }
    const titledQuest = { ...quest, title: title.trim() || quest.title }
    localStorage.setItem(`quest_${titledQuest.id}`, JSON.stringify(titledQuest))
    writeActiveQuest(titledQuest, [])
    setActiveQuestId(titledQuest.id)
    setCompletedStopIndexes([])
    track('quest_started', { quest_id: titledQuest.id })
    showToast('Quest started.')
  }

  /** Carry on with the quest that was just stopped. */
  const resumeQuest = (ended: ActiveQuest) => {
    if (ended.id !== quest.id || readActiveQuest()) return
    // Ticks go by position, so they only hold while the stops are the same.
    const ticks = samePlan(ended, quest) ? (ended.completedStopIndexes ?? []) : []
    const titledQuest = { ...quest, title: title.trim() || quest.title }
    localStorage.setItem(
      ACTIVE_QUEST_KEY,
      JSON.stringify({
        ...titledQuest,
        started_at: ended.started_at,
        completedStopIndexes: ticks,
      }),
    )
    setActiveQuestId(quest.id)
    setCompletedStopIndexes(ticks)
    track('quest_stop_undone', { quest_id: quest.id })
  }

  const handleToggleStopComplete = (index: number) => {
    if (!active) return
    const titledQuest = { ...quest, title: title.trim() || quest.title }
    setCompletedStopIndexes((current) => {
      const next = current.includes(index)
        ? current.filter((item) => item !== index)
        : [...current, index].sort((a, b) => a - b)
      writeActiveQuest(titledQuest, next)
      return next
    })
  }

  // Sends the rating and note of a memory the person chose to send, and tells
  // them how it went. `visit` is what the quest looked like when it was saved,
  // with its own feedback id: a retry sends the same payload again, so it can
  // never make a second entry. The request goes on if the page is left.
  const sendVisit = (payload: Record<string, unknown>) => {
    let mine = 0
    void sendVisitFeedback({
      payload,
      send: sendFeedback,
      report: (status: VisitSendStatus) => {
        if (status.kind === 'confirmed') {
          track('quest_visit_feedback', {
            quest_id: String(payload.quest_id),
            rating: Number(payload.rating),
            with_note: String(payload.message ?? '').trim().length > 0,
          })
        }
        if (!mounted.current) return
        if (status.kind === 'sending') {
          mine = showToast('Memory saved. Sending your rating...', {
            sticky: true,
          })
          return
        }
        if (status.kind === 'confirmed') {
          // The thanks can be missed, so something newer stays. A failure
          // cannot: they would believe we have it.
          if (toastSeq.current !== mine) return
          showToast("Memory saved. Rating received, thanks!", {
            actionLabel: 'Go to memory →',
            onAction: () => navigate('/journal'),
            durationMs: 6000,
          })
        } else {
          showToast("Memory saved, but your rating didn't reach us.", {
            actionLabel: 'Try again',
            onAction: status.retry,
            durationMs: 10000,
          })
        }
      },
    })
  }

  const handleSaveMemory = (entry: JournalEntry, alsoSend: boolean) => {
    if (!addEntry(alsoSend ? { ...entry, sentToTeam: true } : entry)) {
      showToast('Could not save memory. Try fewer photos.')
      return
    }
    const activeQuest = readActiveQuest()
    if (activeQuest?.id === quest.id) {
      localStorage.removeItem(ACTIVE_QUEST_KEY)
      localStorage.removeItem(LEGACY_ACTIVE_QUEST_KEY)
    }
    track('quest_completed', { quest_id: quest.id })
    track('journal_entry_created', { had_photo: entry.photos.length > 0 })
    setActiveQuestId(null)
    setCompletedStopIndexes([])
    setJournalOpen(false)
    setSharePrompt(true)
    if (alsoSend) {
      sendVisit(
        visitFeedbackPayload(quest, {
          feedbackId: newFeedbackId(),
          rating: entry.rating,
          note: entry.note,
        }),
      )
      return
    }
    showToast('Memory saved.', {
      actionLabel: 'Go to memory →',
      onAction: () => navigate('/journal'),
      durationMs: 6000,
    })
  }

  // "Today", "Tomorrow" or "Thu 3 Dec"; nothing on quests without a day.
  const dayLabel = questDayLabel(quest.outing_date, new Date())
  const dayNote = specialDayNote(quest, new Date())
  const intro = introParts(quest)
  const line = planLine(quest, new Date(), active)

  return (
    // The key starts the page afresh when a new plan takes the place of this one.
    <main
      key={quest.id}
      className={`qp-page qp-page--bar${fromGift ? ' qp-page--gift' : ''}`}
    >
      {backBar}
      <div className="qp-inner">
        <div className="qp-back">
          <Link
            to={backTo}
            state={backLinkState}
            onClick={handleBack('pill')}
            className="qp-back-link"
            aria-label={`Back to ${backLabel.toLowerCase()}`}
          >
            <svg
              className="qp-back-icon"
              width="16"
              height="16"
              viewBox="0 0 24 24"
              fill="none"
              aria-hidden
            >
              <path
                d="M15 6l-6 6 6 6"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
            <span>Back to {backLabel}</span>
          </Link>
        </div>

        <header className="qp-header">
          {/* The wrapper holds a hidden copy of the title, which gives the box
              its height: a long title goes onto a second line. */}
          <div className="qp-title" data-title={title}>
            <textarea
              ref={setTitleEl}
              className="qp-title-input"
              rows={1}
              value={title}
              onChange={(e) => setTitle(e.target.value.replace(/\s*\n\s*/g, ' '))}
              onKeyDown={(e) => {
                if (e.key !== 'Enter' || e.nativeEvent.isComposing) return
                e.preventDefault()
                // "Done" on a phone's keyboard puts the keyboard away.
                if (onTouchScreen()) e.currentTarget.blur()
              }}
              enterKeyHint="done"
              aria-label="Quest title"
              maxLength={80}
            />
          </div>
          <div className="qp-header-chips">
            <span className="qp-facts">
              {dayLabel && (
                <span className="qp-chip qp-chip--day" title="The day this plan is for">
                  {dayLabel}
                </span>
              )}
              <span className="qp-chip">{lengthText(quest)}</span>
              {/* On a phone the line has room for one price: the estimate. */}
              {!fromGift && (
                <span
                  className={`qp-chip${totalEstimateLabel ? ' qp-chip--tier' : ''}`}
                >
                  {budgetLabel(quest)}
                </span>
              )}
              {!fromGift && totalEstimateLabel && (
                <span className="qp-chip" title="Estimated spend per person">
                  {totalEstimateLabel}/person
                </span>
              )}
              <span className="qp-chip qp-chip--occasion">{quest.occasion}</span>
            </span>
          </div>
        </header>

        {choosingVersion && (
          <section className="qp-own-version" aria-label="Your edited version">
            <p>
              You changed this quest in this browser. This link still shows it as
              it was shared.
            </p>
            <div className="qp-own-version-actions">
              <button
                type="button"
                className="qp-own-version-open"
                onClick={openOwnVersion}
              >
                Open my edited version
              </button>
              {/* Not while theirs is in progress: its ticks are by position. */}
              {activeQuestId !== quest.id && (
                <button
                  type="button"
                  className="qp-own-version-replace"
                  onClick={replaceOwnVersion}
                >
                  Replace mine with this one
                </button>
              )}
            </div>
          </section>
        )}

        {createdBanner && (
          <div className="qp-create-banner" role="status" aria-live="polite">
            <button
              type="button"
              className="qp-create-banner-close"
              aria-label="Dismiss"
              onClick={() => setCreatedBanner(false)}
            >
              ×
            </button>
            <span className="qp-create-banner-icon" aria-hidden>
              ✦
            </span>
            <span className="qp-create-banner-shimmer" aria-hidden />
            <div className="qp-create-banner-text">
              <span className="qp-create-banner-eyebrow">New quest created</span>
              <span className="qp-create-banner-title">
                Your custom plan is ready to go.
              </span>
            </div>
          </div>
        )}

        {quest.created_by && (
          <p className="qp-byline">
            <span aria-hidden>✦</span> made by {quest.created_by}
          </p>
        )}
        {intro.words && <QuestIntro key={quest.id} text={intro.words} />}
        {line && (cardChoices.length > 0 || (quest.narrative && !intro.words)) && (
          <PlanCard
            mood={quest.occasion}
            line={line}
            choices={cardChoices}
            working={cardRequest && cardWorking}
            onChoose={handleCardChoice}
          />
        )}
        {intro.note && (
          <p className="qp-soft-note">
            <span aria-hidden>🔍</span> {intro.note}
          </p>
        )}
        {daysNotice && (
          <p
            className={`qp-closed-note${daysNotice.today ? ' qp-closed-note--today' : ''}`}
            role="note"
          >
            <strong>{daysNotice.headline}</strong> {daysNotice.detail}
          </p>
        )}
        {quest.weather_note && (
          <p className="qp-soft-note">
            <span aria-hidden>🌧️</span> {quest.weather_note}
          </p>
        )}
        {quest.start_note && (
          <p className="qp-soft-note">
            <span aria-hidden>🕒</span> {quest.start_note}
          </p>
        )}
        {dayNote && (
          <p className="qp-soft-note">
            <span aria-hidden>📞</span> {dayNote}
          </p>
        )}
        {questNotice && <p className="qp-soft-note">{questNotice}</p>}

        <QuestCard
          quest={quest}
          onQuestChange={handleQuestChange}
          active={active}
          completedStopIndexes={completedStopIndexes}
          onToggleStopComplete={handleToggleStopComplete}
          onMarkDone={() => setJournalOpen(true)}
          readOnly={readOnly || choosingVersion}
          onLockedSwap={() => {
            if (choosingVersion) {
              pointToOwnVersion()
              return
            }
            if (active) {
              showToast("Stops can't change while this quest is in progress.", {
                durationMs: 4000,
              })
              return
            }
            showToast('Save this quest to swap stops.', {
              actionLabel: 'Save',
              onAction: handleSave,
              durationMs: 5000,
            })
          }}
          onStopRemoved={handleStopRemoved}
          onSwapSheetChange={setSwapSheetOpen}
          hint={hint}
          onHintDismiss={dismissHint}
          onHintUsed={hintUsed}
        />

        {canVote && (
          <button
            type="button"
            className="vote-ask"
            aria-haspopup="dialog"
            onClick={() => {
              track('vote_ask_tapped', { ready_made: preview })
              setVotingOpen(true)
            }}
          >
            Can't agree? <b>Let them choose</b>
          </button>
        )}

        {canWrap && (
          <GiftPlanStrip
            paper={defaultPaper(quest, new Date())}
            onClick={(event) => gift.open('plan', event.currentTarget)}
          />
        )}

        {/* People are not asked to rate a plan they built themselves; their
            friends, opening it from the share link, are. */}
        {(quest.origin !== 'custom' || shortId) && (
          <QuestFeedback key={`rate-${quest.id}`} quest={quest} />
        )}

        {/* On every shared link, not only ones with a creator's words: the
            title can be edited on any quest, and anyone can store one. */}
        {shortId && (
          <p className="qp-report">
            <button
              type="button"
              className="qp-report-button"
              data-report-open="quest"
              onClick={() => {
                track('quest_report_tapped', { short_id: shortId })
                setReportOpen(true)
              }}
            >
              Report this quest
            </button>
          </p>
        )}

        {reportOpen && shortId && (
          <ReportSheet
            kind="quest"
            target={shortId}
            onClose={() => setReportOpen(false)}
          />
        )}

        <div className="qp-bottom-bar">
          <button
            type="button"
            className={`qp-action-btn qp-action-btn--save${savedToCollection && !choosingVersion ? ' qp-action-btn--saved' : ''}`}
            onClick={handleSave}
          >
            {justSaved
              ? '✓ Saved'
              : savedToCollection && !choosingVersion
                ? 'Saved ✓'
                : 'Save'}
          </button>
          <button
            ref={shareButtonRef}
            type="button"
            className="qp-action-btn qp-action-btn--share"
            onClick={
              barWraps
                ? (event) => gift.open('bar', event.currentTarget)
                : handleShare
            }
            disabled={sharing}
            aria-busy={sharing}
          >
            {sharing ? (
              <>
                <span className="qp-action-spinner" aria-hidden />
                Sharing...
              </>
            ) : barWraps ? (
              'Wrap it'
            ) : (
              '↑ Share'
            )}
          </button>
          {/* Hangs off the bar itself: Share is its middle button. */}
          {hint === 'share' && !barWraps && (
            <CoachMark
              placement="above"
              title="Worth passing on?"
              onDismiss={() => dismissHint('share')}
            >
              Share sends this plan as a link or a story card.
            </CoachMark>
          )}
          <button
            type="button"
            className={`qp-action-btn qp-action-btn--start${active ? ' qp-action-btn--started' : ''}`}
            onClick={handleStart}
          >
            {active ? '✓ In progress' : '▶ Start'}
          </button>
        </div>

        {journalOpen && (
          <JournalSheet
            quest={{ ...quest, title: title.trim() || quest.title }}
            onSave={handleSaveMemory}
            onCancel={() => setJournalOpen(false)}
          />
        )}

        {changePlanOpen && generationRequest && (
          <ChangePlanSheet
            request={generationRequest}
            busy={redrawing}
            error={redrawError}
            onSubmit={handlePlanChange}
            onClose={closeChangePlan}
          />
        )}

        {gift.opened && (
          <WrapSheet
            quest={{ ...quest, title: title.trim() || quest.title }}
            opener={gift.opened.opener}
            onClose={gift.close}
            onSent={(message) => {
              gift.close()
              showToast(message)
            }}
          />
        )}

        {votingOpen && (
          <VoteSheet
            quest={{ ...quest, title: title.trim() || quest.title }}
            request={generationRequest}
            onClose={() => setVotingOpen(false)}
            onMade={(code, sent) =>
              // It takes the panel's step in the history: Back from the vote
              // is this plan.
              navigate(`/v/${code}`, { replace: onPanelStep(), state: { sent } })
            }
          />
        )}

        {shareMenuOpen && (
          <div className="qp-share-overlay" role="presentation">
            <button
              type="button"
              className="qp-share-backdrop"
              aria-label="Close share options"
              onClick={() => {
                if (!sharing) closeShareMenu()
              }}
            />
            <section
              className="qp-share-sheet"
              role="dialog"
              aria-modal="true"
              aria-labelledby="qp-share-title"
            >
              <SheetHandle
                className="qp-share-sheet-handle"
                onClose={() => {
                  if (!sharing) closeShareMenu()
                }}
              />
              <SheetClose onClose={closeShareMenu} disabled={sharing} />
              <div className="qp-share-sheet-header">
                <p className="qp-share-eyebrow">Share quest</p>
                <h2 id="qp-share-title">
                  {sharePreviewUrl ? 'Save the story card' : 'Choose what to send'}
                </h2>
                <p>
                  {sharePreviewUrl
                    ? 'Touch and hold the image, then choose Save to Photos.'
                    : iosDevice
                      ? 'Send the link, or share the plan as a picture.'
                      : 'Send the link, or save the plan as a picture.'}
                </p>
              </div>
              {sharePreviewUrl ? (
                <div className="qp-share-preview">
                  <img
                    className="qp-share-preview-img"
                    src={sharePreviewUrl}
                    alt={`Story card for ${title.trim() || quest.title}`}
                  />
                </div>
              ) : (
                <div className="qp-share-actions">
                  <button
                    type="button"
                    className="qp-share-option"
                    onClick={handleShareWhatsApp}
                    disabled={sharing || linking === 'whatsapp'}
                    aria-busy={linking === 'whatsapp'}
                  >
                    <span className="qp-share-option-icon qp-share-option-icon--wa">
                      <ChatIcon />
                    </span>
                    <span>
                      <span className="qp-share-option-title">
                        {linking === 'whatsapp' ? 'Getting the link...' : 'Share on WhatsApp'}
                      </span>
                      <span className="qp-share-option-subtitle">
                        Send the plan straight to the group.
                      </span>
                    </span>
                    {linking === 'whatsapp' && (
                      <span className="qp-action-spinner" aria-hidden />
                    )}
                  </button>
                  <button
                    type="button"
                    className="qp-share-option"
                    onClick={() => {
                      closeShareMenu()
                      gift.open('share', shareButtonRef.current)
                    }}
                    disabled={sharing}
                  >
                    <span className="qp-share-option-icon">
                      <GiftIcon />
                    </span>
                    <span>
                      <span className="qp-share-option-title">
                        Wrap it as a gift
                      </span>
                      <span className="qp-share-option-subtitle">
                        They unwrap it on their phone.
                      </span>
                    </span>
                  </button>
                  {shareMenu && (
                    <button
                      type="button"
                      className="qp-share-option"
                      onClick={handleShareMore}
                      disabled={sharing || linking !== null}
                      aria-busy={linking === 'more'}
                    >
                      <span className="qp-share-option-icon">
                        <MoreIcon />
                      </span>
                      <span>
                        <span className="qp-share-option-title">
                          {linking === 'more' ? 'Getting the link...' : 'More apps'}
                        </span>
                        <span className="qp-share-option-subtitle">
                          Instagram, Messages and others.
                        </span>
                      </span>
                      {linking === 'more' && (
                        <span className="qp-action-spinner" aria-hidden />
                      )}
                    </button>
                  )}
                  <button
                    type="button"
                    className="qp-share-option"
                    onClick={handleDownloadShareImage}
                    disabled={sharing || iosImagePreparing}
                  >
                    <span className="qp-share-option-icon">
                      <PictureIcon />
                    </span>
                    <span>
                      <span className="qp-share-option-title">
                        {iosDevice
                          ? iosImagePreparing
                            ? 'Making the picture...'
                            : 'Save or share a picture'
                          : sharing
                            ? 'Making the picture...'
                            : 'Save a picture'}
                      </span>
                      <span className="qp-share-option-subtitle">
                        The plan as a story card.
                      </span>
                    </span>
                    {(sharing || iosImagePreparing) && (
                      <span className="qp-action-spinner" aria-hidden />
                    )}
                  </button>
                  <button
                    type="button"
                    className="qp-share-option"
                    onClick={handleCopyShareLink}
                    disabled={sharing || linking !== null}
                    aria-busy={linking === 'copy'}
                  >
                    <span className="qp-share-option-icon">
                      <LinkIcon />
                    </span>
                    <span>
                      <span className="qp-share-option-title">
                        {linking === 'copy' ? 'Getting the link...' : 'Copy link'}
                      </span>
                      <span className="qp-share-option-subtitle">
                        Paste it in any chat.
                      </span>
                    </span>
                    {linking === 'copy' && (
                      <span className="qp-action-spinner" aria-hidden />
                    )}
                  </button>
                  {storedKey() && (
                    <button
                      type="button"
                      className="qp-share-option"
                      onClick={handleAddToMyPage}
                      disabled={sharing || addingToPage}
                      aria-busy={addingToPage}
                    >
                      <span className="qp-share-option-icon" aria-hidden>
                        ✦
                      </span>
                      <span>
                        <span className="qp-share-option-title">
                          {addingToPage ? 'Adding...' : 'Add to my page'}
                        </span>
                        <span className="qp-share-option-subtitle">
                          List it publicly on your creator page.
                        </span>
                      </span>
                    </button>
                  )}
                </div>
              )}
              <p className="qp-share-rules">
                By sharing, you agree to our{' '}
                <Link
                  to="/terms#sharing-rules"
                  onClick={(e) => {
                    // Terms takes this panel's history step, not a new one.
                    // A new-tab click is left to the browser.
                    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
                    e.preventDefault()
                    navigate('/terms#sharing-rules', { replace: onPanelStep() })
                  }}
                >
                  rules for shared quests
                </Link>.
              </p>
              <button
                type="button"
                className="qp-share-cancel"
                onClick={sharePreviewUrl ? closeSharePreview : closeShareMenu}
                disabled={sharing}
              >
                {sharePreviewUrl ? 'Back' : 'Cancel'}
              </button>
            </section>
          </div>
        )}

        {showShareCard && (
          <div className="share-card-stage">
            <ShareableQuestCard
              ref={shareCardRef}
              quest={{ ...quest, title: title.trim() || quest.title }}
            />
          </div>
        )}
      </div>

      {toast && (
        <div
          // A new message gets a new element, so its button can take focus.
          key={toast.message}
          className={`saved-toast${toast.actionLabel ? ' saved-toast--action' : ''}`}
          role="status"
          aria-live="polite"
        >
          <span className="saved-toast-msg">{toast.message}</span>
          {toast.actionLabel && (toast.onAction || toast.undo || toast.resume) && (
            <button
              type="button"
              className="saved-toast-action"
              autoFocus={toast.focusAction}
              // The toast stays for as long as the keyboard is on its button.
              onFocus={() => {
                if (toastTimer.current) window.clearTimeout(toastTimer.current)
              }}
              onBlur={() => hideToastAfter(toast.durationMs)}
              onClick={() => {
                setToast(null)
                // Undo is run from here, not stored on the toast, so that it
                // sees the quest as it is now (saved since, for instance).
                if (toast.undo) applyUndo(toast.undo)
                else if (toast.resume) resumeQuest(toast.resume)
                else toast.onAction?.()
              }}
            >
              {toast.actionLabel}
            </button>
          )}
        </div>
      )}
    </main>
  )
}
