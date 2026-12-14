import * as Dialog from '@radix-ui/react-dialog'
import { useQuery } from '@tanstack/react-query'
import { Activity, ClipboardList, LayoutDashboard, Menu, Moon, PanelLeftClose, PanelLeftOpen, ScanSearch, Sun, UploadCloud, X } from 'lucide-react'
import { motion } from 'motion/react'
import { useEffect, useState } from 'react'
import { Link, NavLink, Route, Routes, useLocation } from 'react-router'
import { api } from '../api/client'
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
  { label: 'Import Centre', to: '/imports', Icon: UploadCloud },
]

function Navigation({ onNavigate }: { onNavigate?: () => void }) {
  return <>
    <Link to="/" className="brand" onClick={onNavigate}><img src="/iaagp.svg" alt="" width="36" height="36" /><span><strong>IAAGP</strong><small>Access Governance</small></span></Link>
    <nav aria-label="Main navigation" className="nav-list">
      {nav.map(({ label, to, Icon }) => <NavLink key={to} to={to} end={to === '/'} onClick={onNavigate} title={label}><Icon size={18} /><span>{label}</span></NavLink>)}
    </nav>
    <div className="sidebar-foot"><Activity size={17} /><span><strong>Local demonstration</strong><small>Synthetic data workspace</small></span></div>
  </>
}

export function App() {
  const [collapsed, setCollapsed] = useState(false)
  const [menu, setMenu] = useState(false)
  const [theme, setTheme] = useState(document.documentElement.dataset.theme === 'light' ? 'light' : 'dark')
  const health = useQuery({ queryKey: ['health'], queryFn: api.health, refetchInterval: 10_000 })
  const { pathname } = useLocation()
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])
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
    <aside className="sidebar"><Navigation /></aside>
    <div className="workspace">
      <header className="topbar">
        <div className="topbar-start">
          <Button className="icon-button collapse-trigger" variant="ghost" aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)}><CollapseIcon size={19} /></Button>
          <Dialog.Root open={menu} onOpenChange={setMenu}>
            <Dialog.Trigger asChild><Button className="icon-button mobile-trigger" variant="ghost" aria-label="Open navigation"><Menu size={20} /></Button></Dialog.Trigger>
            <Dialog.Portal><Dialog.Overlay className="overlay" /><Dialog.Content className="mobile-menu">
              <Dialog.Title className="sr-only">Navigation</Dialog.Title>
              <Dialog.Description className="sr-only">IAAGP workspace navigation</Dialog.Description>
              <Dialog.Close asChild><Button variant="ghost" className="icon-button mobile-close" aria-label="Close navigation"><X size={18} /></Button></Dialog.Close>
              <Navigation onNavigate={() => setMenu(false)} />
            </Dialog.Content></Dialog.Portal>
          </Dialog.Root>
          <span className="topbar-name">Identity and Access Audit &amp; Governance Platform</span><span className="mobile-brand">IAAGP</span>
        </div>
        <div className="topbar-end">
          <span className="demo-tag"><span />Local demo</span>
          <span className={'connection ' + (health.isError ? 'offline' : '')} title={health.data?.database} role="status"><i />{connection}</span>
          <Button className="icon-button theme-button" variant="ghost" aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'} onClick={toggleTheme}>{theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}</Button>
        </div>
      </header>
      <main id="content" tabIndex={-1}>
        <motion.div className="page" key={pathname} initial={{ opacity: 0.75, y: 4 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.17 }}>
          <Routes>
            <Route index element={<Dashboard />} />
            <Route path="reviews" element={<Reviews />} />
            <Route path="reviews/:runId" element={<Review />} />
            <Route path="findings" element={<Findings />} />
            <Route path="findings/:findingId" element={<Finding />} />
            <Route path="findings/:findingId/decisions" element={<History />} />
            <Route path="imports" element={<Imports />} />
            <Route path="*" element={<Empty title="Page unavailable" action={<Button asChild><Link to="/">Go to Overview</Link></Button>}>Check the address or choose a page from the navigation.</Empty>} />
          </Routes>
        </motion.div>
      </main>
    </div>
  </div>
}
