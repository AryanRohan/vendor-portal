import { useCallback, useEffect, useState } from 'react'
import { api, apiDownload } from './api.js'
import { IconDownload, IconEye, IconEyeOff } from './icons.jsx'

const STEPS = [
  { id: 'company', label: 'Company' },
  { id: 'contacts', label: 'Contacts' },
  { id: 'tax', label: 'Tax' },
  { id: 'bank', label: 'Bank' },
  { id: 'documents', label: 'Documents' },
]

const DOC_TYPES = [
  { id: 'tax_certificate', label: 'Tax certificate' },
  { id: 'business_license', label: 'Business license' },
  { id: 'bank_letter', label: 'Bank verification letter' },
  { id: 'insurance', label: 'Insurance certificate' },
  { id: 'other', label: 'Other' },
]

export function fmtTime(iso) {
  if (!iso) return '—'
  return new Date(iso).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function fmtBytes(n) {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

export function statusDotClass(status) {
  if (status === 'approved' || status === 'active') return 'active'
  if (status === 'rejected' || status === 'suspended') return 'revoked'
  if (status === 'submitted' || status === 'under_review' || status === 'pending') return 'warn'
  return ''
}

export function StatusLabel({ status }) {
  return (
    <span className="status-text">
      <span className={`status-dot ${statusDotClass(status)}`} />
      <span style={{ textTransform: 'capitalize' }}>{(status || '').replaceAll('_', ' ')}</span>
    </span>
  )
}

export function MaskedAccount({ value }) {
  const [reveal, setReveal] = useState(false)
  if (!value) return <span className="muted">—</span>
  const masked = value.length > 4 ? `••••${value.slice(-4)}` : value
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
      <span className="mono">{reveal ? value : masked}</span>
      <button
        type="button"
        className="btn btn-ghost btn-sm"
        aria-label={reveal ? 'Hide account number' : 'Show account number'}
        onClick={() => setReveal((r) => !r)}
        style={{ height: '24px', padding: '0 4px' }}
      >
        {reveal ? <IconEyeOff /> : <IconEye />}
      </button>
    </span>
  )
}

export function StatusTimeline({ history }) {
  if (!history?.length) return <div className="empty-state">No status updates yet</div>
  return (
    <ul className="timeline">
      {history.map((h) => (
        <li key={h.id}>
          <div className="timeline-head">
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
              {h.from_status ? (
                <>
                  <span className="muted" style={{ textTransform: 'capitalize' }}>
                    {h.from_status.replaceAll('_', ' ')}
                  </span>
                  <span className="muted">→</span>
                </>
              ) : null}
              <StatusLabel status={h.to_status} />
            </span>
            <span className="muted num" style={{ fontSize: '12px' }}>
              {h.changed_by_name ? `${h.changed_by_name} · ` : ''}
              {fmtTime(h.changed_at)}
            </span>
          </div>
          {h.reason && (
            <div className="secondary" style={{ marginTop: '4px' }}>
              {h.reason}
            </div>
          )}
        </li>
      ))}
    </ul>
  )
}

export function DocumentsTable({ vendorId, documents, canDelete, onChanged }) {
  const [err, setErr] = useState('')

  async function download(doc) {
    setErr('')
    try {
      await apiDownload(`/vendors/${vendorId}/documents/${doc.id}/download`, doc.filename)
    } catch (e) {
      setErr(e.message)
    }
  }

  async function remove(doc) {
    setErr('')
    try {
      await api(`/vendors/me/documents/${doc.id}`, { method: 'DELETE' })
      await onChanged()
    } catch (e) {
      setErr(e.message)
    }
  }

  return (
    <>
      {err && <div role="alert" className="notice error">{err}</div>}
      {!documents.length ? (
        <div className="empty-state">No documents uploaded yet</div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>File</th>
                <th>Type</th>
                <th>Doc number</th>
                <th>Expires</th>
                <th>Size</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {documents.map((d) => (
                <tr key={d.id}>
                  <td>
                    <div style={{ fontWeight: 500 }}>{d.filename}</div>
                    {d.is_mandatory && <div className="muted" style={{ fontSize: '12px' }}>Mandatory</div>}
                  </td>
                  <td className="secondary" style={{ textTransform: 'capitalize' }}>
                    {d.doc_type.replaceAll('_', ' ')}
                  </td>
                  <td className="mono secondary">{d.document_number || '—'}</td>
                  <td className="num secondary">{d.expires_at || '—'}</td>
                  <td className="num secondary">{fmtBytes(d.size_bytes)}</td>
                  <td>
                    <div className="row-actions">
                      <button type="button" className="btn btn-sm" onClick={() => download(d)}>
                        <IconDownload />
                        <span>Download</span>
                      </button>
                      {canDelete && (
                        <button type="button" className="btn btn-danger btn-sm" onClick={() => remove(d)}>
                          Delete
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}

function DocumentUploadForm({ mandatoryTypes, onUploaded }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setErr('')
    setMsg('')
    const fd = new FormData(e.target)
    for (const k of ['document_number', 'issued_at', 'expires_at']) {
      if (!fd.get(k)) fd.delete(k)
    }
    try {
      await api('/vendors/me/documents', { method: 'POST', body: fd })
      e.target.reset()
      setMsg('Document uploaded')
      await onUploaded()
    } catch (e2) {
      setErr(e2.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} style={{ marginTop: '20px', paddingTop: '20px', borderTop: '1px solid var(--border)' }}>
      <h3 style={{ margin: '0 0 12px', fontSize: '14px', fontWeight: 500 }}>Upload document</h3>
      <div className="form-grid-2">
        <label className="field">
          <span className="field-label">Type</span>
          <select name="doc_type" defaultValue="tax_certificate">
            {DOC_TYPES.map((t) => (
              <option key={t.id} value={t.id}>
                {t.label}{mandatoryTypes.includes(t.id) ? ' (required)' : ''}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span className="field-label">Document number</span>
          <input name="document_number" type="text" placeholder="Optional" />
        </label>
        <label className="field">
          <span className="field-label">Issued date</span>
          <input name="issued_at" type="date" />
        </label>
        <label className="field">
          <span className="field-label">Expiry date</span>
          <input name="expires_at" type="date" />
        </label>
      </div>
      <label className="field">
        <span className="field-label">File (PDF, JPG, PNG up to 10 MB)</span>
        <input name="file" type="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" required />
      </label>
      {err && <div role="alert" className="notice error">{err}</div>}
      {msg && <div role="status" className="notice success">{msg}</div>}
      <button type="submit" className="btn btn-primary" disabled={busy}>
        {busy ? 'Uploading' : 'Upload document'}
      </button>
    </form>
  )
}

export function BankChangeRequestForm({ endpoint, onDone }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setErr('')
    setMsg('')
    const f = new FormData(e.target)
    try {
      await api(endpoint, {
        method: 'POST',
        body: {
          bank_name: f.get('bank_name').trim(),
          account_holder: f.get('account_holder').trim(),
          account_number: f.get('account_number').trim(),
          routing_code: f.get('routing_code').trim(),
          swift_code: (f.get('swift_code') || '').trim() || null,
        },
      })
      e.target.reset()
      setMsg('Bank change submitted for second-user approval. Current details remain active.')
      await onDone()
    } catch (e2) {
      setErr(e2.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} style={{ marginTop: '20px', paddingTop: '20px', borderTop: '1px solid var(--border)' }}>
      <h3 style={{ margin: '0 0 4px', fontSize: '14px', fontWeight: 500 }}>Request bank detail change</h3>
      <p className="muted" style={{ margin: '0 0 16px', fontSize: '13px' }}>
        Existing active bank details remain in use until a second internal user approves this request.
      </p>
      <div className="form-grid-2">
        <label className="field">
          <span className="field-label">Bank name</span>
          <input name="bank_name" type="text" required />
        </label>
        <label className="field">
          <span className="field-label">Account holder</span>
          <input name="account_holder" type="text" required />
        </label>
        <label className="field">
          <span className="field-label">Account number</span>
          <input name="account_number" type="text" required minLength={4} />
        </label>
        <label className="field">
          <span className="field-label">Routing / IFSC code</span>
          <input name="routing_code" type="text" required minLength={2} />
        </label>
        <label className="field">
          <span className="field-label">SWIFT code</span>
          <input name="swift_code" type="text" placeholder="Optional" />
        </label>
      </div>
      {err && <div role="alert" className="notice error">{err}</div>}
      {msg && <div role="status" className="notice success">{msg}</div>}
      <button type="submit" className="btn btn-primary" disabled={busy}>
        {busy ? 'Submitting' : 'Submit request'}
      </button>
    </form>
  )
}

export default function VendorOnboarding({ me, onVendorUpdated }) {
  const [detail, setDetail] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [step, setStep] = useState('company')
  const [editingContactId, setEditingContactId] = useState(null)
  const [submitBusy, setSubmitBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      const data = await api('/vendors/me')
      setDetail(data)
      setStep(data.vendor.onboarding_step || 'company')
      setError('')
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  async function goToStep(next) {
    setStep(next)
    setNotice('')
    setError('')
    if (detail?.vendor.status === 'draft' && detail.vendor.onboarding_step !== next) {
      await api('/vendors/me', { method: 'PATCH', body: { onboarding_step: next } }).catch(() => {})
    }
  }

  async function saveProfile(e, nextStep) {
    e.preventDefault()
    setError('')
    setNotice('')
    const f = new FormData(e.target)
    const body = { onboarding_step: nextStep || step }
    for (const [k, v] of f.entries()) body[k] = v.toString().trim()
    try {
      await api('/vendors/me', { method: 'PATCH', body })
      await load()
      if (onVendorUpdated) await onVendorUpdated()
      if (nextStep) setStep(nextStep)
      setNotice('Draft saved')
    } catch (err) {
      setError(err.message)
    }
  }

  async function saveContact(e) {
    e.preventDefault()
    setError('')
    setNotice('')
    const f = new FormData(e.target)
    const payload = {
      name: f.get('name').trim(),
      email: f.get('email').trim(),
      phone: f.get('phone').trim() || null,
      role_title: f.get('role_title').trim() || null,
      is_primary: e.target.is_primary.checked,
    }
    try {
      if (editingContactId) {
        await api(`/vendors/me/contacts/${editingContactId}`, { method: 'PATCH', body: payload })
        setEditingContactId(null)
        setNotice('Contact updated')
      } else {
        await api('/vendors/me/contacts', { method: 'POST', body: payload })
        setNotice('Contact added')
      }
      e.target.reset()
      await load()
    } catch (err) {
      setError(err.message)
    }
  }

  async function removeContact(id) {
    setError('')
    try {
      await api(`/vendors/me/contacts/${id}`, { method: 'DELETE' })
      await load()
    } catch (err) {
      setError(err.message)
    }
  }

  async function saveBank(e) {
    e.preventDefault()
    setError('')
    setNotice('')
    const f = new FormData(e.target)
    try {
      await api('/vendors/me/bank', {
        method: 'PUT',
        body: {
          bank_name: f.get('bank_name').trim(),
          account_holder: f.get('account_holder').trim(),
          account_number: f.get('account_number').trim(),
          routing_code: f.get('routing_code').trim(),
          swift_code: (f.get('swift_code') || '').trim() || null,
        },
      })
      await load()
      setNotice('Bank details saved')
    } catch (err) {
      setError(err.message)
    }
  }

  async function submitApplication() {
    setSubmitBusy(true)
    setError('')
    setNotice('')
    try {
      await api('/vendors/me/submit', { method: 'POST' })
      await load()
      if (onVendorUpdated) await onVendorUpdated()
      setNotice('Application submitted for procurement review')
    } catch (err) {
      setError(err.message)
    } finally {
      setSubmitBusy(false)
    }
  }

  async function cancelBankChange(changeId) {
    setError('')
    try {
      await api(`/vendors/${detail.vendor.id}/bank-changes/${changeId}`, { method: 'DELETE' })
      setNotice('Bank change request cancelled')
      await load()
    } catch (err) {
      setError(err.message)
    }
  }

  if (loading) return <div className="empty-state">Loading company profile</div>
  if (!detail) return <div role="alert" className="notice error">{error || 'Unable to load profile'}</div>

  const { vendor, contacts, bank_details: banks, documents, history, missing, mandatory_doc_types: mandatoryDocs } = detail
  const activeBank = banks.find((b) => b.status === 'active')
  const pendingBank = banks.find((b) => b.status === 'pending')
  const missingEntries = Object.entries(missing || {})
  const stepComplete = (id) => !missingEntries.some(([k]) => k === id || k.startsWith(`${id}.`))
  const editingContact = editingContactId ? contacts.find((c) => c.id === editingContactId) : null

  return (
    <div className="enter">
      <div className="card">
        <div className="card-head" style={{ marginBottom: vendor.rejection_reason ? '12px' : 0 }}>
          <div>
            <h2 style={{ fontSize: '18px' }}>{vendor.name}</h2>
            <p className="mono">{vendor.vendor_code} · Tax ID {vendor.tax_id}</p>
          </div>
          <StatusLabel status={vendor.status} />
        </div>
        {vendor.rejection_reason && (
          <div className={`notice ${vendor.status === 'draft' ? 'warn' : 'error'}`} style={{ marginBottom: 0 }}>
            <strong>Reviewer note:</strong> {vendor.rejection_reason}
          </div>
        )}
      </div>

      {error && <div role="alert" className="notice error">{error}</div>}
      {notice && <div role="status" className="notice success">{notice}</div>}

      {vendor.status === 'draft' ? (
        <div className="split-grid">
          <div className="card">
            <nav className="stepper" aria-label="Onboarding steps">
              {STEPS.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  className={`step-btn ${step === s.id ? 'active' : ''}`}
                  onClick={() => goToStep(s.id)}
                >
                  <span className={`step-dot ${stepComplete(s.id) ? 'done' : ''}`} />
                  <span>{s.label}</span>
                </button>
              ))}
            </nav>

            {step === 'company' && (
              <form onSubmit={(e) => saveProfile(e, 'contacts')}>
                <div className="form-grid-2">
                  <label className="field">
                    <span className="field-label">Display name</span>
                    <input name="name" type="text" defaultValue={vendor.name || ''} required />
                  </label>
                  <label className="field">
                    <span className="field-label">Legal name</span>
                    <input name="legal_name" type="text" defaultValue={vendor.legal_name || ''} required />
                  </label>
                  <label className="field">
                    <span className="field-label">Business type</span>
                    <input name="business_type" type="text" defaultValue={vendor.business_type || ''} placeholder="Private limited, LLC" />
                  </label>
                  <label className="field">
                    <span className="field-label">Category</span>
                    <input name="category" type="text" defaultValue={vendor.category || ''} placeholder="IT hardware, Logistics" />
                  </label>
                  <label className="field">
                    <span className="field-label">Website</span>
                    <input name="website" type="text" defaultValue={vendor.website || ''} placeholder="https://" />
                  </label>
                  <label className="field">
                    <span className="field-label">Country</span>
                    <input name="country" type="text" defaultValue={vendor.country || ''} required />
                  </label>
                  <label className="field" style={{ gridColumn: '1 / -1' }}>
                    <span className="field-label">Street address</span>
                    <input name="address" type="text" defaultValue={vendor.address || ''} />
                  </label>
                  <label className="field">
                    <span className="field-label">City</span>
                    <input name="city" type="text" defaultValue={vendor.city || ''} />
                  </label>
                  <label className="field">
                    <span className="field-label">State / Region</span>
                    <input name="state" type="text" defaultValue={vendor.state || ''} />
                  </label>
                  <label className="field">
                    <span className="field-label">Postal code</span>
                    <input name="postal_code" type="text" defaultValue={vendor.postal_code || ''} />
                  </label>
                </div>
                <div className="action-bar">
                  <button type="submit" className="btn btn-primary">Save and continue</button>
                </div>
              </form>
            )}

            {step === 'contacts' && (
              <div>
                {contacts.length === 0 ? (
                  <div className="empty-state">Add at least one contact for this company</div>
                ) : (
                  <div className="table-wrap" style={{ marginBottom: '20px' }}>
                    <table>
                      <thead>
                        <tr><th>Name</th><th>Email</th><th>Phone</th><th>Title</th><th></th></tr>
                      </thead>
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
                            <td>
                              <div className="row-actions">
                                <button type="button" className="btn btn-sm" onClick={() => setEditingContactId(c.id)}>
                                  Edit
                                </button>
                                <button type="button" className="btn btn-danger btn-sm" onClick={() => removeContact(c.id)}>
                                  Remove
                                </button>
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                <form key={editingContactId || 'new'} onSubmit={saveContact}>
                  <h3 style={{ margin: '0 0 12px', fontSize: '14px', fontWeight: 500 }}>
                    {editingContact ? 'Edit contact' : 'Add contact'}
                  </h3>
                  <div className="form-grid-2">
                    <label className="field">
                      <span className="field-label">Name</span>
                      <input name="name" type="text" defaultValue={editingContact?.name || ''} required />
                    </label>
                    <label className="field">
                      <span className="field-label">Email</span>
                      <input name="email" type="email" defaultValue={editingContact?.email || ''} required />
                    </label>
                    <label className="field">
                      <span className="field-label">Phone</span>
                      <input name="phone" type="text" defaultValue={editingContact?.phone || ''} />
                    </label>
                    <label className="field">
                      <span className="field-label">Role / Title</span>
                      <input name="role_title" type="text" defaultValue={editingContact?.role_title || ''} />
                    </label>
                  </div>
                  <label className="check-row">
                    <input name="is_primary" type="checkbox" defaultChecked={editingContact?.is_primary || false} />
                    <span>Primary contact</span>
                  </label>
                  <div className="action-bar">
                    <button type="submit" className="btn btn-primary">
                      {editingContact ? 'Save contact' : 'Add contact'}
                    </button>
                    {editingContact && (
                      <button type="button" className="btn" onClick={() => setEditingContactId(null)}>
                        Cancel
                      </button>
                    )}
                    <button type="button" className="btn" onClick={() => goToStep('tax')}>
                      Continue to Tax
                    </button>
                  </div>
                </form>
              </div>
            )}

            {step === 'tax' && (
              <form onSubmit={(e) => saveProfile(e, 'bank')}>
                <div className="form-grid-2">
                  <label className="field">
                    <span className="field-label">Tax ID</span>
                    <input name="tax_id" type="text" defaultValue={vendor.tax_id || ''} required />
                  </label>
                  <label className="field">
                    <span className="field-label">Tax country</span>
                    <input name="tax_country" type="text" defaultValue={vendor.tax_country || ''} required />
                  </label>
                  <label className="field" style={{ gridColumn: '1 / -1' }}>
                    <span className="field-label">Registered tax name</span>
                    <input name="tax_registered_name" type="text" defaultValue={vendor.tax_registered_name || ''} />
                  </label>
                </div>
                <div className="action-bar">
                  <button type="submit" className="btn btn-primary">Save and continue</button>
                </div>
              </form>
            )}

            {step === 'bank' && (
              <form onSubmit={saveBank}>
                <div className="form-grid-2">
                  <label className="field">
                    <span className="field-label">Bank name</span>
                    <input name="bank_name" type="text" defaultValue={activeBank?.bank_name || ''} required />
                  </label>
                  <label className="field">
                    <span className="field-label">Account holder</span>
                    <input name="account_holder" type="text" defaultValue={activeBank?.account_holder || ''} required />
                  </label>
                  <label className="field">
                    <span className="field-label">Account number</span>
                    <input name="account_number" type="text" defaultValue={activeBank?.account_number || ''} required minLength={4} />
                  </label>
                  <label className="field">
                    <span className="field-label">Routing / IFSC code</span>
                    <input name="routing_code" type="text" defaultValue={activeBank?.routing_code || ''} required minLength={2} />
                  </label>
                  <label className="field">
                    <span className="field-label">SWIFT code</span>
                    <input name="swift_code" type="text" defaultValue={activeBank?.swift_code || ''} placeholder="Optional" />
                  </label>
                </div>
                <div className="action-bar">
                  <button type="submit" className="btn btn-primary">Save bank details</button>
                  <button type="button" className="btn" onClick={() => goToStep('documents')}>
                    Continue to Documents
                  </button>
                </div>
              </form>
            )}

            {step === 'documents' && (
              <div>
                <DocumentsTable
                  vendorId={vendor.id}
                  documents={documents}
                  canDelete
                  onChanged={load}
                />
                <DocumentUploadForm mandatoryTypes={mandatoryDocs} onUploaded={load} />
              </div>
            )}
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h2>Submission checklist</h2>
                <p>{missingEntries.length === 0 ? 'Ready for review' : `${missingEntries.length} item(s) remaining`}</p>
              </div>
            </div>
            <div>
              {STEPS.map((s) => {
                const done = stepComplete(s.id)
                return (
                  <div key={s.id} className="checklist-item">
                    <span className="status-text">
                      <span className={`status-dot ${done ? 'active' : ''}`} />
                      <span style={{ color: done ? 'var(--ink)' : 'var(--ink-2)' }}>{s.label}</span>
                    </span>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => goToStep(s.id)}>
                      {done ? 'Edit' : 'Complete'}
                    </button>
                  </div>
                )
              })}
            </div>
            <div style={{ marginTop: '20px' }}>
              <button
                type="button"
                className="btn btn-primary btn-block"
                disabled={submitBusy || missingEntries.length > 0}
                onClick={submitApplication}
              >
                {submitBusy ? 'Submitting' : 'Submit application'}
              </button>
            </div>
          </div>
        </div>
      ) : (
        <div className="split-grid">
          <div>
            <div className="card">
              <div className="card-head"><h2>Company and tax details</h2></div>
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
                <dt>Tax ID</dt><dd className="mono">{vendor.tax_id}</dd>
                <dt>Tax country</dt><dd>{vendor.tax_country || '—'}</dd>
                <dt>Tax name</dt><dd>{vendor.tax_registered_name || '—'}</dd>
              </dl>
            </div>

            <div className="card">
              <div className="card-head"><h2>Contacts</h2></div>
              {!contacts.length ? (
                <div className="empty-state">No contacts recorded</div>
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
              {vendor.status === 'approved' && (
                <DocumentUploadForm mandatoryTypes={mandatoryDocs} onUploaded={load} />
              )}
            </div>
          </div>

          <div>
            <div className="card">
              <div className="card-head"><h2>Bank details</h2></div>
              {activeBank ? (
                <dl className="kv-list">
                  <dt>Status</dt><dd><StatusLabel status="active" /></dd>
                  <dt>Bank</dt><dd>{activeBank.bank_name}</dd>
                  <dt>Holder</dt><dd>{activeBank.account_holder}</dd>
                  <dt>Account</dt><dd><MaskedAccount value={activeBank.account_number} /></dd>
                  <dt>Routing</dt><dd className="mono">{activeBank.routing_code}</dd>
                  {activeBank.swift_code && <><dt>SWIFT</dt><dd className="mono">{activeBank.swift_code}</dd></>}
                </dl>
              ) : (
                <div className="empty-state">No active bank record</div>
              )}

              {pendingBank && (
                <div className="notice warn" style={{ marginTop: '16px', marginBottom: 0 }}>
                  <div style={{ fontWeight: 500, marginBottom: '4px' }}>Pending change awaiting approval</div>
                  <div>{pendingBank.bank_name} · <span className="mono">{pendingBank.routing_code}</span></div>
                  <div style={{ marginTop: '4px' }}><MaskedAccount value={pendingBank.account_number} /></div>
                  {pendingBank.requested_by === me.id && (
                    <div style={{ marginTop: '12px' }}>
                      <button type="button" className="btn btn-sm" onClick={() => cancelBankChange(pendingBank.id)}>
                        Cancel request
                      </button>
                    </div>
                  )}
                </div>
              )}

              {vendor.status === 'approved' && !pendingBank && (
                <BankChangeRequestForm endpoint="/vendors/me/bank-changes" onDone={load} />
              )}
            </div>

            <div className="card">
              <div className="card-head"><h2>Status history</h2></div>
              <StatusTimeline history={history} />
            </div>
          </div>
        </div>
      )}

      {vendor.status === 'draft' && history.length > 0 && (
        <div className="card">
          <div className="card-head"><h2>Status history</h2></div>
          <StatusTimeline history={history} />
        </div>
      )}
    </div>
  )
}
