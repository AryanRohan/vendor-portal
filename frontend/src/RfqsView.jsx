import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import { IconArrowLeft } from './icons.jsx'
import { StatusLabel, fmtTime } from './VendorOnboarding.jsx'

const RFQ_TABS = [
  { id: '', label: 'All' },
  { id: 'draft', label: 'Draft' },
  { id: 'open', label: 'Open' },
  { id: 'cancelled', label: 'Cancelled' },
]

function rfqDotClass(status) {
  if (status === 'open') return 'active'
  if (status === 'cancelled') return 'revoked'
  return ''
}

function RfqStatus({ status }) {
  return (
    <span className="status-text">
      <span className={`status-dot ${rfqDotClass(status)}`} />
      <span style={{ textTransform: 'capitalize' }}>{status}</span>
    </span>
  )
}

function toDatetimeLocalValue(iso) {
  if (!iso) {
    const d = new Date(Date.now() + 7 * 86400000)
    d.setMinutes(0, 0, 0)
    const pad = (n) => String(n).padStart(2, '0')
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:00`
  }
  const d = new Date(iso)
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function RfqForm({ initial, onCancel, onSaved }) {
  const isEdit = Boolean(initial)
  const [title, setTitle] = useState(initial?.rfq.title || '')
  const [description, setDescription] = useState(initial?.rfq.description || '')
  const [deadline, setDeadline] = useState(toDatetimeLocalValue(initial?.rfq.deadline))
  const [items, setItems] = useState(
    initial?.items?.length
      ? initial.items.map((it) => ({ description: it.description, quantity: String(it.quantity), unit: it.unit }))
      : [{ description: '', quantity: '1', unit: 'pcs' }]
  )
  const [selectedVendors, setSelectedVendors] = useState(
    () => new Set((initial?.invitations || []).map((inv) => inv.vendor_id))
  )
  const [approvedVendors, setApprovedVendors] = useState([])
  const [vendorSearch, setVendorSearch] = useState('')
  const [loadingVendors, setLoadingVendors] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    api('/vendors?status=approved&limit=100')
      .then((rows) => setApprovedVendors(rows))
      .catch((e) => setError(e.message))
      .finally(() => setLoadingVendors(false))
  }, [])

  function updateItem(idx, key, val) {
    setItems((prev) => prev.map((row, i) => (i === idx ? { ...row, [key]: val } : row)))
  }

  function addItem() {
    setItems((prev) => [...prev, { description: '', quantity: '1', unit: 'pcs' }])
  }

  function removeItem(idx) {
    setItems((prev) => (prev.length > 1 ? prev.filter((_, i) => i !== idx) : prev))
  }

  function toggleVendor(id) {
    setSelectedVendors((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')

    const cleanItems = items
      .filter((it) => it.description.trim() || it.unit.trim())
      .map((it) => ({
        description: it.description.trim(),
        quantity: Number(it.quantity),
        unit: it.unit.trim(),
      }))

    const body = {
      title: title.trim(),
      description: description.trim() || null,
      deadline: new Date(deadline).toISOString(),
      items: cleanItems,
      vendor_ids: Array.from(selectedVendors),
    }

    try {
      const saved = isEdit
        ? await api(`/rfqs/${initial.rfq.id}`, { method: 'PATCH', body })
        : await api('/rfqs', { method: 'POST', body })
      await onSaved(saved.rfq.id)
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  const filteredVendors = approvedVendors.filter((v) => {
    const q = vendorSearch.trim().toLowerCase()
    if (!q) return true
    return (
      v.name.toLowerCase().includes(q) ||
      v.vendor_code.toLowerCase().includes(q) ||
      v.tax_id.toLowerCase().includes(q)
    )
  })

  return (
    <div className="enter">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
        <button type="button" className="btn btn-sm" onClick={onCancel}>
          <IconArrowLeft />
          <span>Back</span>
        </button>
      </div>

      {error && <div role="alert" className="notice error">{error}</div>}

      <form onSubmit={submit} className="split-grid">
        <div>
          <div className="card">
            <div className="card-head">
              <div>
                <h2>{isEdit ? `Edit ${initial.rfq.rfq_code}` : 'New draft RFQ'}</h2>
                <p>Line items, deadline, and invited approved vendors can be edited until published</p>
              </div>
            </div>

            <label className="field">
              <span className="field-label">Title</span>
              <input
                type="text"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Q1 office hardware"
              />
            </label>

            <label className="field">
              <span className="field-label">Description</span>
              <textarea
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Delivery requirements, specifications, or notes"
              />
            </label>

            <label className="field" style={{ maxWidth: '280px' }}>
              <span className="field-label">Deadline (local time, stored in UTC)</span>
              <input
                type="datetime-local"
                required
                value={deadline}
                onChange={(e) => setDeadline(e.target.value)}
              />
            </label>
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h2>Line items</h2>
                <p>{items.length} row{items.length === 1 ? '' : 's'}</p>
              </div>
              <button type="button" className="btn btn-sm" onClick={addItem}>
                Add item
              </button>
            </div>

            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Description</th>
                    <th style={{ width: '120px' }}>Quantity</th>
                    <th style={{ width: '110px' }}>Unit</th>
                    <th style={{ width: '80px' }}></th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((it, idx) => (
                    <tr key={idx}>
                      <td>
                        <input
                          type="text"
                          required
                          value={it.description}
                          onChange={(e) => updateItem(idx, 'description', e.target.value)}
                          placeholder="Laptop 14-inch"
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
                          placeholder="pcs"
                        />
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
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        <div>
          <div className="card">
            <div className="card-head">
              <div>
                <h2>Invite approved vendors</h2>
                <p>{selectedVendors.size} selected</p>
              </div>
            </div>

            <input
              type="text"
              aria-label="Filter approved vendors"
              value={vendorSearch}
              onChange={(e) => setVendorSearch(e.target.value)}
              placeholder="Search approved vendors"
              style={{ marginBottom: '12px' }}
            />

            {loadingVendors ? (
              <div className="empty-state">Loading approved vendors</div>
            ) : approvedVendors.length === 0 ? (
              <div className="empty-state">No approved vendors available to invite</div>
            ) : filteredVendors.length === 0 ? (
              <div className="empty-state">No matching approved vendors</div>
            ) : (
              <div>
                {filteredVendors.map((v) => (
                  <label
                    key={v.id}
                    className="check-row"
                    style={{
                      padding: '8px 0',
                      margin: 0,
                      borderTop: '1px solid var(--border)',
                      justifyContent: 'space-between',
                    }}
                  >
                    <span style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <input
                        type="checkbox"
                        checked={selectedVendors.has(v.id)}
                        onChange={() => toggleVendor(v.id)}
                      />
                      <span style={{ color: 'var(--ink)', fontWeight: 500 }}>{v.name}</span>
                    </span>
                    <span className="mono muted" style={{ fontSize: '12px' }}>{v.vendor_code}</span>
                  </label>
                ))}
              </div>
            )}

            <div className="action-bar" style={{ marginTop: '20px' }}>
              <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
                {busy ? 'Saving' : isEdit ? 'Save changes' : 'Save draft RFQ'}
              </button>
            </div>
          </div>
        </div>
      </form>
    </div>
  )
}

function RfqDetailPanel({ rfqId, me, onBack, onEdit, onChanged }) {
  const [detail, setDetail] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      setDetail(await api(`/rfqs/${rfqId}`))
      setError('')
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [rfqId])

  useEffect(() => { load() }, [load])

  async function publish() {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      setDetail(await api(`/rfqs/${rfqId}/publish`, { method: 'POST' }))
      setNotice('RFQ published. Invited approved vendors can now view it.')
      if (onChanged) await onChanged()
    } catch (e) {
      const extra = e.details && Object.keys(e.details).length
        ? ` (${Object.values(e.details).join('; ')})`
        : ''
      setError(`${e.message}${extra}`)
    } finally {
      setBusy(false)
    }
  }

  async function cancelRfq() {
    if (!reason.trim()) {
      setError('Enter a reason before cancelling this RFQ')
      return
    }
    setBusy(true)
    setError('')
    setNotice('')
    try {
      setDetail(await api(`/rfqs/${rfqId}/cancel`, { method: 'POST', body: { reason: reason.trim() } }))
      setReason('')
      setNotice('RFQ cancelled')
      if (onChanged) await onChanged()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (loading) return <div className="empty-state">Loading RFQ</div>
  if (!detail) {
    return (
      <div>
        <button type="button" className="btn btn-sm" onClick={onBack}>
          <IconArrowLeft /><span>All RFQs</span>
        </button>
        <div role="alert" className="notice error" style={{ marginTop: '16px' }}>{error || 'RFQ not found'}</div>
      </div>
    )
  }

  const { rfq, items, invitations } = detail
  const isProc = me.role === 'procurement'
  const isVendor = me.role === 'vendor'

  return (
    <div className="enter">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
        <button type="button" className="btn btn-sm" onClick={onBack}>
          <IconArrowLeft />
          <span>All RFQs</span>
        </button>
        <RfqStatus status={rfq.status} />
      </div>

      {error && <div role="alert" className="notice error">{error}</div>}
      {notice && <div role="status" className="notice success">{notice}</div>}

      <div className={isVendor ? '' : 'split-grid'}>
        <div>
          <div className="card">
            <div className="card-head">
              <div>
                <h2 style={{ fontSize: '18px' }}>{rfq.title}</h2>
                <p className="mono">{rfq.rfq_code}</p>
              </div>
            </div>

            {rfq.cancel_reason && (
              <div className="notice error">
                <strong>Cancelled:</strong> {rfq.cancel_reason}
              </div>
            )}

            <dl className="kv-list">
              <dt>Deadline</dt><dd className="num">{fmtTime(rfq.deadline)}</dd>
              <dt>Published</dt><dd className="num">{fmtTime(rfq.published_at)}</dd>
              {rfq.description && <><dt>Description</dt><dd>{rfq.description}</dd></>}
            </dl>

            {isProc && rfq.status === 'draft' && (
              <div className="action-bar">
                <button type="button" className="btn btn-primary" disabled={busy} onClick={publish}>
                  Publish RFQ
                </button>
                <button type="button" className="btn" disabled={busy} onClick={() => onEdit(detail)}>
                  Edit draft
                </button>
              </div>
            )}

            {isProc && (rfq.status === 'draft' || rfq.status === 'open') && (
              <div style={{ marginTop: '20px', paddingTop: '20px', borderTop: '1px solid var(--border)' }}>
                <label className="field">
                  <span className="field-label">Cancel reason</span>
                  <input
                    type="text"
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    placeholder="Required to cancel this RFQ"
                  />
                </label>
                <button type="button" className="btn btn-danger btn-sm" disabled={busy} onClick={cancelRfq}>
                  Cancel RFQ
                </button>
              </div>
            )}
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h2>Line items</h2>
                <p>{items.length} item{items.length === 1 ? '' : 's'}</p>
              </div>
            </div>
            {!items.length ? (
              <div className="empty-state">No line items added</div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead><tr><th>#</th><th>Description</th><th>Quantity</th><th>Unit</th></tr></thead>
                  <tbody>
                    {items.map((it) => (
                      <tr key={it.id}>
                        <td className="mono muted">{it.line_order}</td>
                        <td style={{ fontWeight: 500 }}>{it.description}</td>
                        <td className="mono">{it.quantity}</td>
                        <td className="secondary">{it.unit}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>

        {!isVendor && (
          <div className="card">
            <div className="card-head">
              <div>
                <h2>Invited vendors</h2>
                <p>{invitations?.length || 0} invited</p>
              </div>
            </div>
            {!invitations?.length ? (
              <div className="empty-state">No vendors invited yet</div>
            ) : (
              <ul className="timeline">
                {invitations.map((inv) => (
                  <li key={inv.vendor_id}>
                    <div className="timeline-head">
                      <div>
                        <div style={{ fontWeight: 500 }}>{inv.vendor_name}</div>
                        <div className="mono muted" style={{ fontSize: '12px' }}>{inv.vendor_code}</div>
                      </div>
                      <StatusLabel status={inv.vendor_status} />
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

export default function RfqsView({ me }) {
  const isProc = me.role === 'procurement'
  const isVendor = me.role === 'vendor'
  const [rows, setRows] = useState([])
  const [summary, setSummary] = useState({ total: 0, by_status: {} })
  const [statusFilter, setStatusFilter] = useState('')
  const [q, setQ] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [mode, setMode] = useState('list') // list | create | edit | detail
  const [selectedId, setSelectedId] = useState(null)
  const [editingDetail, setEditingDetail] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    const params = new URLSearchParams()
    if (statusFilter) params.set('status', statusFilter)
    if (q.trim()) params.set('q', q.trim())
    try {
      const [list, sum] = await Promise.all([
        api(`/rfqs?${params.toString()}`),
        isVendor ? Promise.resolve(null) : api('/rfqs/summary'),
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

  if (mode === 'create') {
    return (
      <RfqForm
        onCancel={() => setMode('list')}
        onSaved={async (id) => {
          setSelectedId(id)
          setMode('detail')
          await load()
        }}
      />
    )
  }

  if (mode === 'edit' && editingDetail) {
    return (
      <RfqForm
        initial={editingDetail}
        onCancel={() => setMode('detail')}
        onSaved={async (id) => {
          setSelectedId(id)
          setEditingDetail(null)
          setMode('detail')
          await load()
        }}
      />
    )
  }

  if (mode === 'detail' && selectedId) {
    return (
      <RfqDetailPanel
        rfqId={selectedId}
        me={me}
        onBack={() => { setSelectedId(null); setMode('list'); load() }}
        onEdit={(detail) => { setEditingDetail(detail); setMode('edit') }}
        onChanged={load}
      />
    )
  }

  const tabs = isVendor ? RFQ_TABS.filter((t) => t.id !== 'draft') : RFQ_TABS

  return (
    <div className="enter">
      {!isVendor && (
        <div className="stat-grid">
          <div className="stat-card">
            <div className="stat-label">Total RFQs</div>
            <div className="stat-value">{summary.total}</div>
            <div className="stat-meta">{summary.by_status.cancelled || 0} cancelled</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Draft</div>
            <div className="stat-value">{summary.by_status.draft || 0}</div>
            <div className="stat-meta">Not visible to vendors</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Open</div>
            <div className="stat-value">{summary.by_status.open || 0}</div>
            <div className="stat-meta">Published to invited vendors</div>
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
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
            <input
              type="text"
              aria-label="Search RFQs"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Search"
              style={{ width: '200px' }}
            />
            {isProc && (
              <button type="button" className="btn btn-primary" onClick={() => setMode('create')}>
                New RFQ
              </button>
            )}
          </div>
        </div>

        {loading ? (
          <div className="empty-state">Loading RFQs</div>
        ) : rows.length === 0 ? (
          <div className="empty-state">
            {isVendor ? 'No RFQs have been shared with your company yet' : 'No RFQs match this view'}
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Title</th>
                  <th>Items</th>
                  {!isVendor && <th>Invited</th>}
                  <th>Deadline</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr
                    key={r.id}
                    className="clickable-row"
                    onClick={() => { setSelectedId(r.id); setMode('detail') }}
                  >
                    <td className="mono">{r.rfq_code}</td>
                    <td>
                      <button
                        type="button"
                        className="link-btn"
                        onClick={() => { setSelectedId(r.id); setMode('detail') }}
                      >
                        {r.title}
                      </button>
                    </td>
                    <td className="mono secondary">{r.item_count}</td>
                    {!isVendor && <td className="mono secondary">{r.invited_count}</td>}
                    <td className="num secondary">{fmtTime(r.deadline)}</td>
                    <td><RfqStatus status={r.status} /></td>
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
