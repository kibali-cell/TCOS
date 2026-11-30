import { useEffect, useState } from 'react'

import { api } from '../../lib/api'
import type { Paged } from '../organisation/types'
import type { DirectoryPerson } from './types'

/** Name, position and department. Whoever may also see usernames gets them from the server. */
export function DirectoryPage() {
  const [query, setQuery] = useState('')
  const [rows, setRows] = useState<DirectoryPerson[] | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const handle = setTimeout(() => {
      api<Paged<DirectoryPerson>>(`/organisation/people/?q=${encodeURIComponent(query)}`)
        .then((page) => {
          setRows(page.results)
          setFailed(false)
        })
        .catch(() => setFailed(true))
    }, 200)
    return () => clearTimeout(handle)
  }, [query])

  return (
    <>
      <h1>Directory</h1>
      <p className="muted">
        Staff by name, position and department. Contact details and accounts are not shown here.
      </p>
      <label htmlFor="dir-search">Search the directory</label>
      <input id="dir-search" value={query} onChange={(e) => setQuery(e.target.value)} />
      {failed && (
        <p role="alert" className="form-error">
          Could not load the directory.
        </p>
      )}
      {rows === null && !failed && <p role="status">Loading…</p>}
      {rows?.length === 0 && <p>No one matches.</p>}
      {rows && rows.length > 0 && (
        <div className="table-wrap">
          <table className="audit-table" aria-label="Directory">
            <thead>
              <tr>
                <th>Name</th>
                <th>Position</th>
                <th>Department</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id}>
                  <td data-label="Name">{p.full_name}</td>
                  <td data-label="Position">{p.position || 'Not assigned'}</td>
                  <td data-label="Department">{p.department || 'Not assigned'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}
