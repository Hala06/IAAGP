import * as Dialog from '@radix-ui/react-dialog'
import { useQuery } from '@tanstack/react-query'
import { Activity, ClipboardList, LayoutDashboard, Menu, Moon, PanelLeftClose, PanelLeftOpen, ScanSearch, Sun, UploadCloud, X } from 'lucide-react'
import { motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, Route, Routes, useLocation } from 'react-router'
import { api, demoMode } from '../api/client'
import { resetDemo } from '../api/demo'
import { DemoInputs } from '../features/imports/DemoInputs'
import { Empty } from '../components/shared'
import { Button } from '../components/ui/button'
import { Dashboard } from '../features/dashboard/Dashboard'
import { Reviews, Review } from '../features/reviews/Reviews'
import { Findings } from '../features/findings/Findings'
import { Finding } from '../features/findings/Finding'
import { History } from '../features/decision-history/History'
import { Imports } from '../features/imports/Imports'

const nav = [
  { label: 'Overview', to: '/', Icon: LayoutDashboard },
  { label: 'Access Reviews', to: '/reviews', Icon: ClipboardList },
  { label: 'Findings', to: '/findings', Icon: ScanSearch },
  { label: demoMode ? 'Synthetic inputs' : 'Import Centre', to: '/imports', Icon: UploadCloud },
]

function Navigation({ onNavigate }: { onNavigate?: () => void }) {
  return <>
    <Link to="/" className="brand" onClick={onNavigate}><img src="/iaagp.svg" alt="" width="36" height="36" /><span><strong>IAAGP</strong><small>Access Governance</small></span></Link>
    <nav aria-label="Main navigation" className="nav-list">
      {nav.map(({ label, to, Icon }) => <NavLink key={to} to={to} end={to === '/'} onClick={onNavigate} title={label}><Icon size={18} /><span>{label}</span></NavLink>)}
    </nav>
    <div className="sidebar-foot"><Activity size={17} /><span><strong>{demoMode ? 'Browser demonstration' : 'Local demonstration'}</strong><small>Synthetic data workspace</small></span></div>
  </>
}

export function App() {
  const [collapsed, setCollapsed] = useState(false)
  const [menu, setMenu] = useState(false)
  const [theme, setTheme] = useState(document.documentElement.dataset.theme === 'light' ? 'light' : 'dark')
  const health = useQuery({ queryKey: ['health'], queryFn: api.health, enabled: !demoMode, refetchInterval: 10_000 })
  const { pathname } = useLocation()
  const previousPath = useRef(pathname)
  const main = useRef<HTMLElement>(null)
  const focusAfterMenu = useRef(false)
  useEffect(() => {
    const heading = main.current?.querySelector('h1')
    document.title = heading ? heading.textContent + ' · IAAGP' : 'IAAGP · Access Governance'
    if (previousPath.current !== pathname) {
      previousPath.current = pathname
      window.scrollTo(0, 0)
      if (!focusAfterMenu.current) (heading ?? main.current)?.focus({ preventScroll: true })
    }
  }, [pathname])
  function toggleTheme() {
    const next = theme === 'dark' ? 'light' : 'dark'
    document.documentElement.dataset.theme = next
    try { localStorage.setItem('iaagp-theme', next) } catch { /* Theme still applies for this session. */ }
    setTheme(next)
  }
  const connection = health.isError ? 'API unavailable' : health.isSuccess ? 'API connected' : 'Connecting…'
  const CollapseIcon = collapsed ? PanelLeftOpen : PanelLeftClose
  return <div className={'shell ' + (collapsed ? 'collapsed' : '')}>
    <a className="skip-link" href="#content">Skip to content</a>
    <aside id="desktop-sidebar" className="sidebar"><Navigation /></aside>
    <div className="workspace">
      <header className="topbar">
        <div className="topbar-start">
          <Button className="icon-button collapse-trigger" variant="ghost" aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} aria-expanded={!collapsed} aria-controls="desktop-sidebar" onClick={() => setCollapsed(!collapsed)}><CollapseIcon size={19} /></Button>
          <Dialog.Root open={menu} onOpenChange={setMenu}>
            <Dialog.Trigger asChild><Button className="icon-button mobile-trigger" variant="ghost" aria-label="Open navigation"><Menu size={20} /></Button></Dialog.Trigger>
            <Dialog.Portal><Dialog.Overlay className="overlay" /><Dialog.Content className="mobile-menu" onCloseAutoFocus={event => {
              if (!focusAfterMenu.current) return
              event.preventDefault()
              focusAfterMenu.current = false
              const target = main.current?.querySelector('h1') ?? main.current
              target?.focus({ preventScroll: true })
            }}>
              <Dialog.Title className="sr-only">Navigation</Dialog.Title>
              <Dialog.Description className="sr-only">IAAGP workspace navigation</Dialog.Description>
              <Dialog.Close asChild><Button variant="ghost" className="icon-button mobile-close" aria-label="Close navigation"><X size={18} /></Button></Dialog.Close>
              <Navigation onNavigate={() => { focusAfterMenu.current = true; setMenu(false) }} />
            </Dialog.Content></Dialog.Portal>
          </Dialog.Root>
          <span className="topbar-name">Identity and Access Audit &amp; Governance Platform</span><span className="mobile-brand">IAAGP</span>
        </div>
        <div className="topbar-end">
          <span className="demo-tag"><span aria-hidden="true" />Synthetic demo</span>
          {demoMode ? <Button variant="ghost" className="reset-demo" onClick={() => {
            if (window.confirm('Clear all synthetic decisions and rationales in this tab?')) {
              resetDemo()
              window.location.replace('/')
            }
          }}>Reset demo</Button> : <span className={'connection ' + (health.isError ? 'offline' : health.isPending ? 'connecting' : '')} title={health.data?.database} role="status"><i />{connection}</span>}
          <Button className="icon-button theme-button" variant="ghost" aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'} onClick={toggleTheme}>{theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}</Button>
        </div>
      </header>
      {demoMode && <div className="demo-explainer">
        <strong>Browser-only sample</strong> · Use fictional names and notes. Decisions and rationales stay in this tab’s session storage across refreshes. Reset demo clears them. IAAGP leaves source permissions untouched.
      </div>}
      <main id="content" ref={main} tabIndex={-1}>
        <motion.div className="page" key={pathname} initial={{ opacity: 0.75, y: 4 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.17 }}>
          <Routes>
            <Route index element={<Dashboard />} />
            <Route path="reviews" element={<Reviews />} />
            <Route path="reviews/:runId" element={<Review />} />
            <Route path="findings" element={<Findings />} />
            <Route path="findings/:findingId" element={<Finding />} />
            <Route path="findings/:findingId/decisions" element={<History />} />
            <Route path="imports" element={demoMode ? <DemoInputs /> : <Imports />} />
            <Route path="*" element={<Empty title="Page unavailable" titleLevel={1} action={<Button asChild><Link to="/">Go to Overview</Link></Button>}>Check the address or choose a page from the navigation.</Empty>} />
          </Routes>
        </motion.div>
      </main>
    </div>
  </div>
}
