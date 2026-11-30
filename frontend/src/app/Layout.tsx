import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet } from 'react-router-dom'

import { useCurrentUser } from '../features/auth/useAuth'
import { useCan } from '../features/auth/usePermissions'
import { api } from '../lib/api'
import { useVault } from '../offline/hooks'
import { SignOutButton } from '../offline/SignOutButton'
import { StatusIndicator } from '../offline/StatusIndicator'
import { startAutoSync } from '../offline/sync'
import { touch } from '../offline/vault'
import { MODULES } from './modules'

export function Layout() {
  const [open, setOpen] = useState(false)
  const user = useCurrentUser()
  const can = useCan()
  const [badge, setBadge] = useState(0)
  const vault = useVault()
  const canApprovals = can('approvals', 'VIEW')
  const visibleModules = MODULES.filter((module) => can(module.permission, 'VIEW'))

  useEffect(() => {
    if (!canApprovals) return
    let cancelled = false
    api<{ pending: number; unread_notifications: number }>('/approvals/summary/')
      .then((s) => !cancelled && setBadge(s.pending + s.unread_notifications))
      .catch(() => undefined) // a badge is a convenience; the page itself reports errors
    return () => {
      cancelled = true
    }
  }, [canApprovals])

  // While local data is unlocked: keep it unlocked while the person is active, and keep it in
  // sync (on open, on regaining the connection, on a timer).
  useEffect(() => {
    if (vault.status !== 'unlocked') return
    const activity = () => touch()
    const events = ['keydown', 'pointerdown', 'touchstart', 'scroll']
    events.forEach((name) => window.addEventListener(name, activity, { passive: true }))
    const stop = startAutoSync()
    return () => {
      events.forEach((name) => window.removeEventListener(name, activity))
      stop()
    }
  }, [vault.status])

  useEffect(() => {
    if (!open) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open])

  const close = () => setOpen(false)

  return (
    <div className="app">
      <aside id="sidebar" className={`sidebar${open ? ' open' : ''}`}>
        <div className="sidebar-brand">
          <span className="brand-mark">TCOS</span>
          <span className="brand-sub">Tuleeni Orphans Home</span>
        </div>
        <nav aria-label="Main navigation">
          <ul className="nav-list">
            <li>
              <NavLink to="/" end onClick={close}>
                Dashboard
              </NavLink>
            </li>
            {visibleModules.map((module) => (
              <li key={module.slug}>
                <NavLink to={`/modules/${module.slug}`} onClick={close}>
                  {module.name}
                </NavLink>
              </li>
            ))}
            {canApprovals && (
              <li>
                <NavLink to="/approvals" onClick={close}>
                  Approval Centre
                  {badge > 0 && (
                    <span className="badge" aria-label={`${badge} waiting`}>
                      {badge}
                    </span>
                  )}
                </NavLink>
              </li>
            )}
            {can('users', 'VIEW') && (
              <li>
                <NavLink to="/administration/users" onClick={close}>
                  Users
                </NavLink>
              </li>
            )}
            {can('users', 'VIEW') && (
              <li>
                <NavLink to="/administration/roles" onClick={close}>
                  Roles and permissions
                </NavLink>
              </li>
            )}
            {can('administration', 'VIEW') && (
              <li>
                <NavLink to="/administration/organisation" onClick={close}>
                  Organisation
                </NavLink>
              </li>
            )}
            {can('administration', 'VIEW') && (
              <li>
                <NavLink to="/administration/reference-figures" onClick={close}>
                  Reference figures
                </NavLink>
              </li>
            )}
            {can('administration', 'VIEW') && (
              <li>
                <NavLink to="/directory" onClick={close}>
                  Directory
                </NavLink>
              </li>
            )}
            {canApprovals && (
              <li>
                <NavLink to="/approvals/board-representative" onClick={close}>
                  Board representative
                </NavLink>
              </li>
            )}
            {vault.status === 'unlocked' && (
              <>
                <li>
                  <NavLink to="/offline/requests" onClick={close}>
                    Requests on this device
                  </NavLink>
                </li>
                <li>
                  <NavLink to="/sync/issues" onClick={close}>
                    Sync issues
                  </NavLink>
                </li>
                <li>
                  <NavLink to="/sync/history" onClick={close}>
                    Sync history
                  </NavLink>
                </li>
              </>
            )}
            {can('devices', 'VIEW') && (
              <li>
                <NavLink to="/administration/devices" onClick={close}>
                  Devices
                </NavLink>
              </li>
            )}
            {can('sync_review', 'VIEW') && (
              <li>
                <NavLink to="/administration/held-changes" onClick={close}>
                  Held changes
                </NavLink>
              </li>
            )}
            {can('audit', 'VIEW') && (
              <li>
                <NavLink to="/administration/audit" onClick={close}>
                  Audit log
                </NavLink>
              </li>
            )}
            {can('audit', 'VIEW') && (
              <li>
                <NavLink to="/administration/access-review" onClick={close}>
                  Access review
                </NavLink>
              </li>
            )}
          </ul>
        </nav>
      </aside>

      {open && <div className="overlay" data-testid="overlay" onClick={close} />}

      <div className="main">
        <header className="topbar">
          <button
            type="button"
            className="menu-button"
            aria-label={open ? 'Close navigation' : 'Open navigation'}
            aria-expanded={open}
            aria-controls="sidebar"
            onClick={() => setOpen((value) => !value)}
          >
            <span aria-hidden="true">☰</span>
          </button>
          <span className="topbar-title">Tuleeni Children Operating System</span>
          <StatusIndicator />
          <div className="topbar-user">
            <Link to="/account" className="topbar-name">
              {user.full_name}
            </Link>
            <SignOutButton />
          </div>
        </header>
        <main className="content">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
