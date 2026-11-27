import { createContext, useContext, useState, useCallback } from 'react'

export const api = {
  get: (p) => fetch(`/api${p}`).then(ok),
  post: (p, body) =>
    fetch(`/api${p}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}) }).then(ok),
}

async function ok(r) {
  const j = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(j.detail || r.statusText)
  return j
}

export const TIER = {
  explorer: { label: 'AI Explorer', short: 'Explorer' },
  practitioner: { label: 'AI Practitioner', short: 'Practitioner' },
  power: { label: 'AI Power User', short: 'Power User' },
}
export const TIER_ORDER = ['explorer', 'practitioner', 'power']

export const STATUS = {
  ok: 'Within budget',
  warning: 'Approaching limit',
  blocked: 'Blocked · per-user limit',
  blocked_shared: 'Blocked · shared pool',
}

export const usd = (v, d = 2) => `$${Number(v ?? 0).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d })}`

const COLORS = ['#2272b4', '#6b3fc0', '#00a972', '#ff3621', '#1b3139', '#c47f00', '#0e8a9a', '#a33b72']
export function Avatar({ name, sm }) {
  const initials = name.split(' ').map((s) => s[0]).join('').slice(0, 2)
  const c = COLORS[[...name].reduce((a, ch) => a + ch.charCodeAt(0), 0) % COLORS.length]
  return <div className={`avatar ${sm ? 'sm' : ''}`} style={{ background: c }}>{initials}</div>
}

export const TierBadge = ({ tier }) => <span className={`badge b-${tier}`}>{TIER[tier]?.label}</span>
export const StatusBadge = ({ status }) => <span className={`badge b-${status}`}>{STATUS[status]}</span>

export function Meter({ value, limit, alertPct = 0.8, sm }) {
  const pct = Math.min(1, limit ? value / limit : 0)
  const color = pct >= 1 ? 'var(--red)' : pct >= alertPct ? 'var(--amber)' : 'var(--green)'
  return (
    <div className={`meter ${sm ? 'sm' : ''}`}>
      <div className="fill" style={{ width: `${pct * 100}%`, background: color }} />
      <div className="tick" style={{ left: `${alertPct * 100}%` }} title="alert threshold" />
    </div>
  )
}

export function MiniBars({ history, projection, limit, labels }) {
  const vals = [...history, projection]
  const max = Math.max(limit * 1.15, ...vals, 1)
  return (
    <div>
      <div className="minibars">
        {vals.map((v, i) => (
          <div key={i} className={`bar ${i === vals.length - 1 ? 'proj' : ''}`} style={{ height: `${(v / max) * 100}%` }} title={usd(v)} />
        ))}
        <div className="lim" style={{ bottom: `${(limit / max) * 100}%` }} title={`limit ${usd(limit, 0)}`} />
      </div>
      <div className="minilabels">{(labels || ['Jul', 'Aug', 'Sep', 'Oct*']).map((l) => <span key={l}>{l}</span>)}</div>
    </div>
  )
}

const ToastCtx = createContext(() => {})
export const useToast = () => useContext(ToastCtx)

export function ToastHost({ children }) {
  const [items, setItems] = useState([])
  const push = useCallback((t) => {
    const id = Math.random().toString(36).slice(2)
    setItems((xs) => [...xs, { ...t, id }])
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), t.ms || 7000)
  }, [])
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts">
        {items.map((t) => (
          <div className="toast" key={t.id}>
            <b>{t.title}</b>
            {t.body && <div style={{ opacity: 0.85 }}>{t.body}</div>}
            {(t.calls || []).map((c, i) => (
              <div className="call" key={i}>
                <em>{c.method}</em>
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.path}</span>
                <span style={{ marginLeft: 'auto', opacity: 0.7 }}>{c.status === 'error' ? 'error' : c.mode}</span>
              </div>
            ))}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}

export function Json({ value }) {
  return <pre className="code">{JSON.stringify(value, null, 2)}</pre>
}
