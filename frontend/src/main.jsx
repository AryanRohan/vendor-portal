import { StrictMode, useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { api, login, logout, logoutAll, register, setOnUnauthorized } from './api.js'
import {
  BrandMark,
  IconBank,
  IconBuilding,
  IconClipboard,
  IconEye,
  IconEyeOff,
  IconFileText,
  IconHistory,
  IconLogout,
  IconSettings,
  IconUser,
  IconUsers,
} from './icons.jsx'
import {
  AuditView,
  BankApprovalsView,
  SettingsView,
  UsersView,
  VendorsView,
} from './InternalViews.jsx'
import VendorOnboarding, { fmtTime } from './VendorOnboarding.jsx'
import RfqsView from './RfqsView.jsx'
import PurchaseOrdersView from './PurchaseOrdersView.jsx'
import './style.css'

function initials(name = '') {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join('') || 'U'
}

function formatRole(role) {
  const map = {
    admin: 'Administrator',
    procurement: 'Procurement officer',
    finance: 'Finance approver',
    vendor: 'Vendor',
  }
  return map[role] || role
}

function describeAgent(ua) {
  if (!ua) return 'Browser'
  if (ua.includes('Edg/')) return 'Microsoft Edge'
  if (ua.includes('Chrome/')) return 'Google Chrome'
  if (ua.includes('Firefox/')) return 'Mozilla Firefox'
  if (ua.includes('Safari/')) return 'Safari'
  return ua.slice(0, 32)
}

function defaultPage(role) {
  if (role === 'vendor') return 'onboarding'
  if (role === 'finance') return 'bank_approvals'
  return 'vendors'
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

function AuthScreen({ onAuthenticated }) {
  const [mode, setMode] = useState('login')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  function switchMode(next) {
    setMode(next)
    setError('')
  }

  async function handleSubmit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    const f = new FormData(e.target)
    try {
      if (mode === 'login') {
        await login(f.get('email').trim(), f.get('password'))
      } else {
        await register({
          company: f.get('company').trim(),
          tax_id: f.get('tax_id').trim(),
          name: f.get('name').trim(),
          email: f.get('email').trim(),
          password: f.get('password'),
        })
      }
      await onAuthenticated()
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <main className="auth-panel">
      <div className="auth-wrap enter">
        <div className="brand-row auth-brand">
          <BrandMark />
          <span>Vendor portal</span>
        </div>

        <div className="auth-card">
          <div className="segmented" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'login'}
              className={mode === 'login' ? 'active' : ''}
              onClick={() => switchMode('login')}
            >
              Sign in
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'register'}
              className={mode === 'register' ? 'active' : ''}
              onClick={() => switchMode('register')}
            >
              Register
            </button>
          </div>

          <form onSubmit={handleSubmit}>
            {mode === 'register' && (
              <>
                <div className="form-grid-2">
                  <label className="field">
                    <span className="field-label">Company name</span>
                    <input name="company" type="text" required autoComplete="organization" placeholder="Northwind Ltd" />
                  </label>
                  <label className="field">
                    <span className="field-label">Tax ID</span>
                    <input name="tax_id" type="text" required placeholder="NW-1042" />
                  </label>
                </div>
                <label className="field">
                  <span className="field-label">Full name</span>
                  <input name="name" type="text" required autoComplete="name" placeholder="Maya Rao" />
                </label>
              </>
            )}

            <label className="field">
              <span className="field-label">Email</span>
              <input
                name="email"
                type="email"
                required
                autoComplete={mode === 'login' ? 'username' : 'email'}
                placeholder="name@company.com"
              />
            </label>

            <label className="field">
              <span className="field-label">Password</span>
              <PasswordInput
                name="password"
                minLength={mode === 'register' ? 10 : undefined}
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                placeholder={mode === 'register' ? 'Minimum 10 characters' : 'Password'}
              />
            </label>

            {error && <div role="alert" className="notice error">{error}</div>}

            <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
              {busy
                ? (mode === 'login' ? 'Signing in' : 'Creating account')
                : (mode === 'login' ? 'Sign in' : 'Create account')}
            </button>
          </form>
        </div>
      </div>
    </main>
  )
}

