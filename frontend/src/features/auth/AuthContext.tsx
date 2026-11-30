import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'

import { ApiError, api, setUnauthorizedHandler } from '../../lib/api'
import { linkDeviceSession } from '../../lib/deviceLink'
import { kvGet, kvSet } from '../../offline/repo'
import * as vault from '../../offline/vault'
import { resetStatus } from '../../offline/sync'
import { AuthContext, type AuthPayload, type AuthState, type SignInResult } from './useAuth'

/** If this browser holds a registered device key, link the session to it and reload the profile. */
async function withDevice(payload: AuthPayload): Promise<AuthPayload> {
  try {
    if (await linkDeviceSession()) return await api<AuthPayload>('/auth/me/')
  } catch {
    // Keep the payload we already have.
  }
  return payload
}

/** Keep an encrypted copy of who I am and what I may do, so the app can open offline. */
async function cacheProfile(payload: AuthPayload): Promise<void> {
  try {
    if (vault.isUnlocked() && payload.device?.offline_allowed) await kvSet('profile', payload)
  } catch {
    // Offline start then needs an online sign-in first; nothing else is affected.
  }
}

/** What to show after the server answered /auth/me: the app, or the lock screen. */
async function afterMe(payload: AuthPayload): Promise<AuthState> {
  if (payload.device?.offline_allowed) {
    try {
      const found = await vault.discover()
      if (found && found.userId === payload.user.id && !vault.isUnlocked()) {
        return { status: 'locked', payload }
      }
    } catch {
      // No local database here: an ordinary online browser.
    }
  }
  void cacheProfile(payload)
  return signedIn(payload)
}

function signedIn(payload: AuthPayload, offline = false): AuthState {
  return {
    status: 'signed-in',
    device: payload.device,
    offline,
    user: payload.user,
    session: payload.session,
    permissions: payload.permissions ?? {},
    roles: payload.roles ?? [],
    twoFactor: payload.two_factor ?? {
      enabled: false,
      required: false,
      setup_required: false,
      recovery_codes_left: 0,
    },
  }
}

/** The server cannot be reached. If this device holds local data, offer the lock screen. */
async function openOffline(set: (state: AuthState) => void): Promise<void> {
  try {
    const found = await vault.discover()
    if (found) {
      set({ status: 'locked', payload: null })
      return
    }
  } catch {
    // No local database.
  }
  set({ status: 'unreachable' })
}

/**
 * Holds who is signed in. The only source is the server (`/auth/me/`); nothing about
 * the user is kept in browser storage. A 401 from any request returns to the sign-in page.
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: 'loading' })

  const refresh = useCallback(async () => {
    try {
      const payload = await api<AuthPayload>('/auth/me/')
      setState(await afterMe(payload))
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        setState({ status: 'anonymous', sessionEnded: false })
      } else {
        await openOffline(setState)
      }
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    api<AuthPayload>('/auth/me/')
      .then(async (payload) => {
        const next = await afterMe(payload)
        if (!cancelled) setState(next)
      })
      .catch(async (error: unknown) => {
        if (cancelled) return
        if (error instanceof ApiError && error.status === 401) {
          setState({ status: 'anonymous', sessionEnded: false })
        } else {
          await openOffline((next) => !cancelled && setState(next))
        }
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(() =>
      setState((current) =>
        current.status === 'signed-in'
          ? { status: 'anonymous', sessionEnded: true }
          : { status: 'anonymous', sessionEnded: false },
      ),
    )
    return () => setUnauthorizedHandler(null)
  }, [])

  // Held in memory between the two steps of a sign-in that needs a code, then forgotten.
  const pendingPassword = useRef<string | null>(null)

  const finishSignIn = useCallback(async (payload: AuthPayload, password: string) => {
    const full = await withDevice(payload)
    if (full.device?.offline_allowed && full.device.device_id) {
      try {
        await vault.setup(
          full.user.id,
          full.device.device_id,
          password,
          full.device.lock_after_seconds,
        )
      } catch {
        // No local storage available: the browser simply works online only.
      }
    }
    void cacheProfile(full)
    resetStatus()
    setState(signedIn(full))
  }, [])

  const signIn = useCallback(
    async (username: string, password: string): Promise<SignInResult> => {
      const payload = await api<AuthPayload | { two_factor_required: true }>('/auth/login/', {
        method: 'POST',
        body: { username, password },
      })
      if ('two_factor_required' in payload) {
        pendingPassword.current = password
        return 'two-factor'
      }
      await finishSignIn(payload, password)
      return 'signed-in'
    },
    [finishSignIn],
  )

  const completeTwoFactor = useCallback(
    async (code: string, recovery: boolean) => {
      const payload = await api<AuthPayload>('/auth/login/2fa/', {
        method: 'POST',
        body: { code, recovery },
      })
      const password = pendingPassword.current ?? ''
      pendingPassword.current = null
      await finishSignIn(payload, password)
    },
    [finishSignIn],
  )

  const signOut = useCallback(async (options?: { clearLocal?: boolean }) => {
    try {
      await api('/auth/logout/', { method: 'POST' })
    } catch {
      // The session may already be gone; either way this browser is now signed out.
    }
    try {
      if (options?.clearLocal) await vault.eraseEverything()
      else vault.lock() // the encrypted data stays, locked; the key is gone from memory
    } catch {
      // Nothing local to protect.
    }
    resetStatus()
    setState({ status: 'anonymous', sessionEnded: false })
  }, [])

  const afterUnlock = useCallback(async () => {
    try {
      const payload = await api<AuthPayload>('/auth/me/')
      await cacheProfile(payload)
      setState(signedIn(payload))
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        // The server session ended (or the device was blocked) while the app was locked.
        setState({ status: 'anonymous', sessionEnded: true })
        return
      }
      const cached = await kvGet<AuthPayload>('profile').catch(() => null)
      setState(cached ? signedIn(cached, true) : { status: 'unreachable' })
    }
  }, [])

  const value = useMemo(
    () => ({ state, signIn, completeTwoFactor, signOut, afterUnlock, refresh }),
    [state, signIn, completeTwoFactor, signOut, afterUnlock, refresh],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
