import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App'
import { AppErrorBoundary } from './components/common/AppErrorBoundary'
import { installAudioUnlock } from './services/audioContext'
import { registerServiceWorker } from './pwa/registerServiceWorker'

// Unlock Web Audio on the very first gesture so the voice orb can meter and play
// without the browser's "AudioContext was not allowed to start" warning.
installAudioUnlock()

declare global {
  interface Window {
    __INFOTRUST_MOUNTED__?: boolean
    __INFOTRUST_BOOT_FAIL__?: (reason: string) => void
  }
}

// A stale chunk reference (e.g. after a deployment) should recover with one fresh reload,
// not a blank page. The session flag prevents reload loops.
window.addEventListener('vite:preloadError', (event) => {
  const key = 'infotrust:preload-reload'
  try {
    if (sessionStorage.getItem(key)) return
    sessionStorage.setItem(key, '1')
  } catch {
    return
  }
  event.preventDefault()
  window.location.reload()
})

const rootElement = document.getElementById('root')
if (!rootElement) {
  throw new Error('infoTrust root element is missing')
}

try {
  createRoot(rootElement).render(
    <StrictMode>
      <AppErrorBoundary scope="app">
        <App />
      </AppErrorBoundary>
    </StrictMode>,
  )
  window.__INFOTRUST_MOUNTED__ = true
  // Allow another one-shot recovery only after this build has run stably.
  window.setTimeout(() => {
    try {
      sessionStorage.removeItem('infotrust:preload-reload')
    } catch {
      // sessionStorage unavailable
    }
  }, 30_000)
} catch (error) {
  window.__INFOTRUST_BOOT_FAIL__?.(error instanceof Error ? error.name : 'render-failed')
}

registerServiceWorker()
