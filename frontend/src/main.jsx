import { StrictMode, useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Gauge, Inbox, Lightbulb, SlidersHorizontal, ScrollText, UserRound, Play, Pause, RotateCcw, CalendarClock, Sparkles } from 'lucide-react'
import { api, ToastHost, useToast } from './ui'
import UserPortal from './UserPortal'
import { Overview, Approvals, Recommendations, Policy, Activity } from './Admin'
import './styles.css'

const VIEWS = {
  portal: { label: 'My Genie', icon: UserRound, title: 'My Genie', sub: 'What a business user sees' },
  overview: { label: 'Overview', icon: Gauge, title: 'Genie consumption', sub: 'Live spend against shared and per-user budgets' },
  approvals: { label: 'Approvals', icon: Inbox, title: 'Limit requests', sub: 'Approve and the user moves tier groups in real time' },
  recs: { label: 'Recommendations', icon: Lightbulb, title: 'Tier recommendations', sub: 'Usage-based group changes and threshold calibration' },
  policy: { label: 'Budget policy', icon: SlidersHorizontal, title: 'Budget policy', sub: 'Shared pool, per-user defaults and group overrides' },
  activity: { label: 'Activity', icon: ScrollText, title: 'Activity', sub: 'Audit trail and API calls' },
}

function App() {
  const toast = useToast()
  const [ov, setOv] = useState(null)
  const [view, setView] = useState('portal')
  const [userKey, setUserKey] = useState('priya.shah')
  const refresh = useCallback(() => api.get('/overview').then(setOv).catch(() => {}), [])
  useEffect(() => { refresh(); const t = setInterval(refresh, 2000); return () => clearInterval(t) }, [refresh])
  if (!ov) return <div className="empty">Loading…</div>

  const sim = (body) => api.post('/sim', body).then(refresh)
  const V = VIEWS[view]
  const props = { ov, refresh }
  return (
    <div className="shell">
      <aside className="side">
        <div className="brand">
          <div className="brand-mark"><Sparkles size={17} color="#fff" /></div>
          <div><b>Genie Budget Control</b><span>Northwind · Databricks</span></div>
        </div>
        <div className="nav-label">Business user</div>
        <Nav id="portal" view={view} setView={setView} />
        <div className="nav-label">Genie admin</div>
        {['overview', 'approvals', 'recs', 'policy', 'activity'].map((id) => (
          <Nav key={id} id={id} view={view} setView={setView} pill={id === 'approvals' && ov.pending ? ov.pending : null} />
        ))}
        <div className="side-foot">
          {Object.entries({ 'Group sync': ov.modes.identity, 'Budgets API': ov.modes.budgets, 'State store': ov.modes.store }).map(([k, v]) => (
            <div className="mode" key={k}><span>{k}</span><i className={v === 'live' || v === 'lakebase' ? 'live' : ''}>{v}</i></div>
          ))}
        </div>
      </aside>
      <main className="main">
        <div className="top">
          <div><h1>{V.title}</h1><div className="sub">{V.sub}</div></div>
          <div className="clock">
            <span className={`dot ${ov.sim.running ? 'run' : ''}`} />
            <span className="num">{ov.sim.clock}</span>
            <button className="iconbtn dark" onClick={() => sim({ running: !ov.sim.running })}>{ov.sim.running ? <><Pause size={13} /> Pause</> : <><Play size={13} /> Live usage</>}</button>
            <select className="iconbtn" value={ov.sim.speed} onChange={(e) => sim({ speed: Number(e.target.value) })}>
              {[0.5, 1, 2, 4].map((s) => <option key={s} value={s}>{s}×</option>)}
            </select>
            <button className="iconbtn" title="Simulate month end" onClick={async () => { const r = await api.post('/sim/month-end'); toast({ title: 'Month rolled over', body: `${r.reverted.length} temporary grant(s) reverted · month-to-date spend reset` }); refresh() }}><CalendarClock size={13} /> Month end</button>
            <button className="iconbtn" title="Reset demo" onClick={async () => { await api.post('/reset'); toast({ title: 'Demo reset' }); refresh() }}><RotateCcw size={13} /></button>
          </div>
        </div>
        {view === 'portal' && <UserPortal {...props} userKey={userKey} setUserKey={setUserKey} />}
        {view === 'overview' && <Overview {...props} openUser={(k) => { setUserKey(k); setView('portal') }} />}
        {view === 'approvals' && <Approvals {...props} />}
        {view === 'recs' && <Recommendations {...props} />}
        {view === 'policy' && <Policy {...props} />}
        {view === 'activity' && <Activity {...props} />}
      </main>
    </div>
  )
}

function Nav({ id, view, setView, pill }) {
  const { icon: I, label } = VIEWS[id]
  return (
    <button className={`nav ${view === id ? 'on' : ''}`} onClick={() => setView(id)}>
      <I size={16} /> {label} {pill ? <span className="pill">{pill}</span> : null}
    </button>
  )
}

createRoot(document.getElementById('root')).render(
  <StrictMode><ToastHost><App /></ToastHost></StrictMode>,
)
