import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bell } from 'lucide-react'

import { api } from '../lib/api'
import { formatDateTime } from '../lib/format'
import type { NotificationItem } from '../features/approvals/types'

/** Bell with an unread count and a panel of the latest real notifications. */
export function NotificationBell() {
  const [open, setOpen] = useState(false)
  const [items, setItems] = useState<NotificationItem[] | null>(null)
  const [failed, setFailed] = useState(false)
  const box = useRef<HTMLDivElement>(null)

  const load = useCallback(() => {
    api<{ results: NotificationItem[] }>('/approvals/notifications/')
      .then((page) => {
        setItems(page.results)
        setFailed(false)
      })
      .catch(() => setFailed(true))
  }, [])

  useEffect(load, [load])

  useEffect(() => {
    if (!open) return
    const away = (event: MouseEvent) => {
      if (box.current && !box.current.contains(event.target as Node)) setOpen(false)
    }
    const key = (event: KeyboardEvent) => event.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', away)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('mousedown', away)
      document.removeEventListener('keydown', key)
    }
  }, [open])

  const unread = items?.filter((n) => !n.is_read).length ?? 0

  async function markRead() {
    await api('/approvals/notifications/', { method: 'POST', body: {} })
    load()
  }

  return (
    <div className="bell" ref={box}>
      <button
        type="button"
        className="bell-button"
        aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'}
        aria-expanded={open}
        onClick={() => {
          setOpen((v) => !v)
          if (!open) load()
        }}
      >
        <Bell size={20} aria-hidden="true" />
        {unread > 0 && <span className="bell-count">{unread > 9 ? '9+' : unread}</span>}
      </button>
      {open && (
        <div className="bell-panel card" role="dialog" aria-label="Notifications">
          <div className="bell-head">
            <strong>Notifications</strong>
            {unread > 0 && (
              <button type="button" className="link-button" onClick={() => void markRead()}>
                Mark all as read
              </button>
            )}
          </div>
          {failed && <p className="muted small">Notifications could not be loaded.</p>}
          {!failed && items === null && <p className="muted small">Loading…</p>}
          {items?.length === 0 && <p className="muted small">Nothing new.</p>}
          <ul className="bell-list">
            {items?.slice(0, 6).map((n) => (
              <li key={n.id} className={n.is_read ? '' : 'unread'}>
                <strong>{n.title}</strong>
                <span className="muted small">
                  {formatDateTime(n.created_at)}
                  {n.body ? ` · ${n.body}` : ''}
                </span>
                {n.request_id && (
                  <Link to={`/approvals/${n.request_id}`} onClick={() => setOpen(false)}>
                    Open the request
                  </Link>
                )}
              </li>
            ))}
          </ul>
          <Link to="/approvals?tab=notifications" onClick={() => setOpen(false)}>
            See all notifications
          </Link>
        </div>
      )}
    </div>
  )
}
