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

function PoItemsTable({ items, totalAmount }) {
  if (!items?.length) return <div className="empty-state">No line items recorded</div>
  return (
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
          {items.map((it, idx) => (
            <tr key={it.id || idx}>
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
            <td className="mono" style={{ textAlign: 'right', fontWeight: 600 }}>{fmtMoney(totalAmount)}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  )
}

function RevisePoForm({ current, onCancel, onSubmit, busy }) {
  const [deliveryDays, setDeliveryDays] = useState(String(current.delivery_days))
  const [notes, setNotes] = useState(current.notes || '')
  const [changeReason, setChangeReason] = useState('')
  const [items, setItems] = useState(() =>
    current.items.map((it) => ({
      rfq_item_id: it.rfq_item_id,
      description: it.description,
      quantity: String(it.quantity),
      unit: it.unit,
      unit_price: String(it.unit_price),
    }))
  )

  function updateItem(idx, key, val) {
    setItems((prev) => prev.map((row, i) => (i === idx ? { ...row, [key]: val } : row)))
  }

  function addItem() {
    setItems((prev) => [...prev, { rfq_item_id: null, description: '', quantity: '1', unit: 'pcs', unit_price: '0.00' }])
  }

  function removeItem(idx) {
    setItems((prev) => (prev.length > 1 ? prev.filter((_, i) => i !== idx) : prev))
  }

  const previewTotal = items.reduce((sum, it) => {
    const q = Number(it.quantity)
    const p = Number(it.unit_price)
    if (!Number.isFinite(q) || !Number.isFinite(p) || q < 0 || p < 0) return sum
    return sum + q * p
  }, 0)

  function handleSubmit(e) {
    e.preventDefault()
    onSubmit({
      delivery_days: Number(deliveryDays),
      notes: notes.trim() || null,
      change_reason: changeReason.trim(),
      items: items.map((it) => ({
        rfq_item_id: it.rfq_item_id || null,
        description: it.description.trim(),
        quantity: Number(it.quantity).toFixed(2),
        unit: it.unit.trim(),
        unit_price: Number(it.unit_price).toFixed(2),
      })),
    })
  }

  return (
    <form onSubmit={handleSubmit} className="card">
      <div className="card-head">
        <div>
          <h2>Revise purchase order (creates v{current.version_no + 1})</h2>
          <p>Previous version v{current.version_no} stays preserved. Vendor acknowledgement resets.</p>
        </div>
        <button type="button" className="btn btn-sm" onClick={addItem}>Add item</button>
      </div>

      <div className="table-wrap" style={{ marginBottom: '16px' }}>
        <table>
          <thead>
            <tr>
              <th>Description</th>
              <th style={{ width: '100px' }}>Quantity</th>
              <th style={{ width: '80px' }}>Unit</th>
              <th style={{ width: '130px' }}>Unit price</th>
              <th style={{ width: '120px', textAlign: 'right' }}>Line total</th>
              <th style={{ width: '72px' }}></th>
            </tr>
          </thead>
          <tbody>
            {items.map((it, idx) => {
              const lineTotal = Number(it.quantity) * Number(it.unit_price)
              return (
                <tr key={idx}>
                  <td>
                    <input
                      type="text"
                      required
                      value={it.description}
                      onChange={(e) => updateItem(idx, 'description', e.target.value)}
                    />
                  </td>
                  <td>
                    <input
                      type="number"
                      required
                      min="0.01"
                      step="0.01"
                      value={it.quantity}
                      onChange={(e) => updateItem(idx, 'quantity', e.target.value)}
                    />
                  </td>
                  <td>
                    <input
                      type="text"
                      required
                      value={it.unit}
                      onChange={(e) => updateItem(idx, 'unit', e.target.value)}
                    />
                  </td>
                  <td>
                    <input
                      type="number"
                      required
                      min="0"
                      step="0.01"
                      value={it.unit_price}
                      onChange={(e) => updateItem(idx, 'unit_price', e.target.value)}
                    />
                  </td>
                  <td className="mono secondary" style={{ textAlign: 'right' }}>
                    {Number.isFinite(lineTotal) ? fmtMoney(lineTotal) : '—'}
                  </td>
                  <td>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      disabled={items.length === 1}
                      onClick={() => removeItem(idx)}
                    >
                      Remove
                    </button>
                  </td>
                </tr>
              )
            })}
          </tbody>
          <tfoot>
            <tr>
              <td colSpan={4} style={{ textAlign: 'right', fontWeight: 500 }}>Revised total</td>
              <td className="mono" style={{ textAlign: 'right', fontWeight: 600 }}>{fmtMoney(previewTotal)}</td>
              <td></td>
            </tr>
          </tfoot>
        </table>
      </div>

      <div className="form-grid-2">
        <label className="field">
          <span className="field-label">Delivery lead time (days)</span>
          <input
            type="number"
            required
            min="1"
            max="3650"
            step="1"
            value={deliveryDays}
            onChange={(e) => setDeliveryDays(e.target.value)}
          />
        </label>
        <label className="field">
          <span className="field-label">Notes (optional)</span>
          <input
            type="text"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Delivery instructions or terms"
          />
        </label>
      </div>

      <label className="field">
        <span className="field-label">Reason for change (required)</span>
        <textarea
          required
          value={changeReason}
          onChange={(e) => setChangeReason(e.target.value)}
          placeholder="Explain what changed from the previous version"
        />
      </label>

      <div className="action-bar" style={{ marginTop: 0 }}>
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy ? 'Creating revision' : `Create revision v${current.version_no + 1}`}
        </button>
        <button type="button" className="btn" disabled={busy} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  )
}

function PoDetailPanel({ poId, me, onBack, onChanged }) {
  const [detail, setDetail] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [note, setNote] = useState('')
  const [cancelReason, setCancelReason] = useState('')
  const [revising, setRevising] = useState(false)
  const [openVer, setOpenVer] = useState(null)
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
      setNotice(typeof successMsg === 'function' ? successMsg(updated) : successMsg)
      if (onChanged) await onChanged()
      return updated
    } catch (e) {
      setError(e.message)
      return null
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

            {po.status === 'acknowledged' && (
              <div className="notice success">
                <strong>Acknowledged</strong> version <span className="mono">v{po.acknowledged_version_no || po.current_version_no}</span>
                {po.acknowledged_at ? ` on ${fmtTime(po.acknowledged_at)}` : ''}.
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
              {current?.change_reason && (
                <>
                  <dt>Last change reason</dt>
                  <dd>{current.change_reason}</dd>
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

            {isVendor && po.status === 'issued' && (
              <div className="action-bar">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={busy}
                  onClick={() => runAction(`/purchase-orders/${po.id}/acknowledge`, undefined, `Acknowledged version v${po.current_version_no}`)}
                >
                  Acknowledge order (v{po.current_version_no})
                </button>
              </div>
            )}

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

            {isProc && ['issued', 'acknowledged'].includes(po.status) && !revising && (
              <div className="action-bar">
                <button
                  type="button"
                  className="btn"
                  disabled={busy}
                  onClick={() => { setRevising(true); setError(''); setNotice('') }}
                >
                  Revise order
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

          {revising && isProc && ['issued', 'acknowledged'].includes(po.status) && current && (
            <RevisePoForm
              current={current}
              busy={busy}
              onCancel={() => setRevising(false)}
              onSubmit={async (payload) => {
                const updated = await runAction(
                  `/purchase-orders/${po.id}/revise`,
                  payload,
                  (res) =>
                    res.po.status === 'draft'
                      ? `Created v${res.po.current_version_no}. Moved to draft because the revised total exceeds the approval threshold.`
                      : `Created v${res.po.current_version_no} and re-issued. Vendor must acknowledge again.`
                )
                if (updated) setRevising(false)
              }}
            />
          )}

          <div className="card">
            <div className="card-head">
              <div>
                <h2>Order items</h2>
                <p>Current version v{po.current_version_no}</p>
              </div>
            </div>
            <PoItemsTable items={current?.items} totalAmount={current?.total_amount ?? po.total_amount} />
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
              {versions.map((v) => {
                const isOpen = openVer === v.version_no
                return (
                  <li key={v.id}>
                    <div className="timeline-head" style={{ alignItems: 'center' }}>
                      <div>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                          <span className="mono" style={{ fontWeight: 600 }}>v{v.version_no}</span>
                          {v.version_no === po.current_version_no && <span className="tag">Current</span>}
                          {v.acknowledged_at && <span className="tag">Acknowledged</span>}
                          <span className="mono">{fmtMoney(v.total_amount)}</span>
                        </div>
                        <div className="num muted" style={{ fontSize: '12px', marginTop: '2px' }}>
                          {v.delivery_days}d delivery · {fmtTime(v.created_at)}
                        </div>
                        {v.acknowledged_at && (
                          <div className="num muted" style={{ fontSize: '12px' }}>
                            Accepted {fmtTime(v.acknowledged_at)}
                          </div>
                        )}
                      </div>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        onClick={() => setOpenVer(isOpen ? null : v.version_no)}
                      >
                        {isOpen ? 'Hide' : 'Items'}
                      </button>
                    </div>
                    {v.change_reason && (
                      <p className="secondary" style={{ fontSize: '13px', margin: '6px 0 0' }}>
                        {v.change_reason}
                      </p>
                    )}
                    {isOpen && (
                      <div style={{ marginTop: '10px' }}>
                        <PoItemsTable items={v.items} totalAmount={v.total_amount} />
                      </div>
                    )}
                  </li>
                )
              })}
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
