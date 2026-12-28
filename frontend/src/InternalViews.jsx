import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import { IconArrowLeft, IconEye, IconEyeOff } from './icons.jsx'
import {
  BankChangeRequestForm,
  DocumentsTable,
  MaskedAccount,
  StatusLabel,
  StatusTimeline,
  fmtTime,
} from './VendorOnboarding.jsx'

const STATUS_TABS = [
  { id: '', label: 'All' },
  { id: 'submitted', label: 'Submitted' },
  { id: 'under_review', label: 'Under review' },
  { id: 'approved', label: 'Approved' },
  { id: 'draft', label: 'Draft' },
  { id: 'rejected', label: 'Rejected' },
  { id: 'suspended', label: 'Suspended' },
]

function formatRole(role) {
  const map = {
    admin: 'Administrator',
    procurement: 'Procurement officer',
    finance: 'Finance approver',
    vendor: 'Vendor',
  }
  return map[role] || role
}

function shortId(id = '') {
  return id.slice(0, 8)
}

function PasswordInput({ name, autoComplete, minLength, placeholder }) {
  const [show, setShow] = useState(false)
  return (
    <div className="input-wrap">
      <input
        name={name}
        type={show ? 'text' : 'password'}
        required
        minLength={minLength}
        autoComplete={autoComplete}
        placeholder={placeholder}
      />
      <button
        type="button"
        className="input-eye"
        aria-label={show ? 'Hide password' : 'Show password'}
        onClick={() => setShow((v) => !v)}
      >
        {show ? <IconEyeOff /> : <IconEye />}
      </button>
    </div>
  )
}