function AccountView({ me, onSignedOut }) {
  const [sessions, setSessions] = useState([])
  const [pwMsg, setPwMsg] = useState('')
  const [pwErr, setPwErr] = useState('')
  const [pwBusy, setPwBusy] = useState(false)

  const load = useCallback(async () => {
    const list = await api('/auth/sessions').catch(() => [])
    setSessions(list.filter((s) => !s.revoked_at))
  }, [])

  useEffect(() => { load() }, [load])

  async function revoke(s) {
    await api(`/auth/sessions/${s.id}`, { method: 'DELETE' })
    if (s.is_current) {
      onSignedOut()
    } else {
      await load()
    }
  }

  async function handleLogoutAll() {
    await logoutAll()
    onSignedOut()
  }

  async function handleChangePassword(e) {
    e.preventDefault()
    setPwBusy(true)
    setPwMsg('')
    setPwErr('')
    const f = new FormData(e.target)
    try {
      const res = await api('/auth/change-password', {
        method: 'POST',
        body: {
          current_password: f.get('current_password'),
          new_password: f.get('new_password'),
        },
      })
      e.target.reset()
      setPwMsg(`Password updated. Signed out ${res.revoked_other_sessions} other device(s).`)
      await load()
    } catch (err) {
      setPwErr(err.message)
    } finally {
      setPwBusy(false)
    }
  }

  return (
    <div className="enter">
      <div className="split-grid">
        <div className="card">
          <div className="card-head">
            <div>
              <h2>Profile</h2>
              <p>{formatRole(me.role)}</p>
            </div>
          </div>
          <dl className="kv-list" style={{ marginBottom: '20px' }}>
            <dt>Name</dt><dd>{me.name}</dd>
            <dt>Email</dt><dd className="mono">{me.email}</dd>
            {me.vendor_code && <><dt>Vendor code</dt><dd className="mono">{me.vendor_code}</dd></>}
          </dl>

          <form onSubmit={handleChangePassword} style={{ borderTop: '1px solid var(--border)', paddingTop: '20px' }}>
            <h3 style={{ margin: '0 0 12px', fontSize: '14px', fontWeight: 500 }}>Change password</h3>
            <div className="form-grid-2">
              <label className="field">
                <span className="field-label">Current password</span>
                <PasswordInput name="current_password" autoComplete="current-password" />
              </label>
              <label className="field">
                <span className="field-label">New password</span>
                <PasswordInput name="new_password" minLength={10} autoComplete="new-password" placeholder="Min 10 characters" />
              </label>
            </div>
            {pwErr && <div role="alert" className="notice error">{pwErr}</div>}
            {pwMsg && <div role="status" className="notice success">{pwMsg}</div>}
            <button type="submit" className="btn btn-primary" disabled={pwBusy}>
              {pwBusy ? 'Updating' : 'Update password'}
            </button>
          </form>
        </div>

        <div className="card">
          <div className="card-head">
            <div>
              <h2>Active sign-ins</h2>
              <p>{sessions.length} active</p>
            </div>
            {sessions.length > 1 && (
              <button type="button" className="btn btn-danger btn-sm" onClick={handleLogoutAll}>
                Sign out all
              </button>
            )}
          </div>
          {!sessions.length ? (
            <div className="empty-state">No active sessions</div>
          ) : (
            <ul className="timeline">
              {sessions.map((s) => (
                <li key={s.id}>
                  <div className="timeline-head">
                    <div>
                      <span style={{ fontWeight: 500 }}>{describeAgent(s.user_agent)}</span>
                      {s.is_current && <span className="muted" style={{ marginLeft: '8px', fontSize: '12px' }}>This device</span>}
                      <div className="muted num" style={{ fontSize: '12px' }}>Started {fmtTime(s.created_at)}</div>
                    </div>
                    <button type="button" className="btn btn-sm" onClick={() => revoke(s)}>
                      {s.is_current ? 'Sign out' : 'Revoke'}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  )
}

function App() {
  const [me, setMe] = useState(undefined)
  const [page, setPage] = useState('vendors')
  const [pendingBanks, setPendingBanks] = useState(0)
  const [selectedPoId, setSelectedPoId] = useState(null)

  const refreshCounts = useCallback(async (role) => {
    if (role !== 'vendor') {
      const sum = await api('/vendors/summary').catch(() => null)
      if (sum) setPendingBanks(sum.pending_bank_changes || 0)
    }
  }, [])

  const loadUser = useCallback(async () => {
    try {
      const profile = await api('/auth/me')
      setMe(profile)
      setPage((prev) => {
        if (!prev || prev === 'vendors' || prev === 'onboarding' || prev === 'bank_approvals') {
          return defaultPage(profile.role)
        }
        return prev
      })
      await refreshCounts(profile.role)
    } catch {
      setMe(null)
    }
  }, [refreshCounts])

  useEffect(() => {
    setOnUnauthorized(() => setMe(null))
    return () => setOnUnauthorized(null)
  }, [])

  useEffect(() => { loadUser() }, [loadUser])

  useEffect(() => {
    if (!me) return
    const checkSession = () => {
      if (document.visibilityState === 'visible') {
        api('/auth/me').catch(() => {})
      }
    }
    window.addEventListener('focus', checkSession)
    document.addEventListener('visibilitychange', checkSession)
    return () => {
      window.removeEventListener('focus', checkSession)
      document.removeEventListener('visibilitychange', checkSession)
    }
  }, [me])

  async function handleAuthenticated() {
    const profile = await api('/auth/me')
    setMe(profile)
    setPage(defaultPage(profile.role))
    await refreshCounts(profile.role)
  }

  async function handleLogout() {
    await logout()
    setMe(null)
  }

  if (me === undefined) {
    return <main className="auth-panel"><span className="muted">Loading</span></main>
  }

  if (!me) {
    return <AuthScreen onAuthenticated={handleAuthenticated} />
  }

  const isVendor = me.role === 'vendor'
  const isAdmin = me.role === 'admin'

  const titles = {
    onboarding: me.vendor_status === 'approved' ? 'Company profile' : 'Vendor onboarding',
    vendors: 'Vendors',
    bank_approvals: 'Bank approvals',
    rfqs: 'RFQs',
    purchase_orders: 'Purchase orders',
    users: 'Users',
    audit: 'Audit log',
    settings: 'Settings',
    account: 'Account',
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-row sidebar-brand">
          <BrandMark />
          <span>Vendor portal</span>
        </div>

        <div className="nav-section">Workspace</div>
        {isVendor ? (
          <>
            <button
              type="button"
              className={`nav-item ${page === 'onboarding' ? 'active' : ''}`}
              onClick={() => setPage('onboarding')}
            >
              <span className="nav-icon"><IconBuilding /></span>
              <span>{me.vendor_status === 'approved' ? 'Company profile' : 'Onboarding'}</span>
            </button>
            <button
              type="button"
              className={`nav-item ${page === 'rfqs' ? 'active' : ''}`}
              onClick={() => setPage('rfqs')}
            >
              <span className="nav-icon"><IconFileText /></span>
              <span>RFQs</span>
            </button>
            <button
              type="button"
              className={`nav-item ${page === 'purchase_orders' ? 'active' : ''}`}
              onClick={() => { setSelectedPoId(null); setPage('purchase_orders') }}
            >
              <span className="nav-icon"><IconClipboard /></span>
              <span>Purchase orders</span>
            </button>
          </>
        ) : (
          <>
            <button
              type="button"
              className={`nav-item ${page === 'vendors' ? 'active' : ''}`}
              onClick={() => setPage('vendors')}
            >
              <span className="nav-icon"><IconBuilding /></span>
              <span>Vendors</span>
            </button>
            <button
              type="button"
              className={`nav-item ${page === 'bank_approvals' ? 'active' : ''}`}
              onClick={() => setPage('bank_approvals')}
            >
              <span className="nav-icon"><IconBank /></span>
              <span>Bank approvals</span>
              {pendingBanks > 0 && <span className="nav-count">{pendingBanks}</span>}
            </button>
            <button
              type="button"
              className={`nav-item ${page === 'rfqs' ? 'active' : ''}`}
              onClick={() => setPage('rfqs')}
            >
              <span className="nav-icon"><IconFileText /></span>
              <span>RFQs</span>
            </button>
            <button
              type="button"
              className={`nav-item ${page === 'purchase_orders' ? 'active' : ''}`}
              onClick={() => { setSelectedPoId(null); setPage('purchase_orders') }}
            >
              <span className="nav-icon"><IconClipboard /></span>
              <span>Purchase orders</span>
            </button>
          </>
        )}

        {isAdmin && (
          <>
            <div className="nav-section">Administration</div>
            <button
              type="button"
              className={`nav-item ${page === 'users' ? 'active' : ''}`}
              onClick={() => setPage('users')}
            >
              <span className="nav-icon"><IconUsers /></span>
              <span>Users</span>
            </button>
            <button
              type="button"
              className={`nav-item ${page === 'audit' ? 'active' : ''}`}
              onClick={() => setPage('audit')}
            >
              <span className="nav-icon"><IconHistory /></span>
              <span>Audit log</span>
            </button>
            <button
              type="button"
              className={`nav-item ${page === 'settings' ? 'active' : ''}`}
              onClick={() => setPage('settings')}
            >
              <span className="nav-icon"><IconSettings /></span>
              <span>Settings</span>
            </button>
          </>
        )}

        <div className="sidebar-foot">
          <button
            type="button"
            className={`nav-item ${page === 'account' ? 'active' : ''}`}
            onClick={() => setPage('account')}
          >
            <span className="nav-icon"><IconUser /></span>
            <span>Account</span>
          </button>
          <div className="user-chip">
            <span className="avatar">{initials(me.name)}</span>
            <div className="user-chip-text">
              <div className="user-chip-name">{me.name}</div>
              <div className="user-chip-role">{formatRole(me.role)}</div>
            </div>
          </div>
          <button type="button" className="nav-item" onClick={handleLogout}>
            <span className="nav-icon"><IconLogout /></span>
            <span>Sign out</span>
          </button>
        </div>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <h1>{titles[page]}</h1>
          {me.vendor_code && (
            <div className="session-meta">
              <span className="mono">{me.vendor_code}</span>
            </div>
          )}
        </header>

        <main className="content">
          {page === 'onboarding' && isVendor && (
            <VendorOnboarding me={me} onVendorUpdated={loadUser} />
          )}
          {page === 'vendors' && !isVendor && (
            <VendorsView me={me} onSummaryChanged={() => refreshCounts(me.role)} />
          )}
          {page === 'bank_approvals' && !isVendor && (
            <BankApprovalsView me={me} onSummaryChanged={() => refreshCounts(me.role)} />
          )}
          {page === 'rfqs' && (
            <RfqsView
              me={me}
              onOpenPo={(poId) => {
                setSelectedPoId(poId)
                setPage('purchase_orders')
              }}
            />
          )}
          {page === 'purchase_orders' && (
            <PurchaseOrdersView
              me={me}
              initialPoId={selectedPoId}
              onClearInitialPo={() => setSelectedPoId(null)}
            />
          )}
          {page === 'users' && isAdmin && <UsersView currentUserId={me.id} />}
          {page === 'audit' && isAdmin && <AuditView />}
          {page === 'settings' && isAdmin && <SettingsView />}
          {page === 'account' && <AccountView me={me} onSignedOut={() => setMe(null)} />}
        </main>
      </div>
    </div>
  )
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>
)
