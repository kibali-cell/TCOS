import { api } from './api'
import { checkinMessage, clearDeviceKey, loadDeviceKey, sign } from './deviceKey'

/**
 * After sign-in, a browser that holds a registered device key proves it, so the server ties this
 * session to the device (which is what allows offline mode and lets a revocation end the session).
 * Returns true when the session was linked. A refusal is not an error: the browser simply stays
 * an ordinary online-only browser. If the server says the device is revoked or expired, the
 * stored key is removed (the wipe instruction).
 */
export async function linkDeviceSession(): Promise<boolean> {
  const stored = await loadDeviceKey()
  if (!stored?.deviceId) return false
  try {
    const challenge = await api<{ challenge_id: string; nonce: string }>('/devices/challenge/', {
      method: 'POST',
      body: { device_id: stored.deviceId },
    })
    const signature = await sign(stored, checkinMessage(stored.deviceId, challenge.nonce))
    await api('/devices/link-session/', {
      method: 'POST',
      body: { device_id: stored.deviceId, challenge_id: challenge.challenge_id, signature },
    })
    return true
  } catch {
    // Not linkable now. If the device was revoked, drop the key; the user can enrol again.
    await acknowledgeWipe()
    return false
  }
}

/**
 * Tell the server this device has been wiped (so it stops waiting), and drop the device key.
 * Used when a revoked or expired device is told to wipe, here or by the sync engine.
 */
export async function acknowledgeWipe(): Promise<void> {
  const stored = await loadDeviceKey()
  if (!stored?.deviceId) return
  try {
    const challenge = await api<{ challenge_id: string; nonce: string }>('/devices/challenge/', {
      method: 'POST',
      body: { device_id: stored.deviceId },
    })
    const signature = await sign(stored, checkinMessage(stored.deviceId, challenge.nonce))
    const state = await api<{ wipe: boolean }>('/devices/check-in/', {
      method: 'POST',
      body: {
        device_id: stored.deviceId,
        challenge_id: challenge.challenge_id,
        signature,
        wiped: true,
      },
    })
    if (state.wipe) await clearDeviceKey()
  } catch {
    // Leave the key alone; nothing more can be learned right now.
  }
}
