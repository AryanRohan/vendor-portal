import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import { IconArrowLeft } from './icons.jsx'
import { fmtTime } from './VendorOnboarding.jsx'

const PO_TABS = [
  { id: '', label: 'All' },
  { id: 'draft', label: 'Draft' },
  { id: 'pending_approval', label: 'Pending approval' },
  { id: 'approved', label: 'Approved' },
  { id: 'issued', label: 'Issued' },
  { id: 'acknowledged', label: 'Acknowledged' },
  { id: 'cancelled', label: 'Cancelled' },
]

function poStatusLabel(status) {
  const map = {
    draft: 'Draft',
    pending_approval: 'Pending approval',
    approved: 'Approved',
    issued: 'Issued',
    acknowledged: 'Acknowledged',
    cancelled: 'Cancelled',
  }
  return map[status] || status
}

function poDotClass(status) {
  if (status === 'issued' || status === 'acknowledged' || status === 'approved') return 'active'
  if (status === 'pending_approval') return 'warn'
  if (status === 'cancelled') return 'revoked'
  return ''
}

function PoStatus({ status }) {
  return (
    <span className="status-text">
      <span className={`status-dot ${poDotClass(status)}`} />
      <span>{poStatusLabel(status)}</span>
    </span>
  )
}

function approvalDotClass(decision) {
  if (decision === 'approved') return 'active'
  if (decision === 'pending') return 'warn'
  if (decision === 'rejected') return 'revoked'
  return ''
}

