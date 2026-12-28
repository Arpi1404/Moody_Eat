import { Suspense, lazy, useLayoutEffect, useRef } from 'react'
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigationType,
} from 'react-router-dom'
import { startsAtTop } from './lib/backMode'
import { isGiftPath } from './lib/gift'
import { pageShown } from './lib/panelHistory'
import Landing from './pages/Landing'
import { HomePage } from './pages/HomePage'
import { CreateQuestPage } from './pages/CreateQuestPage'
import { CreatorPage } from './pages/CreatorPage'
import { GiftPage } from './pages/GiftPage'
import { ManagePage } from './pages/ManagePage'
import { PlanPage } from './pages/PlanPage'
import { QuestPage } from './pages/QuestPage'
import { ResultsPage } from './pages/ResultsPage'
import { SavedQuestsPage } from './pages/SavedQuestsPage'
import { JournalPage } from './pages/JournalPage'
import { NewYearsEvePage } from './pages/NewYearsEvePage'
import { PrivacyPage, TermsPage } from './pages/LegalPage'
import { VotePage } from './pages/VotePage'

// The team's feedback inbox: visitors never need its code.
const InboxPage = lazy(() =>
  import('./pages/InboxPage').then((m) => ({ default: m.InboxPage })),
)

// Dev-only share-card design harness; dead-code-eliminated from prod builds.
const ShareCardDevPreview = import.meta.env.DEV
  ? lazy(() =>
      import('./pages/ShareCardDevPreview').then((m) => ({
        default: m.ShareCardDevPreview,
      })),
    )
  : null

// Dev-only Instagram asset factory (curated quests → story/feed PNGs).
const MarketingCardsPage = import.meta.env.DEV
  ? lazy(() =>
      import('./pages/MarketingCardsPage').then((m) => ({
        default: m.MarketingCardsPage,
      })),
    )
  : null
import { BottomNav } from './components/BottomNav'
import { Footer } from './components/Footer'
import { SeasonDecor } from './components/SeasonDecor'
import { TopNav } from './components/TopNav'
import './App.css'

const HIDE_TOPNAV_PREFIXES = ['/landing', '/nye', '/v/', '/dev/']
// Pages with a fixed bar of their own at the bottom: the nav would sit on it.
const HIDE_BOTTOMNAV_PREFIXES = ['/create', '/quest/', '/q/', '/v/', '/landing', '/nye', '/dev/']
const HIDE_FOOTER_PREFIXES = ['/landing', '/nye', '/quest/', '/q/', '/v/', '/dev/']

// A page reached by a link starts at the top. Without this the new page opens
// at the scroll position of the one before it. Only the path counts: a query
// or a state-only change stays where it is. Back and Forward (POP) are left to
// the browser and to the home page's own restore. Rendered before everything
// else so its layout effect runs before any page's own. One quest page
// becoming another is the page redrawing itself in place, so it keeps its
// scroll position (a new plan goes to the top by itself: openPlan there).
function ScrollToTop() {
  const { key, pathname } = useLocation()
  const navigationType = useNavigationType()
  const previous = useRef(pathname)
  useLayoutEffect(() => pageShown(key), [key])
  useLayoutEffect(() => {
    const from = previous.current
    previous.current = pathname
    if (navigationType !== 'POP' && startsAtTop(from, pathname)) {
      window.scrollTo(0, 0)
    }
    // Only the path matters; the navigation type is read as it was then.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname])
  return null
}

function TopNavGate() {
  const { pathname } = useLocation()
  const hide =
    isGiftPath(pathname) || HIDE_TOPNAV_PREFIXES.some((p) => pathname.startsWith(p))
  if (hide) return null
  return <TopNav />
}

function BottomNavGate() {
  const { pathname } = useLocation()
  const hide =
    isGiftPath(pathname) || HIDE_BOTTOMNAV_PREFIXES.some((p) => pathname.startsWith(p))
  if (hide) return null
  return <BottomNav />
}

function FooterGate() {
  const { pathname } = useLocation()
  const hide =
    isGiftPath(pathname) || HIDE_FOOTER_PREFIXES.some((p) => pathname.startsWith(p))
  if (hide) return null
  return <Footer />
}

function App() {
  return (
    <BrowserRouter>
      <ScrollToTop />
      <TopNavGate />
      <SeasonDecor />
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route path="/create" element={<CreateQuestPage />} />
        <Route path="/landing" element={<Landing />} />
        <Route path="/login" element={<HomePage />} />
        <Route path="/plan" element={<PlanPage />} />
        <Route path="/results" element={<ResultsPage />} />
        <Route path="/saved" element={<SavedQuestsPage />} />
        <Route path="/journal" element={<JournalPage />} />
        <Route path="/quest/preview/:id" element={<QuestPage preview />} />
        <Route path="/quest/:id" element={<QuestPage />} />
        {/* Short share links — quest fetched from the server-side store. */}
        <Route path="/q/:shortId" element={<QuestPage />} />
        {/* A plan wrapped as a present, and the one anyone can unwrap. */}
        <Route path="/g/:shortId" element={<GiftPage />} />
        <Route path="/gift" element={<GiftPage />} />
        {/* A group choosing between two or three plans. */}
        <Route path="/v/:code" element={<VotePage />} />
        {/* Creator pages: the public list, and the owner's view of it. */}
        <Route path="/by/:handle" element={<CreatorPage />} />
        <Route path="/manage" element={<ManagePage />} />
        <Route
          path="/inbox"
          element={
            <Suspense fallback={null}>
              <InboxPage />
            </Suspense>
          }
        />
        <Route path="/privacy" element={<PrivacyPage />} />
        <Route path="/terms" element={<TermsPage />} />
        <Route path="/nye" element={<NewYearsEvePage />} />
        <Route path="/explore" element={<Navigate to="/plan" replace />} />
        {ShareCardDevPreview && (
          <Route
            path="/dev/share-card"
            element={
              <Suspense fallback={null}>
                <ShareCardDevPreview />
              </Suspense>
            }
          />
        )}
        {MarketingCardsPage && (
          <Route
            path="/dev/marketing-cards"
            element={
              <Suspense fallback={null}>
                <MarketingCardsPage />
              </Suspense>
            }
          />
        )}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      <FooterGate />
      <BottomNavGate />
    </BrowserRouter>
  )
}

export default App
