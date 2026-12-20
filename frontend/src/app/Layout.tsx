import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet } from 'react-router-dom'
import {
  BadgeCheck,
  Building2,
  ClipboardCheck,
  Contact,
  History,
  KeyRound,
  Landmark,
  LayoutDashboard,
  MonitorSmartphone,
  Network,
  PauseCircle,
  ScrollText,
  ShieldCheck,
  Smartphone,
  TriangleAlert,
  UserCog,
  type LucideIcon,
} from 'lucide-react'

import { useAuth, useCurrentUser } from '../features/auth/useAuth'
import { useCan } from '../features/auth/usePermissions'
import { api } from '../lib/api'
import { useVault } from '../offline/hooks'
import { SignOutButton } from '../offline/SignOutButton'
import { StatusIndicator } from '../offline/StatusIndicator'
import { startAutoSync } from '../offline/sync'
import { touch } from '../offline/vault'
import { MODULES, MODULE_ICONS } from './modules'
import { BrandLogo } from '../components/BrandLogo'
import { NotificationBell } from '../components/NotificationBell'

interface NavItem {
  to: string
  label: string
  icon: LucideIcon
  end?: boolean
  badge?: number
}
interface NavGroup {
  label: string
  items: NavItem[]
}

export function Layout() {
  const [open, setOpen] = useState(false)
  const user = useCurrentUser()
  const { state: authState } = useAuth()
  const setupFirst =
    authState.status === 'signed-in' &&
    (authState.user.must_change_password || authState.twoFactor.setup_required)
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

  const unlocked = vault.status === 'unlocked'
  const groups: NavGroup[] = [
    {
      label: 'Workspace',
      items: [
        { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
        ...(canApprovals
          ? [{ to: '/approvals', label: 'Approval Centre', icon: ClipboardCheck, badge }]
          : []),
        ...(canApprovals
          ? [
              {
                to: '/approvals/board-representative',
                label: 'Board representative',
                icon: Landmark,
              },
            ]
          : []),
        ...(unlocked
          ? [
              { to: '/offline/requests', label: 'Requests on this device', icon: Smartphone },
              { to: '/sync/issues', label: 'Sync issues', icon: TriangleAlert },
              { to: '/sync/history', label: 'Sync history', icon: History },
            ]
          : []),
      ],
    },
    {
      label: 'Administration',
      items: [
        ...(can('users', 'VIEW')
          ? [
              { to: '/administration/users', label: 'Users', icon: UserCog },
              { to: '/administration/roles', label: 'Roles and permissions', icon: ShieldCheck },
            ]
          : []),
        ...(can('administration', 'VIEW')
          ? [
              { to: '/administration/organisation', label: 'Organisation', icon: Network },
              {
                to: '/administration/reference-figures',
                label: 'Reference figures',
                icon: BadgeCheck,
              },
              { to: '/directory', label: 'Directory', icon: Contact },
            ]
          : []),
        ...(can('devices', 'VIEW')
          ? [{ to: '/administration/devices', label: 'Devices', icon: MonitorSmartphone }]
          : []),
        ...(can('sync_review', 'VIEW')
          ? [{ to: '/administration/held-changes', label: 'Held changes', icon: PauseCircle }]
          : []),
        ...(can('audit', 'VIEW')
          ? [
              { to: '/administration/audit', label: 'Audit log', icon: ScrollText },
              { to: '/administration/access-review', label: 'Access review', icon: KeyRound },
            ]
          : []),
      ],
    },
    {
      label: 'Departments',
      items: visibleModules.map((module) => ({
        to: module.to ?? `/modules/${module.slug}`,
        label: module.name,
        icon: MODULE_ICONS[module.slug] ?? Building2,
      })),
    },
  ].filter((group) => group.items.length > 0)

  const close = () => setOpen(false)

  return (
    <div className="app">
      <aside id="sidebar" className={`sidebar${open ? ' open' : ''}`}>
        <div className="sidebar-brand">
          <BrandLogo size="sm" />
          <span className="brand-mark">TCOS</span>
          <span className="brand-sub">Tuleeni Orphans Home</span>
        </div>
        <nav aria-label="Main navigation">
          {setupFirst && (
            <p className="nav-locked" role="note">
              Finish setting up your account (see My account) to unlock the menu.
            </p>
          )}
          {(setupFirst ? [] : groups).map((group) => (
            <div key={group.label} className="nav-group">
              <p className="nav-label">{group.label}</p>
              <ul className="nav-list">
                {group.items.map((item) => (
                  <li key={item.to}>
                    <NavLink to={item.to} end={item.end} onClick={close}>
                      <item.icon className="nav-icon" aria-hidden="true" size={18} />
                      <span className="nav-text">{item.label}</span>
                      {item.badge ? (
                        <span className="badge" aria-label={`${item.badge} waiting`}>
                          {item.badge}
                        </span>
                      ) : null}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          ))}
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
          {canApprovals && !setupFirst && <NotificationBell />}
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