function fmtMoney(value) {
  const num = Number(value)
  if (!Number.isFinite(num)) return '0.00'
  return num.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function PoDetailPanel({ poId, me, onBack, onChanged }) {
  const [detail, setDetail] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [note, setNote] = useState('')
  const [cancelReason, setCancelReason] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      setDetail(await api(`/purchase-orders/${poId}`))
      setError('')
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [poId])

  useEffect(() => { load() }, [load])

  async function runAction(path, body, successMsg) {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const updated = await api(path, { method: 'POST', body })
      setDetail(updated)
      setNote('')
      setCancelReason('')
      setNotice(successMsg)
      if (onChanged) await onChanged()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (loading) return <div className="empty-state">Loading purchase order</div>
  if (!detail) {
    return (
      <div>
        <button type="button" className="btn btn-sm" onClick={onBack}>
          <IconArrowLeft /><span>All purchase orders</span>
        </button>
        <div role="alert" className="notice error" style={{ marginTop: '16px' }}>
          {error || 'Purchase order not found'}
        </div>
      </div>
    )
  }

  const { po, versions, approvals, requires_approval: requiresApproval, approval_threshold: threshold } = detail
  const current = versions.find((v) => v.version_no === po.current_version_no) || versions[0]
  const isProc = me.role === 'procurement'
  const isFinance = me.role === 'finance'
  const isVendor = me.role === 'vendor'
  const pendingApproval = approvals?.find((a) => a.decision === 'pending')
  const isSelf = pendingApproval
    ? po.created_by === me.id || pendingApproval.requested_by === me.id
    : po.created_by === me.id

  return (
    <div className="enter">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
        <button type="button" className="btn btn-sm" onClick={onBack}>
          <IconArrowLeft />
          <span>All purchase orders</span>
        </button>
        <PoStatus status={po.status} />
      </div>

      {error && <div role="alert" className="notice error">{error}</div>}
      {notice && <div role="status" className="notice success">{notice}</div>}

      <div className="split-grid">
        <div>
          <div className="card">
            <div className="card-head">
              <div>
                <h2 style={{ fontSize: '18px' }}>{po.po_code}</h2>
                <p>{po.rfq_title}</p>
              </div>
              <div className="mono" style={{ fontSize: '18px', fontWeight: 600 }}>
                {fmtMoney(po.total_amount)}
              </div>
            </div>

            {po.cancel_reason && (
              <div className="notice error">
                <strong>Cancelled:</strong> {po.cancel_reason}
              </div>
            )}

            {!isVendor && po.status === 'draft' && requiresApproval && (
              <div className="notice warn">
                Above the approval threshold (<span className="mono">{fmtMoney(threshold)}</span>) — finance approval is required before issuing this order.
              </div>
            )}

            <dl className="kv-list">
              <dt>Vendor</dt>
              <dd>
                <span style={{ fontWeight: 500 }}>{po.vendor_name}</span>{' '}
                <span className="mono muted" style={{ fontSize: '12px' }}>{po.vendor_code}</span>
              </dd>
              <dt>Source RFQ</dt>
              <dd className="mono">{po.rfq_code}</dd>
              <dt>Version</dt>
              <dd className="mono">v{po.current_version_no}</dd>
              {current && (
                <>
                  <dt>Delivery lead time</dt>
                  <dd className="num">{current.delivery_days} day{current.delivery_days === 1 ? '' : 's'}</dd>
                </>
              )}
              {current?.notes && (
                <>
                  <dt>Notes</dt>
                  <dd>{current.notes}</dd>
                </>
              )}
              <dt>Created</dt>
              <dd className="num">{fmtTime(po.created_at)}</dd>
              {po.issued_at && (
                <>
                  <dt>Issued</dt>
                  <dd className="num">{fmtTime(po.issued_at)}</dd>
                </>
              )}
            </dl>

            {isProc && po.status === 'draft' && (
              <div className="action-bar">
                {requiresApproval ? (
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={busy}
                    onClick={() => runAction(`/purchase-orders/${po.id}/submit-approval`, undefined, 'Submitted for finance approval')}
                  >
                    Submit for approval
                  </button>
                ) : (
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={busy}
                    onClick={() => runAction(`/purchase-orders/${po.id}/issue`, undefined, 'Purchase order issued to vendor')}
                  >
                    Issue order
                  </button>
                )}
              </div>
            )}

            {isProc && po.status === 'approved' && (
              <div className="action-bar">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={busy}
                  onClick={() => runAction(`/purchase-orders/${po.id}/issue`, undefined, 'Purchase order issued to vendor')}
                >
                  Issue order
                </button>
              </div>
            )}

            {isFinance && po.status === 'pending_approval' && (
              <div style={{ marginTop: '20px', paddingTop: '20px', borderTop: '1px solid var(--border)' }}>
                {isSelf ? (
                  <div className="notice warn" style={{ marginBottom: 0 }}>
                    You created or submitted this order, so another finance approver must review it.
                  </div>
                ) : (
                  <>
                    <label className="field">
                      <span className="field-label">Approval note or rejection reason</span>
                      <textarea
                        value={note}
                        onChange={(e) => setNote(e.target.value)}
                        placeholder="Optional to approve, required to reject"
                      />
                    </label>
                    <div className="action-bar" style={{ marginTop: 0 }}>
                      <button
                        type="button"
                        className="btn btn-primary"
                        disabled={busy}
                        onClick={() => runAction(`/purchase-orders/${po.id}/approve`, { note: note.trim() || null }, 'Purchase order approved')}
                      >
                        Approve order
                      </button>
                      <button
                        type="button"
                        className="btn btn-danger"
                        disabled={busy}
                        onClick={() => {
                          if (!note.trim()) {
                            setError('Enter a reason before rejecting this purchase order')
                            return
                          }
                          runAction(`/purchase-orders/${po.id}/reject`, { reason: note.trim() }, 'Purchase order returned to draft')
                        }}
                      >
                        Reject to draft
                      </button>
                    </div>
                  </>
                )}
              </div>
            )}

            {isProc && ['draft', 'pending_approval', 'approved'].includes(po.status) && (
              <div style={{ marginTop: '20px', paddingTop: '20px', borderTop: '1px solid var(--border)' }}>
                <label className="field">
                  <span className="field-label">Cancel reason</span>
                  <input
                    type="text"
                    value={cancelReason}
                    onChange={(e) => setCancelReason(e.target.value)}
                    placeholder="Required to cancel this order"
                  />
                </label>
                <button
                  type="button"
                  className="btn btn-danger btn-sm"
                  disabled={busy}
                  onClick={() => {
                    if (!cancelReason.trim()) {
                      setError('Enter a reason before cancelling this purchase order')
                      return
                    }
                    runAction(`/purchase-orders/${po.id}/cancel`, { reason: cancelReason.trim() }, 'Purchase order cancelled')
                  }}
                >
                  Cancel order
                </button>
              </div>
            )}
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h2>Order items</h2>
                <p>Snapshot from winning quotation (v{po.current_version_no})</p>
              </div>
            </div>

            {!current?.items?.length ? (
              <div className="empty-state">No line items recorded</div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Description</th>
                      <th>Quantity</th>
                      <th>Unit</th>
                      <th style={{ textAlign: 'right' }}>Unit price</th>
                      <th style={{ textAlign: 'right' }}>Line total</th>
                    </tr>
                  </thead>
                  <tbody>
                    {current.items.map((it) => (
                      <tr key={it.id}>
                        <td className="mono muted">{it.line_order}</td>
                        <td style={{ fontWeight: 500 }}>{it.description}</td>
                        <td className="mono">{it.quantity}</td>
                        <td className="secondary">{it.unit}</td>
                        <td className="mono" style={{ textAlign: 'right' }}>{fmtMoney(it.unit_price)}</td>
                        <td className="mono" style={{ textAlign: 'right', fontWeight: 500 }}>{fmtMoney(it.line_total)}</td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot>
                    <tr>
                      <td colSpan={5} style={{ textAlign: 'right', fontWeight: 500 }}>Total</td>
                      <td className="mono" style={{ textAlign: 'right', fontWeight: 600 }}>{fmtMoney(current.total_amount)}</td>
                    </tr>
                  </tfoot>
                </table>
              </div>
            )}
          </div>
        </div>

        <div>
          {!isVendor && (
            <div className="card">
              <div className="card-head">
                <div>
                  <h2>Approvals</h2>
                  <p>Threshold {fmtMoney(threshold)}</p>
                </div>
              </div>
              {!approvals?.length ? (
                <div className="empty-state">No approval requests yet</div>
              ) : (
                <ul className="timeline">
                  {approvals.map((a) => (
                    <li key={a.id}>
                      <div className="timeline-head">
                        <div>
                          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                            <span className="status-text">
                              <span className={`status-dot ${approvalDotClass(a.decision)}`} />
                              <span style={{ textTransform: 'capitalize', fontWeight: 500 }}>{a.decision}</span>
                            </span>
                            <span className="mono muted" style={{ fontSize: '12px' }}>v{a.version_no}</span>
                          </div>
                          <div className="muted" style={{ fontSize: '12px', marginTop: '2px' }}>
                            Requested by {a.requested_by_name || 'User'} · {fmtTime(a.requested_at)}
                          </div>
                          {a.decided_at && (
                            <div className="muted" style={{ fontSize: '12px' }}>
                              Reviewed by {a.decided_by_name || 'User'} · {fmtTime(a.decided_at)}
                            </div>
                          )}
                          {a.note && (
                            <p className="secondary" style={{ fontSize: '13px', margin: '6px 0 0' }}>{a.note}</p>
                          )}
                        </div>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          <div className="card">
            <div className="card-head">
              <div>
                <h2>Versions</h2>
                <p>{versions.length} version{versions.length === 1 ? '' : 's'}</p>
              </div>
            </div>
            <ul className="timeline">
              {versions.map((v) => (
                <li key={v.id}>
                  <div className="timeline-head">
                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                        <span className="mono" style={{ fontWeight: 600 }}>v{v.version_no}</span>
                        {v.version_no === po.current_version_no && <span className="tag">Current</span>}
                        <span className="mono">{fmtMoney(v.total_amount)}</span>
                      </div>
                      <div className="num muted" style={{ fontSize: '12px', marginTop: '2px' }}>
                        {v.delivery_days}d delivery · {fmtTime(v.created_at)}
                      </div>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
    </div>
  )
}

export default function PurchaseOrdersView({ me, initialPoId, onClearInitialPo }) {
  const isVendor = me.role === 'vendor'
  const [rows, setRows] = useState([])
  const [summary, setSummary] = useState({ total: 0, by_status: {} })
  const [statusFilter, setStatusFilter] = useState('')
  const [q, setQ] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selectedId, setSelectedId] = useState(initialPoId || null)

  useEffect(() => {
    if (initialPoId) {
      setSelectedId(initialPoId)
    }
  }, [initialPoId])

  const load = useCallback(async () => {
    setLoading(true)
    const params = new URLSearchParams()
    if (statusFilter) params.set('status', statusFilter)
    if (q.trim()) params.set('q', q.trim())
    try {
      const [list, sum] = await Promise.all([
        api(`/purchase-orders?${params.toString()}`),
        isVendor ? Promise.resolve(null) : api('/purchase-orders/summary'),
      ])
      setRows(list)
      if (sum) setSummary(sum)
      setError('')
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [statusFilter, q, isVendor])

  useEffect(() => { load() }, [load])

  if (selectedId) {
    return (
      <PoDetailPanel
        poId={selectedId}
        me={me}
        onBack={() => {
          setSelectedId(null)
          onClearInitialPo?.()
          load()
        }}
        onChanged={load}
      />
    )
  }

  const tabs = isVendor
    ? PO_TABS.filter((t) => ['', 'issued', 'acknowledged', 'cancelled'].includes(t.id))
    : PO_TABS

  return (
    <div className="enter">
      {!isVendor && (
        <div className="stat-grid">
          <div className="stat-card">
            <div className="stat-label">Total orders</div>
            <div className="stat-value">{summary.total}</div>
            <div className="stat-meta">{summary.by_status.cancelled || 0} cancelled</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Pending approval</div>
            <div className="stat-value">{summary.by_status.pending_approval || 0}</div>
            <div className="stat-meta">{summary.by_status.draft || 0} draft · {summary.by_status.approved || 0} approved</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Issued</div>
            <div className="stat-value">{(summary.by_status.issued || 0) + (summary.by_status.acknowledged || 0)}</div>
            <div className="stat-meta">{summary.by_status.acknowledged || 0} acknowledged</div>
          </div>
        </div>
      )}

      {error && <div role="alert" className="notice error">{error}</div>}

      <div className="card">
        <div className="card-head">
          <div className="filter-tabs" style={{ marginBottom: 0 }}>
            {tabs.map((t) => {
              const count = isVendor ? null : t.id === '' ? summary.total : (summary.by_status[t.id] || 0)
              return (
                <button
                  key={t.id || 'all'}
                  type="button"
                  className={`filter-tab ${statusFilter === t.id ? 'active' : ''}`}
                  onClick={() => setStatusFilter(t.id)}
                >
                  <span>{t.label}</span>
                  {count !== null && <span className="filter-count">{count}</span>}
                </button>
              )
            })}
          </div>
          <input
            type="text"
            aria-label="Search purchase orders"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search"
            style={{ width: '200px' }}
          />
        </div>

        {loading ? (
          <div className="empty-state">Loading purchase orders</div>
        ) : rows.length === 0 ? (
          <div className="empty-state">
            {isVendor
              ? 'No purchase orders have been issued to your company yet'
              : 'No purchase orders match this view'}
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>PO code</th>
                  <th>RFQ</th>
                  {!isVendor && <th>Vendor</th>}
                  <th>Version</th>
                  <th style={{ textAlign: 'right' }}>Total</th>
                  <th>Status</th>
                  <th>Updated</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((po) => (
                  <tr
                    key={po.id}
                    className="clickable-row"
                    onClick={() => setSelectedId(po.id)}
                  >
                    <td className="mono">
                      <button type="button" className="link-btn" onClick={() => setSelectedId(po.id)}>
                        {po.po_code}
                      </button>
                    </td>
                    <td>
                      <div style={{ fontWeight: 500 }}>{po.rfq_title}</div>
                      <div className="mono muted" style={{ fontSize: '12px' }}>{po.rfq_code}</div>
                    </td>
                    {!isVendor && (
                      <td>
                        <div>{po.vendor_name}</div>
                        <div className="mono muted" style={{ fontSize: '12px' }}>{po.vendor_code}</div>
                      </td>
                    )}
                    <td className="mono secondary">v{po.current_version_no}</td>
                    <td className="mono" style={{ textAlign: 'right', fontWeight: 500 }}>
                      {fmtMoney(po.total_amount)}
                    </td>
                    <td><PoStatus status={po.status} /></td>
                    <td className="num secondary">{fmtTime(po.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
