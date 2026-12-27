import { useEffect, useId, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Activity, AudioLines, BookOpen, CheckCircle2, FileText, History as HistoryIcon, ListTodo, LogOut, Menu, Mic, Moon, Package, PackageCheck, PanelLeftClose, PanelLeftOpen, Settings as SettingsIcon, Sun, Tags, UsersRound, X } from 'lucide-react'
import { ActivityFeed, Business, History } from './Administration'
import { CustomerPage } from './CustomerPage'
import { Inventory } from './Inventory'
import { Knowledge } from './Knowledge'
import { Login } from './Login'
import { Orders } from './Orders'
import { Overview } from './Overview'
import { Pricing } from './Pricing'
import { Quotations } from './Quotations'
import { CRM } from './Sales'
import { Voice } from './Voice'
import { ErrorNote, Loading, useResource } from './ui'
import { api, type Health, type Settings, type Today } from './api'
import './styles.css'

// Grouped in the order a sale happens.
const navigation = [
  { id: 'overview', title: 'Today', icon: ListTodo, group: 'Work' },
  { id: 'live', title: 'Voice desk', icon: Mic, group: 'Work' },
  { id: 'crm', title: 'Leads & customers', icon: UsersRound, group: 'Sales' },
  { id: 'quotations', title: 'Quotations', icon: FileText, group: 'Sales' },
  { id: 'orders', title: 'Orders', icon: PackageCheck, group: 'Sales' },
  { id: 'inventory', title: 'Products & stock', icon: Package, group: 'Catalog' },
  { id: 'pricing', title: 'Pricing & discounts', icon: Tags, group: 'Catalog' },
  { id: 'knowledge', title: 'Policy documents', icon: BookOpen, group: 'Catalog' },
  { id: 'history', title: 'Call history', icon: HistoryIcon, group: 'Records' },
  { id: 'activity', title: 'Activity log', icon: Activity, group: 'Records' },
  { id: 'settings', title: 'Business settings', icon: SettingsIcon, group: 'Records' },
] as const
const groups = ['Work', 'Sales', 'Catalog', 'Records'] as const

// #orders/1001 opens order 1001 on the orders page.
function route() {
  const [id, detail = ''] = location.hash.slice(1).split('/')
  return { page: navigation.find(item => item.id === id) ?? navigation[0], detail: decodeURIComponent(detail) }
}

