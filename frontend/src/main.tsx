import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { applySeason } from './lib/season'

// Before the first render, so the seasonal look never flashes in.
applySeason()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <div className="tp-root">
      <App />
    </div>
  </StrictMode>,
)

// The page shown when there is no signal (public/sw.js). Built site only: on
// localhost it would stay behind and answer for the dev server.
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => undefined)
  })
}

// Chrome on Android would offer to install the site in a bar of its own along
// the bottom of the screen, where "Build my quest" and a quest's buttons are.
// Installing stays in the browser's menu. The guide pages do the same.
window.addEventListener('beforeinstallprompt', (event) => event.preventDefault())