function VendorDetailPanel({ vendorId, me, onBack, onChanged }) {
  const [detail, setDetail] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [reason, setReason] = useState('')
  const [ratingDraft, setRatingDraft] = useState('')

  const load = useCallback(async () => {
    try {
      const data = await api(`/vendors/${vendorId}`)
      setDetail(data)
      setRatingDraft(String(data.vendor.rating ?? '3.00'))
      setError('')
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [vendorId])

  useEffect(() => { load() }, [load])

  async function decide(action, needsReason) {
    setError('')
    setNotice('')
    if (needsReason && !reason.trim()) {
      setError('Enter a reason before taking this action')
      return
    }
    try {
      await api(`/vendors/${vendorId}/decision`, {
        method: 'POST',
        body: { action, reason: reason.trim() || null },
      })
      setReason('')
      setNotice(`Vendor updated (${action.replaceAll('_', ' ')})`)
      await load()
      if (onChanged) await onChanged()
    } catch (e) {
      setError(e.message)
    }
  }

  async function approveBank(changeId) {
    setError('')
    setNotice('')
    try {
      await api(`/vendors/${vendorId}/bank-changes/${changeId}/approve`, {
        method: 'POST',
        body: { note: reason.trim() || null },
      })
      setReason('')
      setNotice('New bank details are now active')
      await load()
      if (onChanged) await onChanged()
    } catch (e) {
      setError(e.message)
    }
  }

  async function rejectBank(changeId) {
    setError('')
    setNotice('')
    if (!reason.trim()) {
      setError('Enter a reason before rejecting this bank change')
      return
    }
    try {
      await api(`/vendors/${vendorId}/bank-changes/${changeId}/reject`, {
        method: 'POST',
        body: { reason: reason.trim() },
      })
      setReason('')
      setNotice('Bank change rejected')
      await load()
      if (onChanged) await onChanged()
    } catch (e) {
      setError(e.message)
    }
  }

  async function cancelBank(changeId) {
    setError('')
    setNotice('')
    try {
      await api(`/vendors/${vendorId}/bank-changes/${changeId}`, { method: 'DELETE' })
      setNotice('Bank change request cancelled')
      await load()
      if (onChanged) await onChanged()
    } catch (e) {
      setError(e.message)
    }
  }

  if (loading) return <div className="empty-state">Loading vendor</div>
  if (!detail) {
    return (
      <div>
        <button type="button" className="btn btn-sm" onClick={onBack}><IconArrowLeft /><span>Back</span></button>
        <div role="alert" className="notice error" style={{ marginTop: '16px' }}>{error || 'Vendor not found'}</div>
      </div>
    )
  }

  async function saveRating() {
    setError('')
    setNotice('')
    const val = Number(ratingDraft)
    if (!Number.isFinite(val) || val < 1 || val > 5) {
      setError('Vendor rating must be between 1.00 and 5.00')
      return
    }
    try {
      await api(`/vendors/${vendorId}/rating`, {
        method: 'PATCH',
        body: { rating: val.toFixed(2) },
      })
      setNotice(`Vendor rating updated to ${val.toFixed(2)} / 5.00`)
      await load()
    } catch (e) {
      setError(e.message)
    }
  }

  const { vendor, contacts, bank_details: banks, documents, history } = detail
  const pendingBank = banks.find((b) => b.status === 'pending')
  const isProc = me.role === 'procurement'
  const canRate = me.role === 'procurement' || me.role === 'admin'

  return (
    <div className="enter">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
        <button type="button" className="btn btn-sm" onClick={onBack}>
          <IconArrowLeft />
          <span>All vendors</span>
        </button>
        <StatusLabel status={vendor.status} />
      </div>

      {error && <div role="alert" className="notice error">{error}</div>}
      {notice && <div role="status" className="notice success">{notice}</div>}

      <div className="split-grid">
        <div>
          <div className="card">
            <div className="card-head">
              <div>
                <h2 style={{ fontSize: '18px' }}>{vendor.name}</h2>
                <p className="mono">{vendor.vendor_code} · Tax ID {vendor.tax_id}</p>
              </div>
            </div>
            {vendor.rejection_reason && (
              <div className="notice warn">
                <strong>Last note:</strong> {vendor.rejection_reason}
              </div>
            )}
            <dl className="kv-list">
              <dt>Legal name</dt><dd>{vendor.legal_name || '—'}</dd>
              <dt>Business type</dt><dd>{vendor.business_type || '—'}</dd>
              <dt>Category</dt><dd>{vendor.category || '—'}</dd>
              <dt>Website</dt><dd>{vendor.website || '—'}</dd>
              <dt>Address</dt>
              <dd>
                {[vendor.address, vendor.city, vendor.state, vendor.postal_code, vendor.country]
                  .filter(Boolean).join(', ') || '—'}
              </dd>
              <dt>Tax country</dt><dd>{vendor.tax_country || '—'}</dd>
              <dt>Registered tax name</dt><dd>{vendor.tax_registered_name || '—'}</dd>
              <dt>Vendor rating</dt>
              <dd>
                {canRate ? (
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
                    <input
                      type="number"
                      min="1"
                      max="5"
                      step="0.1"
                      aria-label="Vendor rating"
                      value={ratingDraft}
                      onChange={(e) => setRatingDraft(e.target.value)}
                      style={{ width: '90px' }}
                    />
                    <span className="muted" style={{ fontSize: '12px' }}>/ 5.00</span>
                    <button type="button" className="btn btn-sm" onClick={saveRating}>Save</button>
                  </span>
                ) : (
                  <span className="mono">{vendor.rating ?? '3.00'} / 5.00</span>
                )}
              </dd>
              <dt>Submitted</dt><dd className="num">{fmtTime(vendor.submitted_at)}</dd>
              <dt>Last reviewed</dt><dd className="num">{fmtTime(vendor.reviewed_at)}</dd>
            </dl>

            {isProc && ['submitted', 'under_review', 'approved', 'suspended'].includes(vendor.status) && (
              <div style={{ marginTop: '20px', paddingTop: '20px', borderTop: '1px solid var(--border)' }}>
                <label className="field">
                  <span className="field-label">Review note or reason</span>
                  <textarea
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    placeholder="Required for send back, reject, suspend, or reinstate"
                  />
                </label>
                <div className="action-bar" style={{ marginTop: 0 }}>
                  {vendor.status === 'submitted' && (
                    <button type="button" className="btn btn-primary" onClick={() => decide('start_review', false)}>
                      Start review
                    </button>
                  )}
                  {vendor.status === 'under_review' && (
                    <>
                      <button type="button" className="btn btn-primary" onClick={() => decide('approve', false)}>
                        Approve
                      </button>
                      <button type="button" className="btn" onClick={() => decide('send_back', true)}>
                        Send back
                      </button>
                      <button type="button" className="btn btn-danger" onClick={() => decide('reject', true)}>
                        Reject
                      </button>
                    </>
                  )}
                  {vendor.status === 'approved' && (
                    <button type="button" className="btn btn-danger" onClick={() => decide('suspend', true)}>
                      Suspend vendor
                    </button>
                  )}
                  {vendor.status === 'suspended' && (
                    <button type="button" className="btn btn-primary" onClick={() => decide('reinstate', true)}>
                      Reinstate vendor
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>

          <div className="card">
            <div className="card-head"><h2>Contacts</h2></div>
            {!contacts.length ? (
              <div className="empty-state">No contacts added</div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Name</th><th>Email</th><th>Phone</th><th>Title</th></tr></thead>
                  <tbody>
                    {contacts.map((c) => (
                      <tr key={c.id}>
                        <td>
                          <span style={{ fontWeight: 500 }}>{c.name}</span>
                          {c.is_primary && <span className="muted" style={{ marginLeft: '8px', fontSize: '12px' }}>Primary</span>}
                        </td>
                        <td className="mono secondary">{c.email}</td>
                        <td className="secondary">{c.phone || '—'}</td>
                        <td className="secondary">{c.role_title || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="card">
            <div className="card-head"><h2>Documents</h2></div>
            <DocumentsTable vendorId={vendor.id} documents={documents} canDelete={false} onChanged={load} />
          </div>
        </div>

        <div>
          <div className="card">
            <div className="card-head"><h2>Bank details</h2></div>
            {!banks.length ? (
              <div className="empty-state">No bank details saved</div>
            ) : (
              <ul className="timeline">
                {banks.map((b) => (
                  <li key={b.id}>
                    <div className="timeline-head" style={{ marginBottom: '8px' }}>
                      <strong>{b.bank_name}</strong>
                      <StatusLabel status={b.status} />
                    </div>
                    <dl className="kv-list">
                      <dt>Holder</dt><dd>{b.account_holder}</dd>
                      <dt>Account</dt><dd><MaskedAccount value={b.account_number} /></dd>
                      <dt>Routing</dt><dd className="mono">{b.routing_code}</dd>
                      {b.swift_code && <><dt>SWIFT</dt><dd className="mono">{b.swift_code}</dd></>}
                      {b.requested_by_name && <><dt>Requested by</dt><dd>{b.requested_by_name}</dd></>}
                      {b.approved_by_name && <><dt>Reviewed by</dt><dd>{b.approved_by_name}</dd></>}
                      {b.review_note && <><dt>Note</dt><dd>{b.review_note}</dd></>}
                    </dl>
                    {b.status === 'pending' && (
                      <div className="action-bar">
                        {b.requested_by === me.id ? (
                          <>
                            <span className="muted" style={{ fontSize: '12px', alignSelf: 'center' }}>
                              Awaiting a second internal user
                            </span>
                            <button type="button" className="btn btn-sm" onClick={() => cancelBank(b.id)}>
                              Cancel request
                            </button>
                          </>
                        ) : (
                          <>
                            <button type="button" className="btn btn-primary btn-sm" onClick={() => approveBank(b.id)}>
                              Approve change
                            </button>
                            <button type="button" className="btn btn-danger btn-sm" onClick={() => rejectBank(b.id)}>
                              Reject
                            </button>
                          </>
                        )}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}

            {vendor.status === 'approved' && !pendingBank && (
              <BankChangeRequestForm endpoint={`/vendors/${vendor.id}/bank-changes`} onDone={async () => { await load(); if (onChanged) await onChanged() }} />
            )}
          </div>

          <div className="card">
            <div className="card-head"><h2>Status history</h2></div>
            <StatusTimeline history={history} />
          </div>
        </div>
      </div>
    </div>
  )
}

export function VendorsView({ me, onSummaryChanged }) {
  const [vendors, setVendors] = useState([])
  const [summary, setSummary] = useState({ total: 0, by_status: {}, pending_bank_changes: 0 })
  const [statusFilter, setStatusFilter] = useState('')
  const [q, setQ] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selectedId, setSelectedId] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    const params = new URLSearchParams()
    if (statusFilter) params.set('status', statusFilter)
    if (q.trim()) params.set('q', q.trim())
    try {
      const [rows, sum] = await Promise.all([
        api(`/vendors?${params.toString()}`),
        api('/vendors/summary'),
      ])
      setVendors(rows)
      setSummary(sum)
      setError('')
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [statusFilter, q])

  useEffect(() => { load() }, [load])

  if (selectedId) {
    return (
      <VendorDetailPanel
        vendorId={selectedId}
        me={me}
        onBack={() => { setSelectedId(null); load() }}
        onChanged={onSummaryChanged}
      />
    )
  }

  return (
    <div className="enter">
      <div className="stat-grid">
        <div className="stat-card">
          <div className="stat-label">Total vendors</div>
          <div className="stat-value">{summary.total}</div>
          <div className="stat-meta">{summary.by_status.approved || 0} approved</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Awaiting review</div>
          <div className="stat-value">{(summary.by_status.submitted || 0) + (summary.by_status.under_review || 0)}</div>
          <div className="stat-meta">{summary.by_status.submitted || 0} submitted, {summary.by_status.under_review || 0} in review</div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Bank approvals</div>
          <div className="stat-value">{summary.pending_bank_changes}</div>
          <div className="stat-meta">Pending second-user sign-off</div>
        </div>
      </div>

      {error && <div role="alert" className="notice error">{error}</div>}

      <div className="card">
        <div className="card-head">
          <div className="filter-tabs" style={{ marginBottom: 0 }}>
            {STATUS_TABS.map((t) => {
              const count = t.id === '' ? summary.total : (summary.by_status[t.id] || 0)
              return (
                <button
                  key={t.id || 'all'}
                  type="button"
                  className={`filter-tab ${statusFilter === t.id ? 'active' : ''}`}
                  onClick={() => setStatusFilter(t.id)}
                >
                  <span>{t.label}</span>
                  <span className="filter-count">{count}</span>
                </button>
              )
            })}
          </div>
          <input
            type="text"
            aria-label="Search vendors"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search"
            style={{ width: '220px' }}
          />
        </div>

        {loading ? (
          <div className="empty-state">Loading vendors</div>
        ) : vendors.length === 0 ? (
          <div className="empty-state">No vendors match this view</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Company</th>
                  <th>Tax ID</th>
                  <th>Category</th>
                  <th>Status</th>
                  <th>Updated</th>
                </tr>
              </thead>
              <tbody>
                {vendors.map((v) => (
                  <tr key={v.id} className="clickable-row" onClick={() => setSelectedId(v.id)}>
                    <td className="mono">{v.vendor_code}</td>
                    <td>
                      <button type="button" className="link-btn" onClick={() => setSelectedId(v.id)}>
                        {v.name}
                      </button>
                    </td>
                    <td className="mono secondary">{v.tax_id}</td>
                    <td className="secondary">{v.category || '—'}</td>
                    <td><StatusLabel status={v.status} /></td>
                    <td className="num secondary">{fmtTime(v.updated_at)}</td>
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

export function BankApprovalsView({ me, onSummaryChanged }) {
  const [items, setItems] = useState([])
  const [notes, setNotes] = useState({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const load = useCallback(async () => {
    try {
      setItems(await api('/vendors/bank-changes/pending'))
      setError('')
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  async function act(item, action) {
    setError('')
    setNotice('')
    const note = (notes[item.id] || '').trim()
    if (action === 'reject' && !note) {
      setError('Enter a reason before rejecting a bank change')
      return
    }
    try {
      if (action === 'cancel') {
        await api(`/vendors/${item.vendor_id}/bank-changes/${item.id}`, { method: 'DELETE' })
        setNotice('Bank change request cancelled')
      } else if (action === 'approve') {
        await api(`/vendors/${item.vendor_id}/bank-changes/${item.id}/approve`, {
          method: 'POST',
          body: { note: note || null },
        })
        setNotice(`Approved bank change for ${item.vendor_name}`)
      } else {
        await api(`/vendors/${item.vendor_id}/bank-changes/${item.id}/reject`, {
          method: 'POST',
          body: { reason: note },
        })
        setNotice(`Rejected bank change for ${item.vendor_name}`)
      }
      await load()
      if (onSummaryChanged) await onSummaryChanged()
    } catch (e) {
      setError(e.message)
    }
  }

  return (
    <div className="enter">
      <p className="page-lead">
        Bank detail changes on approved vendors require sign-off from a second internal user
      </p>

      {error && <div role="alert" className="notice error">{error}</div>}
      {notice && <div role="status" className="notice success">{notice}</div>}

      {loading ? (
        <div className="empty-state">Loading pending requests</div>
      ) : items.length === 0 ? (
        <div className="card"><div className="empty-state">No bank detail changes awaiting approval</div></div>
      ) : (
        items.map((item) => {
          const isRequester = item.requested_by === me.id
          return (
            <div key={item.id} className="card">
              <div className="card-head">
                <div>
                  <h2>{item.vendor_name}</h2>
                  <p>
                    <span className="mono">{item.vendor_code}</span> · Requested by {item.requested_by_name || 'Vendor'} on {fmtTime(item.requested_at)}
                  </p>
                </div>
                <StatusLabel status="pending" />
              </div>

              <div className="compare-grid">
                <div className="compare-box">
                  <div className="compare-title">Current active account</div>
                  <dl className="kv-list">
                    <dt>Bank</dt><dd>{item.current_bank_name || '—'}</dd>
                    <dt>Account</dt><dd><MaskedAccount value={item.current_account_number} /></dd>
                    <dt>Routing</dt><dd className="mono">{item.current_routing_code || '—'}</dd>
                  </dl>
                </div>
                <div className="compare-box requested">
                  <div className="compare-title">Requested replacement</div>
                  <dl className="kv-list">
                    <dt>Bank</dt><dd>{item.bank_name}</dd>
                    <dt>Holder</dt><dd>{item.account_holder}</dd>
                    <dt>Account</dt><dd><MaskedAccount value={item.account_number} /></dd>
                    <dt>Routing</dt><dd className="mono">{item.routing_code}</dd>
                    {item.swift_code && <><dt>SWIFT</dt><dd className="mono">{item.swift_code}</dd></>}
                  </dl>
                </div>
              </div>

              {isRequester ? (
                <div className="action-bar" style={{ alignItems: 'center' }}>
                  <span className="muted" style={{ fontSize: '13px' }}>Awaiting another internal user</span>
                  <button type="button" className="btn btn-sm" onClick={() => act(item, 'cancel')}>
                    Cancel request
                  </button>
                </div>
              ) : (
                <div style={{ marginTop: '16px' }}>
                  <label className="field">
                    <span className="field-label">Approval note or rejection reason</span>
                    <input
                      type="text"
                      value={notes[item.id] || ''}
                      onChange={(e) => setNotes((n) => ({ ...n, [item.id]: e.target.value }))}
                      placeholder="Optional for approve, required for reject"
                    />
                  </label>
                  <div className="action-bar" style={{ marginTop: 0 }}>
                    <button type="button" className="btn btn-primary btn-sm" onClick={() => act(item, 'approve')}>
                      Approve change
                    </button>
                    <button type="button" className="btn btn-danger btn-sm" onClick={() => act(item, 'reject')}>
                      Reject
                    </button>
                  </div>
                </div>
              )}
            </div>
          )
        })
      )}
    </div>
  )
}

export function UsersView({ currentUserId }) {
  const [users, setUsers] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const [role, setRole] = useState('procurement')

  const load = useCallback(async () => {
    try {
      setUsers(await api('/users'))
      setError('')
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  async function createUser(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    setMsg('')
    const f = new FormData(e.target)
    try {
      await api('/users', {
        method: 'POST',
        body: {
          name: f.get('name').trim(),
          email: f.get('email').trim(),
          role,
          password: f.get('password'),
          ...(role === 'vendor'
            ? { company: f.get('company').trim(), tax_id: f.get('tax_id').trim() }
            : {}),
        },
      })
      e.target.reset()
      setRole('procurement')
      setMsg('Account created')
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function toggleActive(u) {
    setError('')
    setMsg('')
    try {
      await api(`/users/${u.id}`, { method: 'PATCH', body: { is_active: !u.is_active } })
      setMsg(u.is_active ? `Deactivated ${u.email}` : `Reactivated ${u.email}`)
      await load()
    } catch (err) {
      setError(err.message)
    }
  }

  async function unlock(u) {
    setError('')
    setMsg('')
    try {
      await api(`/users/${u.id}/unlock`, { method: 'POST' })
      setMsg(`Unlocked ${u.email}`)
      await load()
    } catch (err) {
      setError(err.message)
    }
  }

  const isLocked = (u) => u.locked_until && new Date(u.locked_until) > new Date()

  return (
    <div className="enter">
      {error && <div role="alert" className="notice error">{error}</div>}
      {msg && <div role="status" className="notice success">{msg}</div>}

      <div className="card">
        <div className="card-head">
          <div>
            <h2>Add user</h2>
            <p>Create staff or vendor accounts</p>
          </div>
        </div>
        <form onSubmit={createUser}>
          <div className="form-grid-3">
            <label className="field">
              <span className="field-label">Full name</span>
              <input name="name" type="text" required placeholder="Elena Costa" />
            </label>
            <label className="field">
              <span className="field-label">Email</span>
              <input name="email" type="email" required placeholder="elena@company.com" />
            </label>
            <label className="field">
              <span className="field-label">Role</span>
              <select name="role" value={role} onChange={(e) => setRole(e.target.value)}>
                <option value="procurement">Procurement officer</option>
                <option value="finance">Finance approver</option>
                <option value="admin">Administrator</option>
                <option value="vendor">Vendor</option>
              </select>
            </label>
          </div>
          {role === 'vendor' && (
            <div className="form-grid-2">
              <label className="field">
                <span className="field-label">Company name</span>
                <input name="company" type="text" required placeholder="Northwind Ltd" />
              </label>
              <label className="field">
                <span className="field-label">Tax ID</span>
                <input name="tax_id" type="text" required placeholder="NW-1042" />
              </label>
            </div>
          )}
          <div className="form-grid-3" style={{ alignItems: 'end' }}>
            <label className="field" style={{ marginBottom: 0 }}>
              <span className="field-label">Temporary password</span>
              <PasswordInput name="password" minLength={10} autoComplete="new-password" placeholder="Min 10 characters" />
            </label>
            <div>
              <button type="submit" className="btn btn-primary" disabled={busy}>
                {busy ? 'Creating' : 'Create user'}
              </button>
            </div>
          </div>
        </form>
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h2>Accounts</h2>
            <p>{users.length} total</p>
          </div>
        </div>
        {loading ? (
          <div className="empty-state">Loading accounts</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Created</th><th></th></tr>
              </thead>
              <tbody>
                {users.map((u) => {
                  const locked = isLocked(u)
                  return (
                    <tr key={u.id}>
                      <td style={{ fontWeight: 500 }}>{u.name}</td>
                      <td className="mono secondary">{u.email}</td>
                      <td className="secondary">{formatRole(u.role)}</td>
                      <td>
                        {locked ? (
                          <span className="status-text">
                            <span className="status-dot warn" />
                            <span>Locked until {fmtTime(u.locked_until)}</span>
                          </span>
                        ) : (
                          <span className="status-text">
                            <span className={`status-dot ${u.is_active ? 'active' : 'revoked'}`} />
                            <span>{u.is_active ? 'Active' : 'Deactivated'}</span>
                          </span>
                        )}
                      </td>
                      <td className="num secondary">{fmtTime(u.created_at)}</td>
                      <td>
                        <div className="row-actions">
                          {locked && (
                            <button type="button" className="btn btn-sm" onClick={() => unlock(u)}>
                              Unlock
                            </button>
                          )}
                          {u.id !== currentUserId && (
                            <button
                              type="button"
                              className={`btn btn-sm ${u.is_active ? 'btn-danger' : ''}`}
                              onClick={() => toggleActive(u)}
                            >
                              {u.is_active ? 'Deactivate' : 'Reactivate'}
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}

export function SettingsView() {
  const [rows, setRows] = useState([])
  const [drafts, setDrafts] = useState({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [msg, setMsg] = useState('')

  const load = useCallback(async () => {
    try {
      const data = await api('/settings')
      setRows(data)
      setDrafts(Object.fromEntries(data.map((r) => [r.key, Array.isArray(r.value) ? r.value.join(', ') : String(r.value)])))
      setError('')
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  async function save(row) {
    setError('')
    setMsg('')
    let value
    if (Array.isArray(row.value)) {
      value = (drafts[row.key] || '').split(',').map((s) => s.trim()).filter(Boolean)
    } else {
      value = Number(drafts[row.key])
    }
    try {
      await api(`/settings/${row.key}`, { method: 'PATCH', body: { value } })
      setMsg(`Saved ${row.key}`)
      await load()
    } catch (e) {
      setError(e.message)
    }
  }

  return (
    <div className="enter">
      <p className="page-lead">Configure security thresholds and onboarding requirements</p>
      {error && <div role="alert" className="notice error">{error}</div>}
      {msg && <div role="status" className="notice success">{msg}</div>}
      <div className="card">
        {loading ? (
          <div className="empty-state">Loading settings</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Setting</th><th>Value</th><th>Updated</th><th></th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.key}>
                    <td>
                      <div style={{ fontWeight: 500 }} className="mono">{r.key}</div>
                      <div className="muted" style={{ fontSize: '12px' }}>{r.description}</div>
                    </td>
                    <td style={{ width: '260px' }}>
                      <input
                        type={Array.isArray(r.value) ? 'text' : 'number'}
                        value={drafts[r.key] ?? ''}
                        onChange={(e) => setDrafts((d) => ({ ...d, [r.key]: e.target.value }))}
                      />
                    </td>
                    <td className="num secondary">{fmtTime(r.updated_at)}</td>
                    <td>
                      <div className="row-actions">
                        <button type="button" className="btn btn-primary btn-sm" onClick={() => save(r)}>Save</button>
                      </div>
                    </td>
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

export function AuditView() {
  const [rows, setRows] = useState([])
  const [filter, setFilter] = useState('')
  const [expanded, setExpanded] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    setLoading(true)
    const qs = filter ? `?action=${encodeURIComponent(filter)}` : ''
    api(`/audit-logs${qs}`)
      .then((d) => { setRows(d); setError('') })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false))
  }, [filter])

  return (
    <div className="enter">
      {error && <div role="alert" className="notice error">{error}</div>}
      <div className="card">
        <div className="card-head">
          <div>
            <h2>Events</h2>
            <p>{rows.length} recent records</p>
          </div>
          <select
            aria-label="Filter by action"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            style={{ width: '240px' }}
          >
            <option value="">All actions</option>
            <option value="vendor.created">vendor.created</option>
            <option value="vendor.updated">vendor.updated</option>
            <option value="vendor.submitted">vendor.submitted</option>
            <option value="vendor.under_review">vendor.under_review</option>
            <option value="vendor.approved">vendor.approved</option>
            <option value="vendor.rejected">vendor.rejected</option>
            <option value="vendor.draft">vendor.draft (send back)</option>
            <option value="vendor.suspended">vendor.suspended</option>
            <option value="vendor.bank_change_requested">vendor.bank_change_requested</option>
            <option value="vendor.bank_change_approved">vendor.bank_change_approved</option>
            <option value="vendor.bank_change_rejected">vendor.bank_change_rejected</option>
            <option value="vendor.document_uploaded">vendor.document_uploaded</option>
            <option value="vendor.rating_updated">vendor.rating_updated</option>
            <option value="rfq.created">rfq.created</option>
            <option value="rfq.updated">rfq.updated</option>
            <option value="rfq.published">rfq.published</option>
            <option value="rfq.awarded">rfq.awarded</option>
            <option value="rfq.cancelled">rfq.cancelled</option>
            <option value="po.created">po.created</option>
            <option value="po.approval_requested">po.approval_requested</option>
            <option value="po.approved">po.approved</option>
            <option value="po.rejected">po.rejected</option>
            <option value="po.issued">po.issued</option>
            <option value="po.revised">po.revised</option>
            <option value="po.acknowledged">po.acknowledged</option>
            <option value="po.cancelled">po.cancelled</option>
            <option value="quotation.submitted">quotation.submitted</option>
            <option value="user.locked">user.locked</option>
            <option value="user.unlocked">user.unlocked</option>
            <option value="auth.refresh_reuse_detected">auth.refresh_reuse_detected</option>
          </select>
        </div>

        {loading ? (
          <div className="empty-state">Loading audit log</div>
        ) : rows.length === 0 ? (
          <div className="empty-state">No matching events</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Time</th><th>Action</th><th>Entity</th><th>Actor</th><th></th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td className="num secondary">{fmtTime(r.at)}</td>
                    <td>
                      <span className={`tag ${r.action.includes('reuse') || r.action.includes('locked') ? 'danger' : ''}`}>
                        <span className="mono">{r.action}</span>
                      </span>
                      {expanded === r.id && (
                        <pre className="json-box">
                          {JSON.stringify({ old_value: r.old_value, new_value: r.new_value }, null, 2)}
                        </pre>
                      )}
                    </td>
                    <td className="mono secondary">{r.entity} · {shortId(r.entity_id)}</td>
                    <td className="mono secondary">{r.user_id ? shortId(r.user_id) : 'system'}</td>
                    <td>
                      <div className="row-actions">
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => setExpanded(expanded === r.id ? null : r.id)}
                        >
                          {expanded === r.id ? 'Hide' : 'Details'}
                        </button>
                      </div>
                    </td>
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
