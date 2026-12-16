// The service worker is registered only in a production build (the dev server would serve stale modules from it).
// It keeps the app shell, never an /api answer (public/sw.js). The browser's "install" offer is kept so the profile
// screen can show its own button for it.
type Prompt = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: string }> }
let offer: Prompt | null = null
const watchers = new Set<() => void>()

export function registerPwa() {
  if (typeof window === 'undefined') return
  window.addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); offer = e as Prompt; watchers.forEach((f) => f()) })
  window.addEventListener('appinstalled', () => { offer = null; watchers.forEach((f) => f()) })
  if (!import.meta.env.PROD || !('serviceWorker' in navigator)) return
  window.addEventListener('load', () => { navigator.serviceWorker.register('/sw.js').catch(() => { /* the app works without it */ }) })
}
export const canInstall = () => !!offer
export const onInstallChange = (f: () => void) => { watchers.add(f); return () => { watchers.delete(f) } }
export async function install() {
  if (!offer) return
  await offer.prompt()
  await offer.userChoice.catch(() => null)
  offer = null; watchers.forEach((f) => f())
}
