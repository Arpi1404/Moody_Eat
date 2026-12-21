import { type ReactNode, Suspense, lazy } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { HomePage } from './pages/HomePage'
import { ChoosePlanPage } from './pages/ChoosePlanPage'
import { CreateQuestPage } from './pages/CreateQuestPage'
import { CreatorPage } from './pages/CreatorPage'
import { ManagePage } from './pages/ManagePage'
import { QuestPage } from './pages/QuestPage'
import { SavedQuestsPage } from './pages/SavedQuestsPage'
import { JournalPage } from './pages/JournalPage'
import { PrivacyPage, TermsPage } from './pages/LegalPage'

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
import { ErrorBoundary } from './components/ErrorBoundary'
import { BottomNav } from './components/BottomNav'
import { Footer } from './components/Footer'
import { TopNav } from './components/TopNav'
import './App.css'

const HIDE_TOPNAV_PREFIXES = ['/dev/']
// Pages with a fixed bar of their own at the bottom: the nav would sit on it.
const HIDE_BOTTOMNAV_PREFIXES = ['/create', '/quest/', '/q/', '/dev/']
const HIDE_FOOTER_PREFIXES = ['/quest/', '/q/', '/dev/']

function TopNavGate() {
  const { pathname } = useLocation()
  const hide = HIDE_TOPNAV_PREFIXES.some((p) => pathname.startsWith(p))
  if (hide) return null
  return <TopNav />
}

function BottomNavGate() {
  const { pathname } = useLocation()
  const hide = HIDE_BOTTOMNAV_PREFIXES.some((p) => pathname.startsWith(p))
  if (hide) return null
  return <BottomNav />
}

function FooterGate() {
  const { pathname } = useLocation()
  const hide = HIDE_FOOTER_PREFIXES.some((p) => pathname.startsWith(p))
  if (hide) return null
  return <Footer />
}

function PageBoundary({ children }: { children: ReactNode }) {
  const { pathname } = useLocation()
  return <ErrorBoundary resetKey={pathname}>{children}</ErrorBoundary>
}

function App() {
  return (
    <BrowserRouter>
      <TopNavGate />
      <PageBoundary>
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route path="/choose" element={<ChoosePlanPage />} />
        <Route path="/create" element={<CreateQuestPage />} />
        <Route path="/saved" element={<SavedQuestsPage />} />
        <Route path="/journal" element={<JournalPage />} />
        <Route path="/quest/preview/:id" element={<QuestPage preview />} />
        <Route path="/quest/:id" element={<QuestPage />} />
        {/* Short share links — quest fetched from the server-side store. */}
        <Route path="/q/:shortId" element={<QuestPage />} />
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
        {/* Also the old /landing, /login, /plan, /results and /explore, from
            before the app was MoodyEat. */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      </PageBoundary>
      <FooterGate />
      <BottomNavGate />
    </BrowserRouter>
  )
}

export default App
