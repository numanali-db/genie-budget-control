import { useEffect, useState } from 'react'
import { Check, X, Users, ExternalLink, Sparkles, TrendingUp, TrendingDown, ShieldCheck, Wand2 } from 'lucide-react'
import { BarChart, Bar, XAxis, YAxis, Tooltip, ReferenceLine, ResponsiveContainer, Cell } from 'recharts'
import { api, Avatar, Meter, MiniBars, TierBadge, StatusBadge, TIER, TIER_ORDER, usd, useToast, Json } from './ui'

/* ------------------------------------------------------------------ overview */
export function Overview({ ov, openUser }) {
  const s = ov.shared
  return (
    <div className="page">
      <div className="kpis">
        <div className="kpi"><div className="l">Shared Genie pool · October</div><div className="v num">{usd(s.spend, 0)} <span className="muted small">/ {usd(s.limit, 0)}</span></div><div style={{ marginTop: 8 }}><Meter value={s.spend} limit={s.limit} sm /></div></div>
        <div className="kpi"><div className="l">Users within budget</div><div className="v num">{ov.counts.ok + ov.counts.warning}<span className="muted small"> / {ov.users.length}</span></div><div className="tiny muted">{ov.counts.warning} past the 80% alert</div></div>
        <div className="kpi"><div className="l">Users blocked right now</div><div className="v num" style={{ color: ov.counts.blocked + ov.counts.blocked_shared ? 'var(--red)' : undefined }}>{ov.counts.blocked + ov.counts.blocked_shared}</div><div className="tiny muted">per-user or shared threshold hit</div></div>
        <div className="kpi"><div className="l">Pending limit requests</div><div className="v num" style={{ color: ov.pending ? 'var(--lava)' : undefined }}>{ov.pending}</div><div className="tiny muted">awaiting approval</div></div>
      </div>

      <div className="section-title"><h2>Tiers</h2><span className="muted small">Each tier is a group. The per-user budget sets the Explorer default, and higher tiers are principal overrides on their group.</span></div>
      <div className="grid g3">
        {TIER_ORDER.map((t) => {
          const x = ov.tiers[t]
          return (
            <div key={t} className={`tier-card ${t}`}>
              <div className="row spread"><TierBadge tier={t} /><span className="muted tiny">{x.persona}</span></div>
              <div className="row" style={{ alignItems: 'baseline', gap: 6, margin: '10px 0 2px' }}><span className="big num">{usd(x.limit, 0)}</span><span className="muted small">per user / month</span></div>
              <div className="row spread small muted"><span><Users size={13} style={{ verticalAlign: -2 }} /> {x.members} members</span><span className="num">{usd(x.spend, 0)} spent</span></div>
              <div className="row tiny muted" style={{ marginTop: 8, gap: 6 }}>
                <code>{x.group}</code>
                {t === 'explorer' ? <span>· default threshold</span> : <span>· override</span>}
                {x.group_url && <a href={x.group_url} target="_blank" rel="noreferrer" style={{ marginLeft: 'auto' }}><ExternalLink size={13} /></a>}
              </div>
            </div>
          )
        })}
      </div>

      <div className="section-title"><h2>Live usage by user</h2><span className="muted small">Month-to-date list-price spend against each user's effective limit</span></div>
      <div className="card" style={{ padding: '6px 10px' }}>
        <table className="t">
          <thead><tr><th>User</th><th>Tier</th><th style={{ width: '30%' }}>October spend</th><th className="num">Projected</th><th>Status</th></tr></thead>
          <tbody>
            {[...ov.users].sort((a, b) => b.pct - a.pct).map((u) => (
              <tr key={u.key} style={{ cursor: 'pointer' }} onClick={() => openUser(u.key)}>
                <td><div className="row"><Avatar name={u.name} sm /><div><div style={{ fontWeight: 600 }}>{u.name}</div><div className="tiny muted">{u.title}</div></div></div></td>
                <td><TierBadge tier={u.tier} />{u.temporary && <span className="badge b-neutral" style={{ marginLeft: 4 }}>temp</span>}</td>
                <td><div className="row" style={{ gap: 10 }}><div style={{ flex: 1 }}><Meter value={u.mtd} limit={u.limit} sm /></div><span className="num small" style={{ width: 110, textAlign: 'right' }}>{usd(u.mtd)} / {usd(u.limit, 0)}</span></div></td>
                <td className="num">{usd(u.projection, 0)}</td>
                <td><StatusBadge status={u.status} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

/* ----------------------------------------------------------------- approvals */
export function Approvals({ ov, refresh }) {
  const toast = useToast()
  const [reqs, setReqs] = useState([])
  const [notes, setNotes] = useState({})
  const [flash, setFlash] = useState(null)
  const load = () => api.get('/requests').then(setReqs)
  useEffect(() => { load() }, [ov.pending, ov.sim.hours])

  async function decide(r, approve) {
    try {
      const out = await api.post(`/requests/${r.id}/decision`, { approve, note: notes[r.id] || '' })
      if (approve) {
        toast({
          title: `${r.user.name} moved to ${TIER[r.to_tier].label}`,
          body: `Effective limit ${usd(r.user.limit, 0)} → ${usd(out.user.limit, 0)} · status: ${out.user.status === 'ok' || out.user.status === 'warning' ? 'unblocked' : out.user.status}`,
          calls: out.api_calls,
        })
      } else toast({ title: `Request from ${r.user.name} denied` })
      setFlash(r.id)
      load(); refresh()
    } catch (e) { toast({ title: 'Failed', body: e.message }) }
  }

  const pending = reqs.filter((r) => r.status === 'pending')
  const done = reqs.filter((r) => r.status !== 'pending')
  return (
    <div className="page">
      <div className="card" style={{ marginBottom: 18 }}>
        <h3>How an approval works</h3>
        <div className="flow">
          <div className="step"><span className="n">1</span><b>User hits their limit</b><span className="muted">The per-user block budget pauses Genie for that principal.</span></div>
          <div className="step"><span className="n">2</span><b>Request with justification</b><span className="muted">Stored in Lakebase with usage context and the model's recommendation.</span></div>
          <div className="step"><span className="n">3</span><b>Admin approves</b><span className="muted">SCIM PATCH adds them to the target tier group and removes them from the old one.</span></div>
          <div className="step"><span className="n">4</span><b>Limit applies immediately</b><span className="muted">The group's override threshold now applies, so no budget edit is needed.</span></div>
        </div>
      </div>

      <div className="section-title"><h2>Pending</h2><span className="badge b-neutral">{pending.length}</span></div>
      <div className="grid">
        {pending.length === 0 && <div className="card empty">No pending requests. Switch to the user portal and get someone blocked.</div>}
        {pending.map((r) => {
          const rec = r.recommendation
          const agrees = rec && rec.kind === 'upgrade' && TIER_ORDER.indexOf(rec.to_tier) >= TIER_ORDER.indexOf(r.to_tier)
          return (
            <div key={r.id} className="req">
              <div>
                <div className="row"><Avatar name={r.user.name} /><div><div style={{ fontWeight: 700 }}>{r.user.name}</div><div className="tiny muted">{r.user.title} · {r.user.dept}</div></div></div>
                <div className="row" style={{ marginTop: 12, gap: 8 }}>
                  <TierBadge tier={r.from_tier} /><span className="muted">→</span><TierBadge tier={r.to_tier} />
                  <span className="badge b-neutral">{r.duration === 'this_month' ? 'this month only' : 'ongoing'}</span>
                </div>
                <div className="small" style={{ marginTop: 10 }}>“{r.reason || 'No justification provided'}”</div>
                <div className="row" style={{ marginTop: 10 }}>
                  {rec ? (
                    <span className={`agree ${agrees ? 'yes' : 'no'}`}><Sparkles size={13} />{agrees ? `Usage model agrees: ${rec.confidence} confidence` : `Usage model suggests ${TIER[rec.to_tier].short}`}</span>
                  ) : <span className="agree no"><Sparkles size={13} />Usage doesn't indicate a tier change</span>}
                </div>
              </div>
              <div>
                <div className="row spread small"><span className="muted">October</span><span className="num"><b>{usd(r.user.mtd)}</b> / {usd(r.user.limit, 0)} <StatusBadge status={r.user.status} /></span></div>
                <div style={{ margin: '8px 0 12px' }}><Meter value={r.user.mtd} limit={r.user.limit} sm /></div>
                <MiniBars history={r.user.history.map((h) => h.spend)} projection={r.user.projection} limit={r.user.limit} labels={['Jul', 'Aug', 'Sep', 'Oct proj']} />
                {rec && <ul className="tiny muted" style={{ margin: '10px 0 0', paddingLeft: 16 }}>{rec.evidence.map((e) => <li key={e}>{e}</li>)}</ul>}
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8, width: 170 }}>
                <input className="money" style={{ fontWeight: 400, fontSize: 12.5 }} placeholder="Note (optional)" value={notes[r.id] || ''} onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })} />
                <button className="btn green" onClick={() => decide(r, true)}><Check size={15} /> Approve</button>
                <button className="btn ghost" onClick={() => decide(r, false)}><X size={15} /> Deny</button>
                <div className="tiny muted" style={{ textAlign: 'center' }}>{usd(ov.tiers[r.from_tier].limit, 0)} → {usd(ov.tiers[r.to_tier].limit, 0)}/mo</div>
              </div>
            </div>
          )
        })}
      </div>

      <div className="section-title"><h2>Decided</h2></div>
      <div className="card" style={{ padding: '6px 10px' }}>
        <table className="t">
          <thead><tr><th>User</th><th>Change</th><th>Duration</th><th>Decision</th><th>By</th><th>When</th></tr></thead>
          <tbody>
            {done.length === 0 && <tr><td colSpan={6} className="muted">Nothing decided yet</td></tr>}
            {done.map((r) => (
              <tr key={r.id} className={flash === r.id ? 'flashrow' : ''}>
                <td>{r.user.name}</td>
                <td>{TIER[r.from_tier].short} → {TIER[r.to_tier].short}</td>
                <td>{r.duration === 'this_month' ? 'this month' : 'ongoing'}</td>
                <td><span className={`badge ${r.status === 'approved' ? 'b-ok' : 'b-blocked'}`}>{r.status}</span></td>
                <td className="small">{r.decided_by}</td>
                <td className="small muted">{new Date(r.decided_at).toLocaleTimeString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

/* ---------------------------------------------------------- recommendations */
export function Recommendations({ ov, refresh }) {
  const toast = useToast()
  const [d, setD] = useState(null)
  const [why, setWhy] = useState({})
  const load = () => api.get('/recommendations').then(setD)
  useEffect(() => { load() }, [ov.sim.hours, JSON.stringify(ov.tiers)])
  if (!d) return <div className="page muted">Loading…</div>
  const c = d.calibration

  async function apply(r) {
    const out = await api.post('/recommendations/apply', { user_key: r.user_key, to_tier: r.to_tier, reason: `${r.kind} recommendation (${r.confidence})` })
    toast({ title: `${r.user.name} → ${TIER[r.to_tier].label}`, body: `Limit ${usd(r.user.limit, 0)} → ${usd(out.user.limit, 0)}`, calls: out.api_calls })
    load(); refresh()
  }
  async function applyAll() {
    for (const r of d.items.filter((x) => x.confidence === 'high')) await apply(r)
  }
  async function explain(r) {
    setWhy({ ...why, [r.user_key]: { text: 'Thinking…' } })
    const out = await api.post(`/recommendations/${r.user_key}/explain`)
    setWhy((w) => ({ ...w, [r.user_key]: out }))
  }
  async function adoptThresholds() {
    const out = await api.post('/policy', { tiers: c.suggested })
    toast({ title: 'Tier thresholds recalibrated', body: TIER_ORDER.map((t) => `${TIER[t].short} ${usd(c.suggested[t], 0)}`).join(' · '), calls: out.api_calls })
    load(); refresh()
  }

  // histogram of user-month spend
  const edges = [0, 5, 10, 15, 20, 25, 35, 50, 75, 100, 150, 200, 250, 300]
  const bins = edges.slice(0, -1).map((lo, i) => ({ lo, hi: edges[i + 1], label: `${lo}`, n: c.distribution.filter((v) => v >= lo && v < edges[i + 1]).length }))
  const binOf = (v) => bins.findIndex((b) => v >= b.lo && v < b.hi)

  const ups = d.items.filter((r) => r.kind === 'upgrade')
  const downs = d.items.filter((r) => r.kind === 'downgrade')
  return (
    <div className="page">
      <div className="grid g2">
        <div className="card">
          <h3>Tier calibration · Phase 2 “Define tiers”</h3>
          <p className="hint">Monthly Genie spend per user, Jul–Sep ({c.active_user_months} active user-months). Following the consumption guide, the Explorer limit comes from the median, Practitioner from p75, and Power User from p95.</p>
          <ResponsiveContainer width="100%" height={190}>
            <BarChart data={bins} margin={{ top: 18, right: 8, left: -18, bottom: 0 }}>
              <XAxis dataKey="label" tick={{ fontSize: 11 }} tickFormatter={(v) => `$${v}`} />
              <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
              <Tooltip formatter={(v) => [v, 'user-months']} labelFormatter={(l, p) => p?.[0] ? `$${p[0].payload.lo}–$${p[0].payload.hi}` : l} />
              <Bar dataKey="n" radius={[4, 4, 0, 0]}>
                {bins.map((b, i) => <Cell key={i} fill={b.lo < c.current.explorer ? '#2272b4' : b.lo < c.current.practitioner ? '#6b3fc0' : '#ff3621'} />)}
              </Bar>
              {TIER_ORDER.map((t) => binOf(c.current[t]) >= 0 && (
                <ReferenceLine key={t} x={bins[binOf(c.current[t])].label} stroke="#1b3139" strokeDasharray="4 3" label={{ value: TIER[t].short, position: 'top', fontSize: 10, fill: '#1b3139' }} />
              ))}
            </BarChart>
          </ResponsiveContainer>
          <table className="t" style={{ marginTop: 6 }}>
            <thead><tr><th>Tier</th><th>Signal</th><th className="num">Current</th><th className="num">Suggested</th></tr></thead>
            <tbody>
              {TIER_ORDER.map((t, i) => (
                <tr key={t}><td><TierBadge tier={t} /></td><td className="small muted">{['median', 'p75', 'p95 + 10%'][i]} = {usd([c.percentiles.p50, c.percentiles.p75, c.percentiles.p95][i], 0)}</td>
                  <td className="num">{usd(c.current[t], 0)}</td><td className="num"><b>{usd(c.suggested[t], 0)}</b></td></tr>
              ))}
            </tbody>
          </table>
          <button className="btn ghost sm" style={{ marginTop: 12 }} onClick={adoptThresholds}><Wand2 size={14} /> Adopt suggested thresholds</button>
        </div>

        <div className="card">
          <h3>What the model looks at</h3>
          <p className="hint">Rules run over <code>system.billing.usage</code>, filtered to <code>databricks-product = genie</code> and excluding <code>GENIE_FREE_USAGE</code>.</p>
          <div className="list small">
            <div className="li"><TrendingUp size={18} color="var(--lava)" /><div><b>Upgrade</b> when the projected month-end spend or the busiest of the last two months, plus 25% headroom, won't fit the current tier. Confidence is high when the user is already over their limit and is either rising or has been at 80% or more of it for 2 of the last 3 months.</div></div>
            <div className="li"><TrendingDown size={18} color="var(--blue)" /><div><b>Downgrade</b> only on sustained low use: both recent months and this month's projection fit a lower tier with 25% headroom. That frees committed headroom in the shared pool.</div></div>
            <div className="li"><ShieldCheck size={18} color="var(--green)" /><div><b>Shared pool stays the safety net.</b> Tier moves never touch the shared block threshold, so the org-wide spend ceiling holds.</div></div>
          </div>
          <div className="row" style={{ marginTop: 14 }}>
            <span className="badge b-power">{ups.length} upgrades</span>
            <span className="badge b-explorer">{downs.length} downgrades</span>
            <button className="btn primary sm" style={{ marginLeft: 'auto' }} disabled={!d.items.some((r) => r.confidence === 'high')} onClick={applyAll}>Apply all high-confidence</button>
          </div>
        </div>
      </div>

      <div className="section-title"><h2>Suggested group changes</h2><span className="muted small">recomputed live as usage accrues</span></div>
      <div className="grid">
        {d.items.length === 0 && <div className="card empty">Every user is in the right tier.</div>}
        {d.items.map((r) => (
          <div key={r.user_key} className="req">
            <div>
              <div className="row">
                <Avatar name={r.user.name} />
                <div><div style={{ fontWeight: 700 }}>{r.user.name}</div><div className="tiny muted">{r.user.title} · {r.user.dept}</div></div>
                <span className={`badge ${r.kind === 'upgrade' ? 'b-power' : 'b-explorer'}`} style={{ marginLeft: 'auto' }}>{r.kind === 'upgrade' ? <TrendingUp size={12} /> : <TrendingDown size={12} />}{r.kind} · {r.confidence}</span>
              </div>
              <div className="row" style={{ marginTop: 12, gap: 8 }}><TierBadge tier={r.from_tier} /><span className="muted">→</span><TierBadge tier={r.to_tier} /><span className="small muted">({r.limit_change > 0 ? '+' : ''}{usd(r.limit_change, 0)}/mo)</span></div>
              <ul className="small" style={{ margin: '10px 0 0', paddingLeft: 18 }}>{r.evidence.map((e) => <li key={e}>{e}</li>)}</ul>
              {why[r.user_key] && <div className="banner blue small" style={{ marginTop: 10 }}><Sparkles size={15} /><div>{why[r.user_key].text}{why[r.user_key].source && <div className="tiny" style={{ opacity: 0.7, marginTop: 4 }}>{why[r.user_key].source}</div>}</div></div>}
            </div>
            <div>
              <MiniBars history={r.history} projection={r.projection} limit={r.user.limit} labels={['Jul', 'Aug', 'Sep', 'Oct proj']} />
              <div className="tiny muted" style={{ marginTop: 6 }}>Dashed line is the current limit of {usd(r.user.limit, 0)}</div>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8, width: 170 }}>
              <button className="btn navy" onClick={() => apply(r)}>Apply change</button>
              <button className="btn ghost" onClick={() => explain(r)}><Sparkles size={14} /> Explain</button>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------- policy */
export function Policy({ ov, refresh }) {
  const toast = useToast()
  const [p, setP] = useState(null)
  const [tiers, setTiers] = useState(null)
  const [pool, setPool] = useState(null)
  const [show, setShow] = useState('per_user_block')
  const load = () => api.get('/policy').then((x) => { setP(x); setTiers(x.config.tiers); setPool(x.config.shared_pool) })
  useEffect(() => { load() }, [])
  if (!p) return <div className="page muted">Loading…</div>

  const dirtyT = TIER_ORDER.some((t) => Number(tiers[t]) !== p.config.tiers[t])
  const dirtyP = Number(pool) !== p.config.shared_pool
  const affected = (t) => ov.users.filter((u) => u.tier === t)
  const wouldBlock = ov.users.filter((u) => u.mtd >= Number(tiers[u.tier]) && !u.status.startsWith('blocked')).length
  const wouldUnblock = ov.users.filter((u) => u.status === 'blocked' && u.mtd < Number(tiers[u.tier])).length

  async function save() {
    try {
      const out = await api.post('/policy', { tiers: dirtyT ? Object.fromEntries(TIER_ORDER.map((t) => [t, Number(tiers[t])])) : null, shared_pool: dirtyP ? Number(pool) : null })
      toast({ title: 'Genie budgets updated', body: 'New thresholds are enforced from the next usage evaluation', calls: out.api_calls })
      load(); refresh()
    } catch (e) { toast({ title: 'Rejected', body: e.message }) }
  }

  const preview = { ...p.payloads }
  return (
    <div className="page">
      <div className="grid g-side">
        <div className="grid" style={{ alignContent: 'start' }}>
          <div className="card">
            <h3>Per-user thresholds</h3>
            <p className="hint">One <b>per-user block</b> budget sets the default (Explorer), and Practitioner and Power User are <code>principal_overrides</code> on their groups. A matching alert-only budget fires at 80%.</p>
            {TIER_ORDER.map((t) => (
              <div key={t} style={{ marginBottom: 16 }}>
                <div className="row spread"><div className="row"><TierBadge tier={t} /><span className="tiny muted">{affected(t).length} users · group <code>{p.tiers[t].group}</code> · id <code>{p.group_ids[t]}</code></span></div><b className="num">{usd(tiers[t], 0)}</b></div>
                <input type="range" min={5} max={t === 'power' ? 500 : 200} step={5} value={tiers[t]} onChange={(e) => setTiers({ ...tiers, [t]: Number(e.target.value) })} />
              </div>
            ))}
          </div>
          <div className="card">
            <h3>Shared pool</h3>
            <p className="hint">An org-wide ceiling. Usage is blocked for everyone once it's reached, whatever their tier. Shared and per-user thresholds are evaluated independently.</p>
            <div className="row spread"><span className="small muted">Spent {usd(ov.shared.spend, 0)} · alert at 80% ({usd(pool * 0.8, 0)})</span><b className="num">{usd(pool, 0)}</b></div>
            <input type="range" min={200} max={5000} step={50} value={pool} onChange={(e) => setPool(Number(e.target.value))} />
            <Meter value={ov.shared.spend} limit={pool} />
          </div>
          <div className="card">
            <div className="row spread wrap">
              <div className="small">
                {dirtyT || dirtyP ? <>Impact now: <b style={{ color: 'var(--red)' }}>{wouldBlock} newly blocked</b> · <b style={{ color: 'var(--green)' }}>{wouldUnblock} unblocked</b>{dirtyP && Number(pool) <= ov.shared.spend && <b style={{ color: 'var(--red)' }}> · shared pool exhausted, all users blocked</b>}</> : <span className="muted">No unsaved changes</span>}
              </div>
              <div className="row">
                <button className="btn ghost" disabled={!dirtyT && !dirtyP} onClick={() => { setTiers(p.config.tiers); setPool(p.config.shared_pool) }}>Discard</button>
                <button className="btn primary" disabled={!dirtyT && !dirtyP} onClick={save}>Apply to account budgets</button>
              </div>
            </div>
          </div>
        </div>

        <div className="card">
          <div className="row spread"><h3>Budget API payload</h3><span className={`badge ${p.mode === 'live' ? 'b-live' : 'b-sim'}`}>{p.mode}</span></div>
          <p className="hint">The four budgets the guide recommends. Each budget holds exactly one alert configuration, filtered on the <code>databricks-product: genie</code> tag.</p>
          <div className="seg" style={{ marginBottom: 10, flexWrap: 'wrap' }}>
            {p.keys.map((k) => <button key={k} className={show === k ? 'on' : ''} onClick={() => setShow(k)}>{k.replaceAll('_', ' ')}</button>)}
          </div>
          <div className="mono muted" style={{ marginBottom: 6 }}>PUT /api/2.1/accounts/{'{account_id}'}/budgets/{preview[show].budget.budget_configuration_id}</div>
          <Json value={preview[show]} />
        </div>
      </div>
    </div>
  )
}

/* ----------------------------------------------------------------- activity */
export function Activity({ ov }) {
  const [rows, setRows] = useState([])
  const [sql, setSql] = useState('')
  useEffect(() => { api.get('/audit').then(setRows) }, [ov.pending, ov.sim.hours, JSON.stringify(ov.tiers)])
  useEffect(() => { api.get('/sql').then((x) => setSql(x.sql)) }, [])
  return (
    <div className="page">
      <div className="grid g-side">
        <div className="card">
          <h3>Audit trail &amp; API console</h3>
          <p className="hint">Every decision, with the exact SCIM and Budgets API calls it made. The trail is persisted in {ov.modes.store === 'lakebase' ? 'Lakebase Postgres' : 'local SQLite'}.</p>
          {rows.length === 0 && <div className="empty">No activity yet</div>}
          {rows.map((r) => (
            <div key={r.id} style={{ padding: '10px 0', borderTop: '1px solid var(--line)' }}>
              <div className="row spread"><span className="small"><b>{r.summary}</b></span><span className="tiny muted">{new Date(r.ts).toLocaleTimeString()}</span></div>
              <div className="tiny muted">{r.actor} · {r.kind} · {r.mode}</div>
              {r.calls.map((c, i) => (
                <details className="call" key={i}>
                  <summary><span className="badge b-neutral">{c.plane}</span><b className="mono">{c.method}</b><span className="mono" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.path}</span><span className={`badge ${c.status === 'error' ? 'b-blocked' : c.mode === 'live' ? 'b-live' : 'b-sim'}`} style={{ marginLeft: 'auto' }}>{c.status === 'error' ? 'error' : c.mode}</span></summary>
                  <Json value={c.body} />
                  {c.status === 'error' && <div className="tiny" style={{ color: 'var(--red)', padding: 8 }}>{c.detail}</div>}
                </details>
              ))}
            </div>
          ))}
        </div>
        <div className="card" style={{ alignSelf: 'start' }}>
          <h3>Production data source</h3>
          <p className="hint">Usage is currently read from <code>{ov.modes.usage}</code> (synthetic). Pointed at a real account, the recommendations run on this query against system tables:</p>
          <pre className="code">{sql}</pre>
        </div>
      </div>
    </div>
  )
}
