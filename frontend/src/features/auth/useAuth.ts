import { createContext, useContext } from 'react'

export interface User {
  id: string
  username: string
  full_name: string
  email: string
  phone: string
  status: string
  must_change_password: boolean
  last_login: string | null
}

export interface SessionInfo {
  idle_expires_at: string | null
  absolute_expires_at: string | null
}

/** {module: {ACTION: widest scope}}. For showing and hiding only; the server decides. */
export type Permissions = Record<string, Record<string, string>>

export interface RoleSummary {
  code: string
  name: string
  department: string | null
}

export interface TwoFactorStatus {
  enabled: boolean
  required: boolean
  setup_required: boolean
  recovery_codes_left: number
  required_because?: string[]
}

export interface AuthPayload {
  user: User
  session: SessionInfo
  permissions: Permissions
  roles: RoleSummary[]
  two_factor?: TwoFactorStatus
  /** Offline mode is allowed only when `offline_allowed` is true (registered, proven device). */
  device?: {
    registered: boolean
    device_id: string | null
    offline_allowed: boolean
    lock_after_seconds: number
  }
}

/** What the sign-in form should do next. */
export type SignInResult = 'signed-in' | 'two-factor'

export type AuthState =
  | { status: 'loading' }
  | { status: 'anonymous'; sessionEnded: boolean }
  | { status: 'unreachable' }
  | {
      status: 'signed-in'
      user: User
      session: SessionInfo
      permissions: Permissions
      roles: RoleSummary[]
      twoFactor: TwoFactorStatus
      device?: AuthPayload['device']
      /** True when this profile came from the encrypted local copy, not from the server. */
      offline: boolean
    }
  /** Local data exists on this device and is locked. The password opens it. */
  | { status: 'locked'; payload: AuthPayload | null }

export interface AuthContextValue {
  state: AuthState
  signIn: (username: string, password: string) => Promise<SignInResult>
  completeTwoFactor: (code: string, recovery: boolean) => Promise<void>
  /** ``clearLocal`` also erases this device's encrypted local data. */
  signOut: (options?: { clearLocal?: boolean }) => Promise<void>
  /** After the vault was unlocked: show the app from the server's answer, or the local copy. */
  afterUnlock: () => Promise<void>
  refresh: () => Promise<void>
}

export const AuthContext = createContext<AuthContextValue | null>(null)

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used inside AuthProvider')
  return context
}

/** The signed-in user. Only call inside routes wrapped by RequireAuth. */
export function useCurrentUser(): User {
  const { state } = useAuth()
  if (state.status !== 'signed-in') throw new Error('No signed-in user')
  return state.user
}
