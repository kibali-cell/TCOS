import type { ReactNode } from 'react'
import { ShieldCheck } from 'lucide-react'

import { BrandLogo } from './BrandLogo'

/** The frame around every signed-out page: the Home's identity on the left (on wide screens),
 * the form on the right. It shows no figures or records: nothing here comes from the database. */
export function AuthShell({ children }: { children: ReactNode }) {
  return (
    <main className="auth">
      <aside className="auth-panel">
        <div className="auth-brand">
          <span className="auth-logo">
            <BrandLogo size="sm" />
          </span>
          <div>
            <p className="auth-name">Tuleeni Orphans Home</p>
            <p className="auth-place">Shinga Village · Uru South · Moshi Rural</p>
          </div>
        </div>
        <div className="auth-hero">
          <p className="eyebrow">Tuleeni Children Operating System</p>
          <p className="auth-headline">The Home of Hope and Better Future for the Children.</p>
        </div>
        <p className="auth-foot">
          <ShieldCheck size={18} aria-hidden="true" /> Access is logged and audited. Authorised
          staff only.
        </p>
      </aside>
      <section className="auth-form">
        <div className="auth-card">
          <div className="auth-mobile-brand">
            <BrandLogo size="sm" />
            <p className="login-brand">TCOS</p>
            <p className="login-brand-sub">Tuleeni Children Operating System</p>
          </div>
          {children}
        </div>
      </section>
    </main>
  )
}
