import { timingSafeEqual } from 'crypto'

const SESSION_COOKIE = 'vyrox_session'

function readSuppliedToken(req: Request): string {
  const header = req.headers.get('authorization') || ''
  if (header.startsWith('Bearer ')) return header.slice(7)

  const cookieHeader = req.headers.get('cookie') || ''
  for (const part of cookieHeader.split(';')) {
    const [name, ...valueParts] = part.trim().split('=')
    if (name !== SESSION_COOKIE) continue
    try {
      return decodeURIComponent(valueParts.join('='))
    } catch {
      return ''
    }
  }
  return ''
}

/** Shared-secret gate for the local Windows worker, MCP endpoint, and browser session. */
export function isAuthorizedStudioRequest(req: Request): boolean {
  const expected = process.env.STUDIO_WORKER_TOKEN
  if (!expected || expected.length < 32) return false
  const supplied = readSuppliedToken(req)
  if (!supplied || supplied.length !== expected.length) return false
  try {
    return timingSafeEqual(Buffer.from(supplied), Buffer.from(expected))
  } catch {
    return false
  }
}

export function isAuthorizedBearerRequest(req: Request): boolean {
  const header = req.headers.get('authorization') || ''
  if (!header.startsWith('Bearer ')) return false
  const expected = process.env.STUDIO_WORKER_TOKEN
  const supplied = header.slice(7)
  if (!expected || expected.length < 32 || supplied.length !== expected.length) return false
  try {
    return timingSafeEqual(Buffer.from(supplied), Buffer.from(expected))
  } catch {
    return false
  }
}

export const STUDIO_SESSION_COOKIE = SESSION_COOKIE