function App({ passwordSet }: { passwordSet: boolean }) {
  const [{ page: current, detail }, setCurrent] = useState(route)
  const [dark, setDark] = useState(() => localStorage.getItem('bizvoice-theme') === 'dark')
  const [collapsed, setCollapsed] = useState(false)
  const [mobile, setMobile] = useState(false)
  const [notice, setNotice] = useState({ message: '', id: 0 })
  const mainId = useId()
  const sidebarId = useId()
  const sidebar = useRef<HTMLElement>(null)
  const menuButton = useRef<HTMLButtonElement>(null)
  const health = useResource<Health>('/health')
  const config = useResource<Settings>('/settings')
  const today = useResource<Today>('/today')
  const currency = config.data?.currency ?? 'INR'
  const businessName = config.data?.name || 'Nova Electronics'
  const notify = (message: string) => { setNotice(item => ({ message, id: item.id + 1 })); today.refresh() }
  const closeMenu = () => {
    setMobile(false)
    menuButton.current?.focus()
  }
  useEffect(() => {
    if (mobile) sidebar.current?.querySelector<HTMLElement>('[aria-current="page"]')?.focus()
  }, [mobile])
  useEffect(() => {
    const change = () => { setCurrent(route()); setMobile(false) }
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [])
  useEffect(() => {
    const timer = window.setInterval(health.refresh, 15000)
    return () => window.clearInterval(timer)
  }, [])
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
    localStorage.setItem('bizvoice-theme', dark ? 'dark' : 'light')
  }, [dark])
  useEffect(() => {
    if (!notice.message) return
    const timer = window.setTimeout(() => setNotice(item => ({ ...item, message: '' })), 4800)
    return () => window.clearTimeout(timer)
  }, [notice.id])
  useEffect(() => { document.title = `${current.title} | BizVoice`; window.scrollTo(0, 0); today.refresh() }, [current.title])
  const pages = {
    overview: <Overview today={today} currency={currency} />,
    live: null,
    inventory: <Inventory currency={currency} notify={notify} />,
    pricing: <Pricing settings={config.data} notify={notify} />,
    knowledge: <Knowledge notify={notify} />,
    crm: <CRM currency={currency} detail={detail} notify={notify} />,
    quotations: <Quotations detail={detail} notify={notify} />,
    orders: <Orders detail={detail} notify={notify} />,
    history: <History notify={notify} />,
    activity: <ActivityFeed />,
    settings: <Business settings={config.data} passwordSet={passwordSet} saved={config.refresh} notify={notify} />,
  }
  return <div className={`app-shell ${collapsed ? 'collapsed' : ''} ${mobile ? 'mobile-open' : ''}`}>
    <a href={`#${mainId}`} className="skip-link" onClick={event => { event.preventDefault(); document.getElementById(mainId)?.focus() }}>Skip to content</a>
    {mobile && <button className="sidebar-overlay" onClick={closeMenu} aria-label="Close navigation" />}
    <aside className="sidebar" id={sidebarId} ref={sidebar} onKeyDown={event => {
      if (mobile && event.key === 'Escape') closeMenu()
    }}>
      <div className="brand-row">
        <a className="brand" href="#overview" aria-label="BizVoice home" onClick={() => { if (mobile) closeMenu() }}>
          <span className="logo-mark"><AudioLines size={19} /></span><span className="brand-name">BizVoice</span>
        </a>
        <button className="icon-btn sidebar-toggle" aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} onClick={() => setCollapsed(!collapsed)}>
          {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
        </button>
      </div>
      <p className="business-name" title={businessName}>{businessName}</p>
      <nav aria-label="Main navigation">
        {groups.map(group => <div className="nav-group" key={group}><p>{group}</p>
          {navigation.filter(item => item.group === group).map(({ id, title, icon: Icon }) =>
            <a key={id} href={`#${id}`} title={title} className={`nav-link ${current.id === id ? 'active' : ''}`} aria-current={current.id === id ? 'page' : undefined} onClick={() => { if (mobile) closeMenu() }}>
              <Icon size={18} strokeWidth={1.7} /><span>{title}</span>
              {id === 'overview' && Boolean(today.data?.tasks.length) && <b className="nav-count" aria-label={`${today.data?.tasks.length} waiting`}>{today.data?.tasks.length}</b>}
            </a>)}
        </div>)}
      </nav>
      <div className="sidebar-foot">
        <button className="nav-link theme-button" title={dark ? 'Use light theme' : 'Use dark theme'} onClick={() => setDark(!dark)}>
          {dark ? <Sun size={17} /> : <Moon size={17} />}<span>{dark ? 'Light theme' : 'Dark theme'}</span>
        </button>
        {passwordSet && <button className="nav-link theme-button" title="Sign out" onClick={async () => { await api('/logout', 'POST').catch(() => undefined); location.reload() }}><LogOut size={17} /><span>Sign out</span></button>}
        {config.data?.description.toLowerCase().includes('fictional') && <p className="local-info">Demo data</p>}
      </div>
    </aside>
    <div className="workspace">
      <header className="mobile-bar">
        <button ref={menuButton} className="icon-btn" onClick={() => setMobile(!mobile)} aria-label={mobile ? 'Close navigation' : 'Open navigation'} aria-expanded={mobile} aria-controls={sidebarId}><Menu size={20} /></button>
        <span>{businessName}</span>
      </header>
      <main className="content" id={mainId} tabIndex={-1}>
        <ErrorNote message={config.error} />
        {pages[current.id]}
        <div hidden={current.id !== 'live'}><Voice health={health.data} healthError={health.error} refreshHealth={health.refresh} currency={currency} onEnded={() => notify('Call saved to history')} /></div>
      </main>
      {notice.message && <div className="toast" role="status"><CheckCircle2 size={19} />{notice.message}
        <button className="icon-btn" aria-label="Dismiss notification" onClick={() => setNotice(item => ({ ...item, message: '' }))}><X size={16} /></button></div>}
    </div>
  </div>
}

function Workspace() {
  const access = useResource<{ required: boolean; signed_in: boolean }>('/auth')
  useEffect(() => {
    window.addEventListener('bizvoice-signed-out', access.refresh)
    return () => window.removeEventListener('bizvoice-signed-out', access.refresh)
  }, [])
  if (!access.data) return <main className="slip-page">{access.error ? <div className="slip"><ErrorNote message={access.error} /></div> : <Loading />}</main>
  return access.data.signed_in ? <App passwordSet={access.data.required} /> : <Login done={access.refresh} />
}

const shared = location.hash.match(/^#q\/(.+)$/)
createRoot(document.getElementById('root')!).render(shared ? <CustomerPage token={shared[1]} /> : <Workspace />)
