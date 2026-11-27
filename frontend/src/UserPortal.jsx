import { useEffect, useState } from 'react'
import { ShieldAlert, ArrowUpRight, CheckCircle2, Clock, XCircle, Info } from 'lucide-react'
import { api, Avatar, Meter, TierBadge, StatusBadge, TIER, TIER_ORDER, usd, useToast } from './ui'

export default function UserPortal({ ov, refresh, userKey, setUserKey }) {
  const toast = useToast()
  const [detail, setDetail] = useState(null)
  const [target, setTarget] = useState(null)
  const [duration, setDuration] = useState('this_month')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const me = ov.users.find((u) => u.key === userKey)

  useEffect(() => {
    api.get(`/users/${userKey}`).then(setDetail)
  }, [userKey, ov.sim.hours, ov.pending, me?.tier])
  useEffect(() => { setTarget(null); setReason('') }, [userKey])

  if (!me) return null
  const pending = detail?.requests?.find((r) => r.status === 'pending')
  const higher = TIER_ORDER.filter((t) => TIER_ORDER.indexOf(t) > TIER_ORDER.indexOf(me.tier))

  async function submit() {
    setBusy(true)
    try {
      await api.post('/requests', { user_key: userKey, to_tier: target, duration, reason })
      toast({ title: 'Request sent to your Genie admins', body: `${TIER[target].label} · ${duration === 'this_month' ? 'this month only' : 'ongoing'}` })
      setTarget(null); setReason('')
      refresh()
    } catch (e) {
      toast({ title: 'Could not submit', body: e.message })
    } finally { setBusy(false) }
  }

  return (
    <div className="page">
      <div className="row spread wrap" style={{ marginBottom: 18 }}>
        <div className="persona">
          <Avatar name={me.name} />
          <div>
            <div style={{ fontWeight: 700, fontSize: 17 }}>{me.name}</div>
            <div className="muted small">{me.title} · {me.dept} · {me.email}</div>
          </div>
        </div>
        <div className="row">
          <span className="muted small">Viewing as</span>
          <select className="picker" value={userKey} onChange={(e) => setUserKey(e.target.value)}>
            {ov.users.map((u) => <option key={u.key} value={u.key}>{u.name} · {TIER[u.tier].short}</option>)}
          </select>
        </div>
      </div>

      <div className="grid g-side">
        <div className="grid" style={{ alignContent: 'start' }}>
          <div className="card">
            <div className="row spread">
              <div>
                <h3>My Genie budget · October</h3>
                <p className="hint" style={{ margin: 0 }}>Estimated LLM spend at list price. Genie Code, Genie One and Genie Agents share one budget.</p>
              </div>
              <StatusBadge status={me.status} />
            </div>
            <div className="row" style={{ alignItems: 'baseline', gap: 8, margin: '16px 0 10px' }}>
              <span className="big num">{usd(me.mtd)}</span>
              <span className="muted">of {usd(me.limit, 0)} monthly limit</span>
              <span style={{ marginLeft: 'auto' }}><TierBadge tier={me.tier} /></span>
            </div>
            <Meter value={me.mtd} limit={me.limit} />
            <div className="meter-legend">
              <span>Alert at 80% · {usd(me.limit * 0.8, 0)}</span>
              <span>Projected month-end: <b className="num">{usd(me.projection, 0)}</b></span>
            </div>
            <div style={{ marginTop: 14 }}>
              {me.status === 'blocked' && (
                <div className="banner red"><ShieldAlert size={18} /><div><b>Your Genie usage is paused.</b> You've hit the {me.tier_label} limit. Request a higher tier below; access comes back as soon as an admin approves.</div></div>
              )}
              {me.status === 'blocked_shared' && (
                <div className="banner red"><ShieldAlert size={18} /><div><b>The workspace's shared Genie pool is exhausted.</b> This affects everyone, whatever their tier, and only an admin can raise the shared pool.</div></div>
              )}
              {me.status === 'warning' && (
                <div className="banner amber"><Info size={18} /><div>You've used {Math.round(me.pct * 100)}% of your monthly limit, and the budget alert has fired. At this pace you'll be paused before month end.</div></div>
              )}
              {me.status === 'ok' && me.temporary && (
                <div className="banner green"><CheckCircle2 size={18} /><div>You're on a <b>temporary {me.tier_label}</b> grant, which reverts automatically at month end.</div></div>
              )}
            </div>
          </div>

          <div className="card">
            <h3>Usage history</h3>
            <table className="t">
              <tbody>
                {(me.history || []).map((h) => (
                  <tr key={h.month}><td>{new Date(h.month + '-01').toLocaleString('en', { month: 'long' })}</td><td className="num" style={{ textAlign: 'right' }}>{usd(h.spend)}</td></tr>
                ))}
                <tr><td><b>October (so far)</b></td><td className="num" style={{ textAlign: 'right' }}><b>{usd(me.mtd)}</b></td></tr>
              </tbody>
            </table>
          </div>
        </div>

        <div className="grid" style={{ alignContent: 'start' }}>
          <div className="card">
            <h3>Request a higher limit</h3>
            <p className="hint">Approval adds you to that tier's group, and the per-user budget override for the group takes effect immediately.</p>
            {pending ? (
              <div className="banner blue"><Clock size={18} /><div>Request for <b>{TIER[pending.to_tier].label}</b> is <b>awaiting admin approval</b>.<div className="tiny" style={{ marginTop: 4 }}>“{pending.reason || 'No reason given'}”</div></div></div>
            ) : higher.length === 0 ? (
              <div className="banner green"><CheckCircle2 size={18} /><div>You're already on the highest tier.</div></div>
            ) : (
              <>
                <div className="tier-opts">
                  {TIER_ORDER.map((t) => {
                    const lim = ov.tiers[t].limit
                    const cur = t === me.tier
                    return (
                      <button key={t} className={`tier-opt ${target === t ? 'on' : ''}`} disabled={!higher.includes(t)} onClick={() => setTarget(t)}>
                        <TierBadge tier={t} />
                        <span className="small muted">{ov.tiers[t].persona}{cur ? ' · current' : ''}</span>
                        <span className="lim num">{usd(lim, 0)}<span className="muted tiny">/mo</span></span>
                      </button>
                    )
                  })}
                </div>
                <label className="fl">Duration</label>
                <div className="seg">
                  <button className={duration === 'this_month' ? 'on' : ''} onClick={() => setDuration('this_month')}>This month only</button>
                  <button className={duration === 'ongoing' ? 'on' : ''} onClick={() => setDuration('ongoing')}>Ongoing</button>
                </div>
                <label className="fl">Business justification</label>
                <textarea value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Building the Q4 revenue forecast pack for the exec offsite" />
                <button className="btn primary" style={{ marginTop: 12, width: '100%', justifyContent: 'center' }} disabled={!target || busy} onClick={submit}>
                  <ArrowUpRight size={16} /> Submit request
                </button>
              </>
            )}
          </div>

          <div className="card">
            <h3>My requests</h3>
            <div className="list">
              {(detail?.requests || []).length === 0 && <div className="muted small" style={{ padding: '10px 0' }}>No requests yet.</div>}
              {(detail?.requests || []).map((r) => (
                <div className="li" key={r.id}>
                  {r.status === 'approved' ? <CheckCircle2 size={18} color="var(--green)" /> : r.status === 'denied' ? <XCircle size={18} color="var(--red)" /> : <Clock size={18} color="var(--blue)" />}
                  <div style={{ flex: 1 }}>
                    <div className="small"><b>{TIER[r.from_tier].short} → {TIER[r.to_tier].short}</b> · {r.duration === 'this_month' ? 'this month' : 'ongoing'}</div>
                    <div className="tiny muted">{r.status}{r.decided_by ? ` by ${r.decided_by}` : ''}{r.note ? ` · “${r.note}”` : ''}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>

        </div>
      </div>
    </div>
  )
}
