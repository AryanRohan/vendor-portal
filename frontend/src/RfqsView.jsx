import { Fragment, useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import { IconArrowLeft } from './icons.jsx'
import { StatusLabel, fmtTime } from './VendorOnboarding.jsx'

const RFQ_TABS = [
  { id: '', label: 'All' },
  { id: 'draft', label: 'Draft' },
  { id: 'open', label: 'Open' },
  { id: 'awarded', label: 'Awarded' },
  { id: 'cancelled', label: 'Cancelled' },
]

function rfqDotClass(status) {
  if (status === 'open' || status === 'awarded') return 'active'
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

function fmtMoney(value) {
  const num = Number(value)
  if (!Number.isFinite(num)) return '0.00'
  return num.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function QuotationItemsTable({ items }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Description</th>
            <th>Quantity</th>
            <th>Unit</th>
            <th style={{ textAlign: 'right' }}>Unit price</th>
            <th style={{ textAlign: 'right' }}>Line total</th>
          </tr>
        </thead>
        <tbody>
          {items.map((it) => (
            <tr key={it.rfq_item_id}>
              <td style={{ fontWeight: 500 }}>{it.description}</td>
              <td className="mono">{it.quantity}</td>
              <td className="secondary">{it.unit}</td>
              <td className="mono" style={{ textAlign: 'right' }}>{fmtMoney(it.unit_price)}</td>
              <td className="mono" style={{ textAlign: 'right', fontWeight: 500 }}>{fmtMoney(it.line_total)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function RevisionHistoryList({ revisions, currentRevNo }) {
  const [openRev, setOpenRev] = useState(null)

  if (!revisions || revisions.length === 0) return null

  return (
    <ul className="timeline">
      {revisions.map((rev) => {
        const isCurrent = currentRevNo !== undefined && rev.revision_no === currentRevNo
        const isOpen = openRev === rev.revision_no
        return (
          <li key={rev.revision_no}>
            <div className="timeline-head" style={{ alignItems: 'center' }}>
              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <span className="mono" style={{ fontWeight: 600 }}>v{rev.revision_no}</span>
                  {isCurrent && (
                    <span className="tag">Current</span>
                  )}
                  <span className="mono" style={{ fontWeight: 500 }}>{fmtMoney(rev.total_amount)}</span>
                  <span className="num muted" style={{ fontSize: '12px' }}>{rev.delivery_days}d delivery</span>
                </div>
                <div className="num muted" style={{ fontSize: '12px', marginTop: '2px' }}>
                  Submitted {fmtTime(rev.submitted_at)}
                </div>
              </div>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setOpenRev(isOpen ? null : rev.revision_no)}
              >
                {isOpen ? 'Hide' : 'Items'}
              </button>
            </div>
            {rev.notes && (
              <p className="secondary" style={{ fontSize: '13px', margin: '6px 0 0' }}>
                {rev.notes}
              </p>
            )}
            {isOpen && (
              <div style={{ marginTop: '10px' }}>
                <QuotationItemsTable items={rev.items} />
              </div>
            )}
          </li>
        )
      })}
    </ul>
  )
}

function VendorQuotationSection({ rfq, items, onSubmitted }) {
  const [quotation, setQuotation] = useState(null)
  const [revisions, setRevisions] = useState([])
  const [loading, setLoading] = useState(true)
  const [prices, setPrices] = useState({})
  const [deliveryDays, setDeliveryDays] = useState('14')
  const [notes, setNotes] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const loadQuotation = useCallback(async () => {
    setLoading(true)
    try {
      const [q, revs] = await Promise.all([
        api(`/rfqs/${rfq.id}/quotation`),
        api(`/rfqs/${rfq.id}/quotation/revisions`),
      ])
      setQuotation(q)
      setRevisions(revs)
      const nextPrices = {}
      q.items.forEach((it) => { nextPrices[it.rfq_item_id] = String(it.unit_price) })
      setPrices(nextPrices)
      setDeliveryDays(String(q.delivery_days))
      setNotes(q.notes || '')
      setError('')
    } catch (e) {
      if (e.status === 404) {
        setQuotation(null)
        setRevisions([])
        setPrices(Object.fromEntries(items.map((it) => [it.id, ''])))
      } else {
        setError(e.message)
      }
    } finally {
      setLoading(false)
    }
  }, [rfq.id, items])

  useEffect(() => { loadQuotation() }, [loadQuotation])

  const canSubmit = rfq.status === 'open' && rfq.bids_sealed

  const previewTotal = items.reduce((sum, it) => {
    const p = Number(prices[it.id])
    const qty = Number(it.quantity)
    if (!Number.isFinite(p) || p < 0 || !Number.isFinite(qty)) return sum
    return sum + p * qty
  }, 0)

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const body = {
        delivery_days: Number(deliveryDays),
        notes: notes.trim() || null,
        items: items.map((it) => ({
          rfq_item_id: it.id,
          unit_price: Number(prices[it.id]).toFixed(2),
        })),
      }
      const saved = await api(`/rfqs/${rfq.id}/quotation`, { method: 'PUT', body })
      setQuotation(saved)
      const revs = await api(`/rfqs/${rfq.id}/quotation/revisions`)
      setRevisions(revs)
      setNotice(
        saved.revision_no > 1
          ? `Quotation updated (revision ${saved.revision_no}). Previous revisions are preserved and sealed until the deadline.`
          : 'Quotation submitted. Prices remain sealed until the deadline.'
      )
      if (onSubmitted) await onSubmitted()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h2>Your quotation</h2>
          <p>
            {quotation
              ? `Revision ${quotation.revision_no} · Submitted ${fmtTime(quotation.submitted_at)}`
              : canSubmit
                ? 'Prices are sealed until the RFQ deadline passes'
                : 'No quotation was submitted for this RFQ'}
          </p>
        </div>
        {quotation && (
          <span className="status-text">
            <span className="status-dot active" />
            <span>Submitted</span>
          </span>
        )}
      </div>

      {error && <div role="alert" className="notice error">{error}</div>}
      {notice && <div role="status" className="notice success">{notice}</div>}

      {loading ? (
        <div className="empty-state">Loading quotation</div>
      ) : (
        <>
          {quotation && !canSubmit && (
            <>
              <dl className="kv-list" style={{ marginBottom: '16px' }}>
                <dt>Total amount</dt><dd className="mono" style={{ fontWeight: 600 }}>{fmtMoney(quotation.total_amount)}</dd>
                <dt>Delivery lead time</dt><dd className="num">{quotation.delivery_days} day{quotation.delivery_days === 1 ? '' : 's'}</dd>
                {quotation.notes && <><dt>Notes</dt><dd>{quotation.notes}</dd></>}
              </dl>
              <QuotationItemsTable items={quotation.items} />
            </>
          )}

          {canSubmit && (
            <form onSubmit={submit}>
              <div className="table-wrap" style={{ marginBottom: '16px' }}>
                <table>
                  <thead>
                    <tr>
                      <th>Description</th>
                      <th style={{ width: '100px' }}>Quantity</th>
                      <th style={{ width: '80px' }}>Unit</th>
                      <th style={{ width: '150px' }}>Unit price</th>
                      <th style={{ width: '140px', textAlign: 'right' }}>Line total</th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((it) => {
                      const p = Number(prices[it.id])
                      const lineTotal = Number.isFinite(p) && p >= 0 ? p * Number(it.quantity) : null
                      return (
                        <tr key={it.id}>
                          <td style={{ fontWeight: 500 }}>{it.description}</td>
                          <td className="mono">{it.quantity}</td>
                          <td className="secondary">{it.unit}</td>
                          <td>
                            <input
                              type="number"
                              required
                              min="0"
                              step="0.01"
                              aria-label={`Unit price for ${it.description}`}
                              value={prices[it.id] ?? ''}
                              onChange={(e) => setPrices((prev) => ({ ...prev, [it.id]: e.target.value }))}
                              placeholder="0.00"
                            />
                          </td>
                          <td className="mono secondary" style={{ textAlign: 'right' }}>
                            {lineTotal !== null && prices[it.id] !== '' ? fmtMoney(lineTotal) : '—'}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                  <tfoot>
                    <tr>
                      <td colSpan={4} style={{ textAlign: 'right', fontWeight: 500 }}>Estimated total</td>
                      <td className="mono" style={{ textAlign: 'right', fontWeight: 600 }}>{fmtMoney(previewTotal)}</td>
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
                    placeholder="Warranty, shipping terms, or assumptions"
                  />
                </label>
              </div>

              <div className="action-bar" style={{ marginTop: '4px' }}>
                <button type="submit" className="btn btn-primary" disabled={busy}>
                  {busy ? 'Saving' : quotation ? 'Update quotation' : 'Submit quotation'}
                </button>
              </div>
            </form>
          )}

          {revisions.length > 0 && (
            <div style={{ marginTop: '24px', paddingTop: '20px', borderTop: '1px solid var(--border)' }}>
              <div className="card-head" style={{ marginBottom: '12px' }}>
                <div>
                  <h2 style={{ fontSize: '15px' }}>Revision history</h2>
                  <p>{revisions.length} revision{revisions.length === 1 ? '' : 's'} kept · server clock decides deadline</p>
                </div>
              </div>
              <RevisionHistoryList revisions={revisions} currentRevNo={quotation?.revision_no} />
            </div>
          )}
        </>
      )}
    </div>
  )
}

function InternalBidsSection({ rfq }) {
  const [quotations, setQuotations] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [expanded, setExpanded] = useState(null) // { id, mode: 'items' | 'history' }
  const [historyCache, setHistoryCache] = useState({})
  const [historyLoading, setHistoryLoading] = useState(null)

  useEffect(() => {
    if (rfq.bids_sealed) return
    setLoading(true)
    api(`/rfqs/${rfq.id}/quotations`)
      .then((rows) => { setQuotations(rows); setError('') })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false))
  }, [rfq.id, rfq.bids_sealed])

  async function toggleHistory(quotationId) {
    if (expanded?.id === quotationId && expanded.mode === 'history') {
      setExpanded(null)
      return
    }
    setExpanded({ id: quotationId, mode: 'history' })
    if (historyCache[quotationId]) return
    setHistoryLoading(quotationId)
    try {
      const revs = await api(`/rfqs/${rfq.id}/quotations/${quotationId}/revisions`)
      setHistoryCache((prev) => ({ ...prev, [quotationId]: revs }))
      setError('')
    } catch (e) {
      setError(e.message)
    } finally {
      setHistoryLoading(null)
    }
  }

  if (rfq.bids_sealed) {
    return (
      <div className="card">
        <div className="card-head">
          <div>
            <h2>Bids received</h2>
            <p className="num">Sealed until {fmtTime(rfq.deadline)}</p>
          </div>
          <span className="mono" style={{ fontSize: '20px', fontWeight: 600 }}>{rfq.bids_received ?? 0}</span>
        </div>
        <div className="notice" style={{ marginBottom: 0 }}>
          Bids are sealed until <span className="num">{fmtTime(rfq.deadline)}</span>. Prices and vendor identities are withheld until the deadline passes.
        </div>
      </div>
    )
  }

  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h2>Submitted quotations</h2>
          <p>{quotations.length} unsealed after deadline</p>
        </div>
      </div>

      {error && <div role="alert" className="notice error">{error}</div>}

      {loading ? (
        <div className="empty-state">Loading quotations</div>
      ) : quotations.length === 0 ? (
        <div className="empty-state">No quotations were submitted before the deadline</div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Vendor</th>
                <th>Rev</th>
                <th>Delivery</th>
                <th style={{ textAlign: 'right' }}>Total</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {quotations.map((q) => {
                const itemsOpen = expanded?.id === q.id && expanded.mode === 'items'
                const historyOpen = expanded?.id === q.id && expanded.mode === 'history'
                return (
                  <Fragment key={q.id}>
                    <tr>
                      <td>
                        <div style={{ fontWeight: 500 }}>{q.vendor_name}</div>
                        <div className="mono muted" style={{ fontSize: '12px' }}>{q.vendor_code}</div>
                      </td>
                      <td className="mono secondary">v{q.revision_no}</td>
                      <td className="num secondary">{q.delivery_days}d</td>
                      <td className="mono" style={{ textAlign: 'right', fontWeight: 600 }}>{fmtMoney(q.total_amount)}</td>
                      <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => setExpanded(itemsOpen ? null : { id: q.id, mode: 'items' })}
                        >
                          {itemsOpen ? 'Hide' : 'Items'}
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => toggleHistory(q.id)}
                        >
                          {historyOpen ? 'Close history' : 'History'}
                        </button>
                      </td>
                    </tr>
                    {(itemsOpen || historyOpen) && (
                      <tr>
                        <td colSpan={5} style={{ background: 'var(--bg-subtle, var(--surface))' }}>
                          {itemsOpen && (
                            <div>
                              <QuotationItemsTable items={q.items} />
                              {q.notes && (
                                <p className="muted" style={{ fontSize: '12px', marginTop: '8px' }}>
                                  Note: {q.notes}
                                </p>
                              )}
                            </div>
                          )}
                          {historyOpen && (
                            <div>
                              {historyLoading === q.id ? (
                                <div className="empty-state" style={{ padding: '12px 0' }}>Loading revision history</div>
                              ) : (
                                <RevisionHistoryList
                                  revisions={historyCache[q.id] || []}
                                  currentRevNo={q.revision_no}
                                />
                              )}
                            </div>
                          )}
                        </td>
                      </tr>
                    )}
                  </Fragment>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function ComparisonAwardSection({ rfq, isProc, onAwarded }) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [selected, setSelected] = useState(null) // quotation entry pending confirmation
  const [overrideReason, setOverrideReason] = useState('')
  const [busy, setBusy] = useState(false)

  const loadComparison = useCallback(async () => {
    if (rfq.bids_sealed) return
    setLoading(true)
    try {
      const comp = await api(`/rfqs/${rfq.id}/comparison`)
      setData(comp)
      setError('')
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [rfq.id, rfq.bids_sealed])

  useEffect(() => { loadComparison() }, [loadComparison])

  if (rfq.bids_sealed) return null

  async function confirmAward(entry) {
    if (!entry.is_top_score && !overrideReason.trim()) {
      setError('Enter a written reason before awarding a bid other than the top score')
      return
    }
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await api(`/rfqs/${rfq.id}/award`, {
        method: 'POST',
        body: {
          quotation_id: entry.quotation_id,
          reason: overrideReason.trim() || null,
        },
      })
      setSelected(null)
      setOverrideReason('')
      setNotice(`Awarded to ${entry.vendor_name}`)
      await loadComparison()
      if (onAwarded) await onAwarded()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="card" style={{ marginTop: '20px' }}>
      <div className="card-head">
        <div>
          <h2>Comparison and scoring</h2>
          {data ? (
            <p className="num">
              Weights: Price {data.weights.price}% · Delivery {data.weights.delivery}% · Rating {data.weights.rating}%
            </p>
          ) : (
            <p>Weighted score comparison after deadline</p>
          )}
        </div>
        {rfq.status === 'awarded' && (
          <span className="status-text">
            <span className="status-dot active" />
            <span>Awarded</span>
          </span>
        )}
      </div>

      {error && <div role="alert" className="notice error">{error}</div>}
      {notice && <div role="status" className="notice success">{notice}</div>}

      {loading ? (
        <div className="empty-state">Calculating scores</div>
      ) : !data || data.quotations.length === 0 ? (
        <div className="empty-state">No quotations available to compare</div>
      ) : (
        <>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th style={{ width: '64px' }}>Rank</th>
                  <th>Vendor</th>
                  <th style={{ textAlign: 'right' }}>Total price</th>
                  <th style={{ textAlign: 'right' }}>Delivery</th>
                  <th style={{ textAlign: 'right' }}>Rating</th>
                  <th style={{ textAlign: 'right' }}>Total score</th>
                  {isProc && rfq.status === 'open' && <th style={{ width: '100px' }}></th>}
                </tr>
              </thead>
              <tbody>
                {data.quotations.map((entry) => (
                  <tr key={entry.quotation_id}>
                    <td className="mono">#{entry.rank}</td>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                        <span style={{ fontWeight: 500 }}>{entry.vendor_name}</span>
                        {entry.is_top_score && <span className="tag">Top score</span>}
                        {entry.is_awarded && <span className="tag">Awarded</span>}
                      </div>
                      <div className="mono muted" style={{ fontSize: '12px' }}>
                        {entry.vendor_code} · v{entry.revision_no}
                      </div>
                    </td>
                    <td style={{ textAlign: 'right' }}>
                      <div className="mono" style={{ fontWeight: 500 }}>{fmtMoney(entry.total_amount)}</div>
                      <div className="mono muted" style={{ fontSize: '12px' }}>{entry.price_score} pts</div>
                    </td>
                    <td style={{ textAlign: 'right' }}>
                      <div className="num">{entry.delivery_days}d</div>
                      <div className="mono muted" style={{ fontSize: '12px' }}>{entry.delivery_score} pts</div>
                    </td>
                    <td style={{ textAlign: 'right' }}>
                      <div className="mono">{entry.vendor_rating} / 5</div>
                      <div className="mono muted" style={{ fontSize: '12px' }}>{entry.rating_score} pts</div>
                    </td>
                    <td className="mono" style={{ textAlign: 'right', fontWeight: 600 }}>
                      {entry.total_score}
                    </td>
                    {isProc && rfq.status === 'open' && (
                      <td style={{ textAlign: 'right' }}>
                        <button
                          type="button"
                          className={`btn btn-sm ${entry.is_top_score ? 'btn-primary' : ''}`}
                          disabled={busy}
                          onClick={() => {
                            setSelected(entry)
                            setOverrideReason('')
                            setError('')
                          }}
                        >
                          Award
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {selected && isProc && rfq.status === 'open' && (
            <div style={{ marginTop: '16px', padding: '16px', border: '1px solid var(--border)', borderRadius: '6px' }}>
              <div style={{ fontWeight: 500, marginBottom: '8px' }}>
                Confirm award to {selected.vendor_name} (Rank #{selected.rank}, score {selected.total_score})
              </div>
              {!selected.is_top_score && (
                <label className="field">
                  <span className="field-label">Reason for not selecting top score (required)</span>
                  <textarea
                    value={overrideReason}
                    onChange={(e) => setOverrideReason(e.target.value)}
                    placeholder="Explain why this bid was selected over the highest-scoring quotation"
                  />
                </label>
              )}
              <div className="action-bar" style={{ marginTop: '8px' }}>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={busy}
                  onClick={() => confirmAward(selected)}
                >
                  {busy ? 'Awarding' : 'Confirm award'}
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={busy}
                  onClick={() => { setSelected(null); setOverrideReason('') }}
                >
                  Cancel
                </button>
              </div>
            </div>
          )}

          {data.items.length > 0 && (
            <div style={{ marginTop: '24px', paddingTop: '20px', borderTop: '1px solid var(--border)' }}>
              <div className="card-head" style={{ marginBottom: '12px' }}>
                <div>
                  <h2 style={{ fontSize: '15px' }}>Side-by-side line items</h2>
                  <p>Unit price and line total per vendor</p>
                </div>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Item</th>
                      <th>Qty</th>
                      {data.quotations.map((entry) => (
                        <th key={entry.quotation_id} style={{ textAlign: 'right' }}>
                          {entry.vendor_name}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((row) => {
                      const bidByQuotation = Object.fromEntries(row.bids.map((b) => [b.quotation_id, b]))
                      return (
                        <tr key={row.rfq_item_id}>
                          <td style={{ fontWeight: 500 }}>{row.description}</td>
                          <td className="mono secondary">{row.quantity} {row.unit}</td>
                          {data.quotations.map((entry) => {
                            const bid = bidByQuotation[entry.quotation_id]
                            if (!bid) return <td key={entry.quotation_id} style={{ textAlign: 'right' }} className="muted">—</td>
                            return (
                              <td key={entry.quotation_id} style={{ textAlign: 'right' }}>
                                <div
                                  className="mono"
                                  style={{ fontWeight: bid.is_lowest ? 600 : 400, color: bid.is_lowest ? 'var(--accent)' : undefined }}
                                >
                                  {fmtMoney(bid.unit_price)}
                                </div>
                                <div className="mono muted" style={{ fontSize: '12px' }}>
                                  {fmtMoney(bid.line_total)}{bid.is_lowest ? ' · Lowest' : ''}
                                </div>
                              </td>
                            )
                          })}
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}

function RfqDetailPanel({ rfqId, me, onBack, onEdit, onChanged, onOpenPo }) {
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

            {rfq.status === 'awarded' && (
              <div className="notice success" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '12px' }}>
                <div>
                  <strong>Awarded</strong>
                  {!isVendor && rfq.score_snapshot?.winner
                    ? ` to ${rfq.score_snapshot.winner.vendor_name} (score ${rfq.score_snapshot.winner.total_score})`
                    : ''}
                  {rfq.awarded_at ? ` on ${fmtTime(rfq.awarded_at)}` : ''}
                  {!isVendor && rfq.award_reason ? ` — ${rfq.award_reason}` : ''}
                  {!isVendor && rfq.purchase_order_code && (
                    <div className="mono" style={{ fontSize: '12px', marginTop: '4px' }}>
                      Draft order: {rfq.purchase_order_code}
                    </div>
                  )}
                </div>
                {!isVendor && rfq.purchase_order_id && onOpenPo && (
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => onOpenPo(rfq.purchase_order_id)}
                  >
                    Open {rfq.purchase_order_code || 'PO'}
                  </button>
                )}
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
          {isVendor && (
            <VendorQuotationSection
              rfq={rfq}
              items={items}
              onSubmitted={async () => { await load(); if (onChanged) await onChanged() }}
            />
          )}
        </div>

        {!isVendor && (
          <div>
            <InternalBidsSection rfq={rfq} />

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
          </div>
        )}
      </div>

      {!isVendor && (
        <ComparisonAwardSection
          rfq={rfq}
          isProc={isProc}
          onAwarded={async () => { await load(); if (onChanged) await onChanged() }}
        />
      )}
    </div>
  )
}

export default function RfqsView({ me, onOpenPo }) {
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
        onOpenPo={onOpenPo}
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
                  {!isVendor && <th>Bids</th>}
                  {isVendor && <th>Quotation</th>}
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
                    {!isVendor && (
                      <td className="mono secondary">
                        {r.bids_received ?? 0}{' '}
                        <span className="muted" style={{ fontFamily: 'inherit', fontSize: '12px' }}>
                          ({r.bids_sealed ? 'Sealed' : 'Unsealed'})
                        </span>
                      </td>
                    )}
                    {isVendor && (
                      <td className="secondary">
                        {r.my_quotation_submitted ? 'Submitted' : 'Pending'}
                      </td>
                    )}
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
